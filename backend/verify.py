"""Checks AI answers with exact tools, so a student can trust the result.

How it works:
1. In Normal mode the model ends its answer with a small hidden block, for example
       ```check
       solve: x^2 - 5x + 6 = 0
       answer: 2, 3
       ```
   (the website never shows this block; see FORMAT_RULES in main.py).
2. We work the problem out ourselves with an exact tool:
   - Maths: SymPy (equations, derivatives, integrals, limits, simplifying, numbers).
   - Digital logic: a truth-table engine (every input combination is tried).
   - Quantum: a small state-vector simulator (H, X, Y, Z, S, T, CNOT, CZ, SWAP, RX/RY/RZ).
3. If our result and the model's answer agree, the answer gets a "Verified" badge.
   If they disagree, the student sees a warning with the tool's result.

No AI is used here, and nothing the student types is ever run as code:
formulas are read by a parser that only knows a short list of safe words.
"""
import concurrent.futures
import itertools
import math
import re

import numpy as np
import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

from plots import _small_powers, _understand

# ---------- Shared helpers ----------

# Each check gets at most this long. A very hard integral can take SymPy minutes,
# so we give up and simply don't show a badge.
TIME_LIMIT = 6  # seconds
# A small pool, so slow checks can never use up the whole server
POOL = concurrent.futures.ThreadPoolExecutor(max_workers=2)


MAX_PARTS = 4  # an answer with parts (a), (b), ... can have one check block per part


def _check_blocks(answer):
    """Finds the ```check blocks in an answer (at most MAX_PARTS, one per part).
    Returns a list like [{"solve": "...", "answer": "..."}]."""
    found = []
    for block in re.findall(r"```check\s*\n(.*?)```", answer or "", flags=re.S)[-MAX_PARTS:]:
        fields = {}
        for line in block.splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                fields[key.strip().lower()] = value.strip()
        if fields:
            found.append(fields)
    return found


def _plain(text):
    """Turns light LaTeX into plain maths: \\frac{a}{b} -> (a)/(b), \\sqrt{x} -> sqrt(x), etc."""
    t = text.replace("$", "").replace("−", "-").replace("×", "*").replace("÷", "/").replace("·", "*")
    t = t.replace("²", "^2").replace("³", "^3").replace("π", "pi").replace("∞", "oo")
    t = re.sub(r"\\left|\\right|\\,|\\!|\\;", "", t)
    for _ in range(3):  # nested fractions
        t = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", r"((\1)/(\2))", t)
    t = re.sub(r"\\sqrt\{([^{}]*)\}", r"sqrt(\1)", t)
    t = re.sub(r"\\(sin|cos|tan|sec|csc|cot|ln|log|exp|pi|infty)\b", r"\1", t)
    t = t.replace("infty", "oo").replace("\\cdot", "*").replace("\\times", "*")
    t = t.replace("{", "(").replace("}", ")")
    return t.strip()


# Only these words may appear in a maths formula
MATH_WORDS = {
    "x", "y", "z", "t", "n", "a", "b", "c", "k", "e", "i", "pi", "oo",
    "sin", "cos", "tan", "sec", "csc", "cot", "asin", "acos", "atan",
    "sinh", "cosh", "tanh", "exp", "log", "ln", "sqrt", "abs",
}
SYMBOLS = {name: sp.Symbol(name) for name in ("x", "y", "z", "t", "n", "a", "b", "c", "k")}
SAFE = {
    **SYMBOLS, "e": sp.E, "i": sp.I, "pi": sp.pi, "oo": sp.oo,
    "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "sec": sp.sec, "csc": sp.csc, "cot": sp.cot,
    "asin": sp.asin, "acos": sp.acos, "atan": sp.atan, "sinh": sp.sinh, "cosh": sp.cosh, "tanh": sp.tanh,
    "exp": sp.exp, "log": sp.log, "ln": sp.log, "sqrt": sp.sqrt, "abs": sp.Abs,
}
TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)


def _math(text):
    """Reads a formula safely. Returns a SymPy expression, or None if we can't read it."""
    text = _plain(text)
    if not text or len(text) > 200:
        return None
    if not re.fullmatch(r"[0-9a-zA-Z+\-*/^().,\s]+", text) or re.search(r"\d{16,}", text):
        return None
    if any(w.lower() not in MATH_WORDS for w in re.findall(r"[A-Za-z]+", text)):
        return None
    try:
        raw = parse_expr(text.lower(), local_dict=dict(SAFE), transformations=TRANSFORMS, evaluate=False)
        if not _small_powers(raw):
            return None
        expr = parse_expr(text.lower(), local_dict=dict(SAFE), transformations=TRANSFORMS)
    except Exception:
        return None
    return expr if isinstance(expr, sp.Expr) else None


def _same(a, b):
    """True when two formulas are equal (also when written differently, like 2x and x*2)."""
    try:
        diff = sp.simplify(a - b)
        if diff == 0:
            return True
        # Numbers: allow tiny rounding, e.g. 0.333 vs 1/3
        if diff.is_number:
            return abs(complex(sp.N(diff))) < 1e-3 * max(1, abs(complex(sp.N(b))))
        # Last try: compare at a few random points
        free = sorted(diff.free_symbols, key=str)
        f = sp.lambdify(free, diff, "numpy")
        for point in ([0.7] * len(free), [1.3] * len(free), [2.9] * len(free)):
            if abs(complex(f(*point))) > 1e-6:
                return False
        return True
    except Exception:
        return False


def _values(text):
    """'x = 2 or x = 3' / '2, 3' / 'x ∈ {2, 3}' -> [2, 3] as SymPy numbers or formulas."""
    text = _plain(text.replace("\\pm", "±"))
    text = re.sub(r"\\in|∈|\\\{|\\\}|[{}\[\]]", " ", text)
    if "±" in text:  # 1 ± 2 -> two answers
        left, right = text.split("±", 1)
        left = re.sub(r"^\s*[a-z]\s*=", "", left)
        text = f"{left} + ({right}), {left} - ({right})"
    parts = re.split(r",|;|\bor\b|\band\b", text)
    values = []
    for part in parts:
        part = re.sub(r"^\s*[a-z]\s*(_?\d)?\s*=", "", part.strip())
        if not part.strip():
            continue
        value = _math(part)
        if value is None:
            return None
        values.append(value)
    return values


def _matches_set(ours, theirs):
    """Both lists hold the same values (in any order)."""
    if theirs is None or len(ours) != len(theirs):
        return False
    left = list(theirs)
    for value in ours:
        hit = next((v for v in left if _same(value, v)), None)
        if hit is None:
            return False
        left.remove(hit)
    return True


def _tex(expr):
    return sp.latex(expr)


# ---------- Maths ----------

def _pick_var(expr):
    names = sorted(expr.free_symbols, key=str)
    x = SYMBOLS["x"]
    return x if x in names or not names else names[0]


def check_maths(fields, question):
    """Works out the task with SymPy. Returns a result dictionary (see verify())."""
    task = next(((k, v) for k, v in fields.items() if k in
                 ("solve", "derivative", "differentiate", "integral", "integrate", "limit", "simplify", "evaluate")), None)
    if task is None:
        return None
    kind, problem = task
    said = fields.get("answer", "")

    if kind == "solve":
        sides = _plain(problem).split("=")
        if len(sides) != 2:
            return None
        lhs, rhs = _math(sides[0]), _math(sides[1])
        if lhs is None or rhs is None:
            return None
        f = lhs - rhs
        var = _pick_var(f)
        real = sp.solveset(f, var, domain=sp.S.Reals)
        roots = real if isinstance(real, sp.FiniteSet) and len(real) else sp.solveset(f, var, domain=sp.S.Complexes)
        if not isinstance(roots, sp.FiniteSet) or len(roots) > 12:
            return None
        ours = sorted(roots, key=lambda r: (sp.re(sp.N(r)), sp.im(sp.N(r))))
        shown = ", ".join(_tex(r) for r in ours) or "no solution"
        task_tex = f"{_tex(lhs)} = {_tex(rhs)}"
        result = f"${_tex(var)} = {shown}$" if ours else "no solution"
        ok = _matches_set(ours, _values(said)) if said else None
        return {"task": f"Solve ${task_tex}$", "result": result, "ok": ok}

    expr_text, _, extra = problem.partition(",")
    f = _math(expr_text)
    if f is None:
        return None
    var = _pick_var(f)

    if kind in ("derivative", "differentiate"):
        ours = sp.diff(f, var)
        theirs = _math(said) if said else None
        ok = None if not said else (theirs is not None and _same(ours, theirs))
        return {"task": f"Differentiate ${_tex(f)}$", "result": f"${_tex(sp.simplify(ours))}$", "ok": ok}

    if kind in ("integral", "integrate"):
        ours = sp.integrate(f, var)
        if ours.has(sp.Integral):
            return None
        theirs = _math(re.sub(r"\+\s*C\s*$", "", said.strip())) if said else None
        # Two antiderivatives are both right if they differ only by a constant,
        # so we differentiate the model's answer and compare it with the original.
        ok = None if not said else (theirs is not None and _same(sp.diff(theirs, var), f))
        return {"task": f"Integrate ${_tex(f)}\\,d{_tex(var)}$", "result": f"${_tex(ours)} + C$", "ok": ok}

    if kind == "limit":
        # "sin(x)/x, x -> 0"
        m = re.match(r"\s*([a-z])\s*(->|→|to)\s*(.+)", extra or "")
        point = _math(m.group(3)) if m else sp.Integer(0)
        if point is None:
            return None
        ours = sp.limit(f, var, point)
        theirs = _math(said) if said else None
        ok = None if not said else (theirs is not None and _same(ours, theirs))
        return {"task": f"$\\lim_{{{_tex(var)} \\to {_tex(point)}}} {_tex(f)}$", "result": f"${_tex(ours)}$", "ok": ok}

    # simplify / evaluate
    ours = sp.simplify(f)
    theirs = _math(said) if said else None
    ok = None if not said else (theirs is not None and _same(ours, theirs))
    label = "Evaluate" if kind == "evaluate" else "Simplify"
    return {"task": f"{label} `{expr_text.strip()[:80]}`", "result": f"${_tex(ours)}$", "ok": ok}


def maths_from_question(question):
    """No check block (or we couldn't read it): try to understand the question itself,
    the same way the graph does. Shows SymPy's own result, without a badge."""
    understood = _understand(question)
    if understood is None:
        return None
    kind, f, extra = understood
    x = sp.Symbol("x")
    if kind == "equation":
        roots = sp.solveset(f, x, domain=sp.S.Complexes)
        if not isinstance(roots, sp.FiniteSet) or len(roots) > 12:
            return None
        shown = ", ".join(_tex(r) for r in roots) or "no solution"
        return {"task": f"Solve ${_tex(f)} = 0$", "result": f"$x = {shown}$", "ok": None}
    if kind == "derivative":
        return {"task": f"Differentiate ${_tex(f)}$", "result": f"${_tex(extra)}$", "ok": None}
    if kind == "integral" and extra is not None and not extra.has(sp.Integral):
        return {"task": f"Integrate ${_tex(f)}\\,dx$", "result": f"${_tex(extra)} + C$", "ok": None}
    return None


# ---------- Digital logic ----------

# Words and symbols students use for logic, turned into Python-style operators
LOGIC_OPS = [
    (r"\bNAND\b", " ↑ "), (r"\bXNOR\b", " ⊙ "), (r"\bNOR\b", " ↓ "),
    (r"\bAND\b|·|\*|∧|&", " & "), (r"\bOR\b|\+|∨|\|", " | "), (r"\bXOR\b|⊕|\^", " ^ "),
    (r"\bNOT\b|¬|~|!", " ~ "),
]
MAX_INPUTS = 6


def _logic(text):
    """Reads a Boolean expression like A'B + AB, (NOT A AND B) OR C, or ~(A ^ B).
    Inputs are single capital letters (A-H) or names like D0, S1, Cin.
    Returns (sympy expression, [input names]) or None."""
    t = text.strip().replace("’", "'").replace("‾", "'")
    t = re.sub(r"\\overline\{([^{}]*)\}", r"(\1)'", t)
    t = re.sub(r"\\bar\{([^{}]*)\}", r"(\1)'", t)
    t = t.replace("$", "").replace("\\cdot", "*").replace("\\oplus", "^").replace("\\lnot", "~")
    t = t.replace("\\land", "*").replace("\\lor", "+").replace("{", "(").replace("}", ")")
    t = re.sub(r"^\s*[A-Za-z]\w*\s*=", "", t)  # "Y = ..." -> "..."
    if not t or len(t) > 200 or not re.fullmatch(r"[A-Za-z0-9_'()\s+*·&|^~!¬∧∨⊕]+", t):
        return None
    for word, op in LOGIC_OPS:
        t = re.sub(word, op, t, flags=re.I if word.startswith(r"\b") else 0)
    # Runs of capitals mean AND: AB -> (A & B) letter by letter, so AB' -> A & (~B)
    t = re.sub(r"\b([A-Z]{2,6})\b", lambda m: " & ".join(m.group(1)), t)
    # A' -> ~A, (..)' -> ~(..)
    for _ in range(4):
        t = re.sub(r"(\b[A-Za-z]\w*|\([^()]*\))\s*'", r"(~\1)", t)
    if "'" in t:
        return None
    # Input names: single capitals or words with digits (D0, S1) or Cin/Cout
    names = []
    for tok in re.findall(r"[A-Za-z]\w*", t):
        if not re.fullmatch(r"[A-Z]\d*|[A-Z][a-z]{1,3}\d*", tok):
            return None
        names.append(tok)
    # Put AND between neighbours written side by side, like A (B) or (A)(B)
    t = re.sub(r"(\w|\))\s+(?=[A-Za-z(~])", r"\1 & ", t)
    t = re.sub(r"(\))\s*(?=[A-Za-z(~])", r"\1 & ", t)
    t = re.sub(r"&\s*&", "&", t)
    t = re.sub(r"(&|\||\^)\s*&", r"\1", t)
    names = sorted(set(names), key=lambda n: (len(n), n))
    if not names or len(names) > MAX_INPUTS:
        return None
    # NAND / NOR / XNOR as infix: A NAND B -> ~(A & B)
    for op, inner in (("↑", "&"), ("↓", "|"), ("⊙", "^")):
        while op in t:
            new = re.sub(rf"(\([^()]*\)|~?\w+)\s*{op}\s*(\([^()]*\)|~?\w+)", rf"(~(\1 {inner} \2))", t, count=1)
            if new == t:
                return None
            t = new
    syms = {n: sp.Symbol(n) for n in names}
    try:
        expr = sp.sympify(t, locals=syms, convert_xor=False)
    except Exception:
        return None
    if not isinstance(expr, sp.logic.boolalg.Boolean):
        return None
    return expr, [syms[n] for n in names]


def _truth_rows(expr, inputs):
    rows = []
    for bits in itertools.product([0, 1], repeat=len(inputs)):
        value = expr.subs(dict(zip(inputs, [bool(b) for b in bits])))
        rows.append(list(bits) + [1 if value == sp.true else 0])
    return rows


def _logic_tex(expr):
    """A + B·C style text for showing a Boolean expression."""
    if expr in (sp.true, sp.false):
        return "1" if expr == sp.true else "0"
    text = str(expr)
    text = text.replace("~", "¬").replace("&", "·").replace("|", "+").replace("^", "⊕")
    return text


def _term_text(term):
    """One product term the way students write it: A·¬B·C -> AB'C."""
    if term == sp.true:
        return "1"
    parts = term.args if isinstance(term, sp.And) else [term]
    return "".join(f"{p.args[0]}'" if isinstance(p, sp.Not) else str(p) for p in parts)


# Minterm lists, the other way K-map questions are written:
#   F(A,B,C) = Σm(1,3,5,7) + d(2)      sum m(0, 2, 8, 10)      m(1,2) + d(3)
#   F(A,B,C) = ΠM(0,4)  (maxterms: the rows where the output is 0)
MINTERMS = re.compile(
    r"^\s*(?:[A-Za-z]\w*\s*(?:\(\s*(?P<vars>[A-Za-z]\w*(?:\s*,\s*[A-Za-z]\w*)*)\s*\))?\s*=\s*)?"
    r"(?P<kind>Σ\s*m|∑\s*m|sum\s*m|sigma\s*m|m|Π\s*M|∏\s*M|prod\s*M|pi\s*M|M)\s*\((?P<list>[\d\s,]*)\)"
    r"(?:\s*\+?\s*(?:d|dc|X|don'?t\s*cares?)\s*\((?P<dc>[\d\s,]*)\))?\s*$",
    re.I,
)


def _numbers(text):
    return sorted({int(n) for n in re.findall(r"\d+", text or "")})


def _minterms(text):
    """Reads Σm(…) + d(…) or ΠM(…) + d(…). Returns (expression, inputs, don't-care row numbers) or None.
    Without names in F(A,B,C), the inputs are A, B, C, … (enough for the biggest number, at least 2).
    The first input is the leftmost bit, so in F(A,B,C) row 5 is A=1, B=0, C=1."""
    if len(text) > 200:
        return None
    t = text.strip().replace("$", "").replace("\\sum", "Σ").replace("\\prod", "Π").replace("_", "")
    m = MINTERMS.match(t)
    if not m:
        return None
    listed, dc = _numbers(m.group("list")), _numbers(m.group("dc"))
    if m.group("vars"):
        names = [v.strip() for v in m.group("vars").split(",")]
        if len(set(names)) != len(names) or not all(re.fullmatch(r"[A-Z]\d*|[A-Z][a-z]{1,3}\d*", v) for v in names):
            return None
    else:
        biggest = max(listed + dc + [0])
        names = list("ABCDEF"[: max(2, biggest.bit_length())])
    n = len(names)
    if not 1 <= n <= MAX_INPUTS or any(v >= 2 ** n for v in listed + dc):
        return None
    dc = [v for v in dc if v not in listed]
    inputs = [sp.Symbol(v) for v in names]
    kind = m.group("kind").replace(" ", "")
    maxterms = kind[0] in "Π∏" or kind.lower().startswith(("prod", "pi")) or kind == "M"
    ones = [v for v in range(2 ** n) if v not in listed and v not in dc] if maxterms else listed
    expr = sp.SOPform(inputs, [list(map(int, format(v, f"0{n}b"))) for v in ones],
                      [list(map(int, format(v, f"0{n}b"))) for v in dc])
    return expr, inputs, dc


GRAY = {1: ["0", "1"], 2: ["00", "01", "11", "10"]}


def _sop_line(simplest):
    """The simplest form as one line for the gate drawing (circuits.js): Y = A B' + C.
    Literals are kept apart by spaces, so names like D0 stay readable. None for 0 or 1."""
    if simplest in (sp.true, sp.false):
        return None
    terms = list(simplest.args) if isinstance(simplest, sp.Or) else [simplest]
    out = []
    for term in terms:
        parts = term.args if isinstance(term, sp.And) else [term]
        out.append(" ".join(f"{p.args[0]}'" if isinstance(p, sp.Not) else str(p) for p in parts))
    return "Y = " + " + ".join(out)


def _kmap(simplest, inputs, dont_care=()):
    """A Karnaugh map for 2 to 4 inputs: the grid of outputs (rows and columns in Gray-code order,
    so neighbouring cells differ in one input) and, for each term of the simplest form,
    the cells it covers. The website draws it (kmapSvg in figures.js)."""
    n = len(inputs)
    if not 2 <= n <= 4:
        return None
    row_n = n // 2          # 2 inputs: 1 row input, 3: 1, 4: 2
    col_n = n - row_n
    rows, cols = GRAY[row_n], GRAY[col_n]

    def cells_where(expr):
        out = []
        for r, rbits in enumerate(rows):
            for c, cbits in enumerate(cols):
                values = dict(zip(inputs, [b == "1" for b in rbits + cbits]))
                if expr.subs(values) == sp.true:
                    out.append([r, c])
        return out

    ones = cells_where(simplest)
    # Don't-care cells show X. The groups may cover them (that is what they are for).
    grid = [["X" if int(rows[r] + cols[c], 2) in dont_care else 1 if [r, c] in ones else 0
             for c in range(len(cols))] for r in range(len(rows))]
    terms = list(simplest.args) if isinstance(simplest, sp.Or) else [simplest] if simplest != sp.false else []
    groups = [{"term": _term_text(t), "cells": cells_where(t)} for t in terms][:8]
    return {
        "row_vars": "".join(str(v) for v in inputs[:row_n]),
        "col_vars": "".join(str(v) for v in inputs[row_n:]),
        "rows": rows, "cols": cols, "grid": grid, "groups": groups,
    }


def _pos_text(expr):
    """Simplest product of sums the way students write it: (A + B')(A' + C)."""
    if expr in (sp.true, sp.false):
        return "1" if expr == sp.true else "0"
    sums = list(expr.args) if isinstance(expr, sp.And) else [expr]

    def one(s):
        parts = sorted(s.args if isinstance(s, sp.Or) else [s], key=lambda p: str(p.free_symbols.pop()))
        text = " + ".join(f"{p.args[0]}'" if isinstance(p, sp.Not) else str(p) for p in parts)
        return f"({text})" if len(parts) > 1 and len(sums) > 1 else text
    # Single letters first, like D(A' + C)
    return "".join(one(s) for s in sorted(sums, key=lambda s: (isinstance(s, sp.Or), str(s))))


def check_logic(fields, question):
    problem = fields.get("simplify") or fields.get("expression") or fields.get("truth table")
    if not problem:
        return None
    dont_care = []
    listed = _minterms(problem)
    if listed is not None:
        expr, inputs, dont_care = listed
    else:
        parsed = _logic(problem)
        if parsed is None:
            return None
        expr, inputs = parsed
    rows = _truth_rows(expr, inputs)
    if dont_care:
        # SOPform already picked the best use of the don't-cares; POSform does the same for sums
        bits = lambda v: list(map(int, format(v, f"0{len(inputs)}b")))
        simplest = expr
        pos = sp.POSform(inputs, [bits(v) for v in range(len(rows)) if v not in dont_care and rows[v][-1]],
                         [bits(v) for v in dont_care])
    else:
        simplest = sp.simplify_logic(expr, form="dnf")
        pos = sp.simplify_logic(expr, form="cnf")
    # SymPy leaves A + A' as it is: an output that never changes is just 1 (or 0)
    outputs = {row[-1] for i, row in enumerate(rows) if i not in dont_care}
    if len(outputs) == 1:
        simplest = pos = sp.true if outputs == {1} else sp.false
    head = [str(s) for s in inputs] + ["Y"]
    table = "| " + " | ".join(head) + " |\n|" + "---|" * len(head) + "\n"
    table += "\n".join("| " + " | ".join(str(v) for v in row[:-1]) + f" | {'X' if i in dont_care else row[-1]} |"
                       for i, row in enumerate(rows))
    said = fields.get("answer", "")
    ok = None
    if said.strip() in ("0", "1", "Y = 0", "Y = 1"):
        ok = outputs == {int(said.strip()[-1])}
    elif said:
        theirs = _logic(said)
        if theirs is None:
            ok = False
        else:
            other, other_inputs = theirs
            if not set(other_inputs) <= set(inputs):
                ok = False
            else:
                # Equal for every input combination (the truth tables match), except don't-care rows
                mine = _truth_rows(other, inputs)
                ok = all(mine[i] == rows[i] for i in range(len(rows)) if i not in dont_care)
    return {
        "task": f"Truth table of `{problem.strip()[:80]}`",
        "result": f"Simplest form: **Y = {_logic_tex(simplest)}** (sum of products), "
                  f"**Y = {_pos_text(pos)}** (product of sums)",
        "table": table,
        "kmap": _kmap(simplest, inputs, dont_care),
        "sop": _sop_line(simplest),
        "ok": ok,
    }


# ---------- Quantum ----------

MAX_QUBITS = 5
GATES_1 = {
    "H": np.array([[1, 1], [1, -1]]) / math.sqrt(2),
    "X": np.array([[0, 1], [1, 0]]),
    "Y": np.array([[0, -1j], [1j, 0]]),
    "Z": np.array([[1, 0], [0, -1]]),
    "S": np.array([[1, 0], [0, 1j]]),
    "T": np.array([[1, 0], [0, np.exp(1j * math.pi / 4)]]),
}


def _rotation(name, angle):
    c, s = math.cos(angle / 2), math.sin(angle / 2)
    if name == "RX":
        return np.array([[c, -1j * s], [-1j * s, c]])
    if name == "RY":
        return np.array([[c, -s], [s, c]])
    return np.array([[np.exp(-1j * angle / 2), 0], [0, np.exp(1j * angle / 2)]])


def _apply_1(state, gate, q, n):
    state = state.reshape([2] * n)
    state = np.moveaxis(np.tensordot(gate, state, axes=([1], [q])), 0, q)
    return state.reshape(-1)


def _apply_controlled(state, gate, control, target, n):
    state = state.reshape([2] * n).copy()
    index = [slice(None)] * n
    index[control] = 1
    sub = state[tuple(index)]
    t = target if target < control else target - 1  # the control axis is gone in sub
    sub = np.moveaxis(np.tensordot(gate, sub, axes=([1], [t])), 0, t)
    state[tuple(index)] = sub
    return state.reshape(-1)


def simulate(circuit):
    """Runs a circuit like "H 0; CNOT 0 1" from |00…0⟩. Qubit 0 is the leftmost bit.
    Returns (number of qubits, {bitstring: probability}, gates) or None if we can't read it.
    gates is a list like [{"name": "H", "qubits": [0], "arg": None}], used to draw the circuit."""
    steps = [s.strip() for s in re.split(r"[;\n]|,(?=\s*[A-Za-z])", circuit) if s.strip()]
    if not steps or len(steps) > 60:
        return None
    parsed = []
    for step in steps:
        m = re.fullmatch(r"([A-Za-z]+)\s*(?:\(\s*([^)]*)\s*\))?\s*((?:q?\d+[\s,]*)+)", step)
        if not m:
            return None
        name = m.group(1).upper()
        qubits = [int(q) for q in re.findall(r"\d+", m.group(3))]
        parsed.append((name, m.group(2), qubits))
    n = max(q for _, _, qs in parsed for q in qs) + 1
    if n > MAX_QUBITS:
        return None
    state = np.zeros(2 ** n, dtype=complex)
    state[0] = 1
    for name, arg, qs in parsed:
        if name in GATES_1 and len(qs) == 1:
            state = _apply_1(state, GATES_1[name], qs[0], n)
        elif name in ("RX", "RY", "RZ") and len(qs) == 1 and arg:
            angle = _math(arg)
            if angle is None or not angle.is_number:
                return None
            state = _apply_1(state, _rotation(name, float(sp.N(angle))), qs[0], n)
        elif name in ("CNOT", "CX") and len(qs) == 2 and qs[0] != qs[1]:
            state = _apply_controlled(state, GATES_1["X"], qs[0], qs[1], n)
        elif name == "CZ" and len(qs) == 2 and qs[0] != qs[1]:
            state = _apply_controlled(state, GATES_1["Z"], qs[0], qs[1], n)
        elif name == "SWAP" and len(qs) == 2 and qs[0] != qs[1]:
            a, b = qs
            state = _apply_controlled(state, GATES_1["X"], a, b, n)
            state = _apply_controlled(state, GATES_1["X"], b, a, n)
            state = _apply_controlled(state, GATES_1["X"], a, b, n)
        elif name in ("MEASURE", "M", "BARRIER"):
            continue
        else:
            return None
    probs = np.abs(state) ** 2
    gates = [{"name": name, "qubits": qs, "arg": (arg or "").strip()[:20] or None} for name, arg, qs in parsed]
    return n, {format(i, f"0{n}b"): float(p) for i, p in enumerate(probs) if p > 1e-9}, gates


def check_quantum(fields, question):
    circuit = fields.get("circuit")
    if not circuit:
        return None
    ran = simulate(circuit)
    if ran is None:
        return None
    n, probs, gates = ran
    table = "| Outcome | Probability |\n|---|---|\n" + "\n".join(
        f"| \\|{bits}⟩ | {p:.3f} |" for bits, p in sorted(probs.items()))
    said = fields.get("answer", "")
    ok = None
    if said:
        theirs = {}
        for bits, value in re.findall(r"\|?([01]+)⟩?\s*[:=]\s*([0-9./]+%?)", said):
            try:
                v = float(sp.N(sp.Rational(value.rstrip("%")))) / (100 if value.endswith("%") else 1)
            except Exception:
                v = -1
            theirs[bits.zfill(n)] = v
        ok = bool(theirs) and all(abs(theirs.get(b, 0) - p) < 0.01 for b, p in probs.items()) \
            and all(b in probs or v < 0.01 for b, v in theirs.items())
    return {
        "task": f"Simulate `{circuit.strip()[:80]}` on {n} qubit{'s' if n > 1 else ''}, starting from |{'0' * n}⟩",
        "result": "Measurement probabilities from our simulator:",
        "table": table,
        "circuit": {"qubits": n, "gates": gates},
        "ok": ok,
    }


# ---------- Main entry point ----------

CHECKERS = {"maths": check_maths, "digital_logic": check_logic, "quantum": check_quantum}
TOOL_NAMES = {"maths": "SymPy", "digital_logic": "the truth-table engine", "quantum": "the quantum simulator"}


def _run(subject, question, answer):
    """Checks every check block. Returns a list of results (empty when nothing could be checked)."""
    results = []
    for fields in _check_blocks(answer):
        try:
            result = CHECKERS[subject](fields, question)
        except Exception as e:
            print(f"[verify] {subject} check failed: {e}", flush=True)
            result = None
        if result:
            results.append(result)
    if not results and subject == "maths":
        found = maths_from_question(question)
        if found:
            results.append(found)
    return results


def _status(ok):
    return "verified" if ok is True else "mismatch" if ok is False else "computed"


# ---------- Confidence score ----------
# How sure can the student be? Worked out from what the exact tools could check,
# so it is never a guess by the AI about itself.
LEVELS = {"high": "High confidence", "medium": "Medium confidence", "low": "Low confidence", "unverified": "Not verified"}


def confidence(parts, tool, answer="", from_file=False):
    """parts: [{"task", "status"}] from the checks. Returns
    {"level", "label", "score" (0-100), "items": [{"state", "text"}]}: the list says which parts
    were checked by a tool and which were not."""
    items = []
    for p in parts:
        task = p["task"]
        if p["status"] == "verified":
            items.append({"state": "verified", "text": f"{task}: {tool} got the same result."})
        elif p["status"] == "mismatch":
            items.append({"state": "mismatch", "text": f"{task}: {tool} got a different result."})
        else:
            items.append({"state": "computed", "text": f"{task}: {tool} worked it out, but the answer's form couldn't be compared."})
    verified = sum(p["status"] == "verified" for p in parts)
    wrong = sum(p["status"] == "mismatch" for p in parts)
    computed = len(parts) - verified - wrong
    if wrong:
        level, score = "low", max(10, 40 - 15 * wrong)
    elif verified and not computed:
        level, score = "high", 95
    elif verified:
        level, score = "medium", 75
    elif computed:
        level, score = "medium", 60
    else:
        level, score = "unverified", 40
        items.append({"state": "unchecked", "text": "There is no single result here that an exact tool could check."})
    # Answers from an uploaded file: do they point to its pages?
    if from_file:
        # Citations look like [p. 4], [p. 4 ¶2] or (for a text file) [¶2]
        pages = sorted(set(re.findall(r"\[p\.\s*(\d+)(?:\s*¶\s*\d+)?\]", answer or "")), key=int)
        paras = re.findall(r"\[¶\s*\d+\]", answer or "")
        if re.search(r"isn.t covered in your file", answer or "", flags=re.I):
            items.append({"state": "unchecked", "text": "Your file doesn't cover this question."})
        elif pages or paras:
            score = min(99, score + 5)
            where = ", ".join(f"p. {n}" for n in pages[:8]) if pages else f"{len(set(paras))} parts"
            items.append({"state": "cited", "text": f"Follows your file: {where}."})
        else:
            items.append({"state": "unchecked", "text": "Doesn't point to pages in your file."})
    items.append({"state": "unchecked", "text": "The explanation in words is written by the AI and is not checked by a tool."})
    return {"level": level, "label": LEVELS[level], "score": score, "items": items}


def verify(subject, question, answer, from_file=False):
    """Returns {"status": "verified" | "mismatch" | "computed" | "unchecked", "tool": ..., "parts": [...],
    "confidence": {...}, plus task / result / table / kmap / circuit of the main part}.
    verified: the tool agrees with the model (every part). mismatch: it doesn't (in at least one part).
    computed: the tool worked the problem out, but the model's answer couldn't be compared."""
    if subject not in CHECKERS:
        return {"status": "unchecked"}
    try:
        results = POOL.submit(_run, subject, question, answer).result(timeout=TIME_LIMIT)
    except Exception:
        results = []
    tool = TOOL_NAMES[subject]
    for r in results:
        r["status"] = _status(r.pop("ok"))
    conf = confidence(results, tool, answer, from_file)
    if not results:
        return {"status": "unchecked", "tool": tool, "parts": [], "confidence": conf}
    states = [r["status"] for r in results]
    status = "mismatch" if "mismatch" in states else "verified" if all(s == "verified" for s in states) else "computed"
    # The main part (its drawing and table are shown first): the first wrong one, else the first
    main = next((r for r in results if r["status"] == "mismatch"), results[0])
    return {**main, "status": status, "tool": tool, "parts": results, "confidence": conf}
