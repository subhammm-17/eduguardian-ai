"""Mistake diagnosis: finds the first wrong step in a student's own worked solution.

The student writes (or photographs) their working, one step per line. We check every
step with the same exact tools that check AI answers (verify.py):
- Maths (SymPy):
    * solving an equation: every step must keep the same solutions as the original
      equation. Dividing by x, for example, loses a solution, and we catch it.
    * simplifying / evaluating, derivatives and integrals: every step must stay equal to
      the start (or to the derivative / an antiderivative once the student has worked it out).
- Digital logic (truth tables): every step must have the same truth table as the first one.
  For a wrong step we show one input where the two differ.
- Quantum (state-vector simulator): the problem is a circuit like "H 0; CNOT 0 1", and each
  step is the state after some gate, like 1/sqrt(2)(|00> + |11>), or the final probabilities.

No AI is needed to find the mistake. main.py may add a short AI explanation of *why*
that step is wrong, which never gives the final answer.
Nothing the student types is run as code: the same safe parsers as verify.py are used.
"""
import re

import numpy as np
import sympy as sp
from sympy.parsing.sympy_parser import parse_expr

from plots import _understand
from verify import (POOL, TIME_LIMIT, TRANSFORMS, _logic, _math, _matches_set, _pick_var,
                    _plain, _same, _truth_rows, _values, simulate)

MAX_STEPS = 25
MAX_LINE = 300

# Words students put in front of a step: "Step 2:", "=>", "therefore", ...
LEAD = re.compile(r"^\s*(step\s*\d+\s*[:.)-]?|\d+\s*[.)]\s+|=>|⇒|→|∴|therefore|hence|so|thus|then|now)\s*", re.I)


def _lines(working):
    """The student's steps: one per line, without empty lines and "Step 1:" labels."""
    out = []
    for raw in (working or "").splitlines():
        line = raw.strip()
        for _ in range(2):
            line = LEAD.sub("", line).strip()
        if line:
            out.append((raw.strip()[:MAX_LINE], line[:MAX_LINE]))
    return out[:MAX_STEPS]


def _step(n, shown, status, note=""):
    # status: "ok" (right), "wrong" (the first mistake), "after" (comes after the mistake),
    # "skipped" (we couldn't read it as maths, e.g. a sentence)
    return {"n": n, "text": shown, "status": status, "note": note}


def _finish(tool, kind, steps, final_ok=None):
    first = next((s["n"] for s in steps if s["status"] == "wrong"), None)
    checked = sum(1 for s in steps if s["status"] == "ok")
    if first:
        summary = f"Step {first} has the first mistake." + (" Everything before it is right." if first > 1 else "")
    elif checked == 0:
        summary = "We couldn't read any of your steps as maths. Write one step per line, like 2x + 3 = 7."
    elif final_ok:
        summary = "Every step we could read is right, and your final answer is correct. Well done!"
    else:
        summary = "No mistakes in the steps we could read. Keep going until you reach the final answer."
    return {"tool": tool, "kind": kind, "steps": steps, "first_wrong": first, "summary": summary,
            "final_ok": bool(final_ok) and not first}


# ---------- Maths ----------

def _solutions(eq_text):
    """The real solutions of a one-variable equation like 2x + 3 = 7, of "x - 2 = 0 or x - 3 = 0",
    or of an answer line like x = 2 or x = 3. Returns a list of values, or None when we can't tell."""
    text = _plain(eq_text)
    m = re.match(r"^\s*([a-z])\s*=\s*(.+)$", text)
    if m and text.count("=") == 1 and re.search(r",|\bor\b|±|\\pm", m.group(2)):
        values = _values(m.group(2))
        if values and all(v.is_number for v in values):
            return values
    if text.count("=") > 1 and re.search(r"\bor\b|,", text):
        found = []
        for piece in re.split(r"\bor\b|,", text):
            got = _solutions(piece) if piece.count("=") == 1 else None
            if got is None:
                return None
            found += [v for v in got if not any(_same(v, w) for w in found)]
        return found
    sides = text.split("=")
    if len(sides) != 2:
        return None
    lhs, rhs = _math(sides[0]), _math(sides[1])
    if lhs is None or rhs is None:
        return None
    f = lhs - rhs
    if len(f.free_symbols) != 1:
        return None
    found = sp.solveset(f, _pick_var(f), domain=sp.S.Reals)
    if not isinstance(found, sp.FiniteSet) or len(found) > 12:
        return None
    return list(found)


def _is_answer_line(text):
    """x = 3, or x = 2 or x = 3: the student has reached (part of) the answer."""
    text = _plain(text)
    if not re.match(r"^\s*[a-z]\s*=", text):
        return False
    values = _values(re.sub(r"\b[a-z]\s*=", "", text))
    return bool(values) and all(v.is_number for v in values)


def _maths_equation(ref, lines):
    """ref: the solutions of the original equation, or None (then the first line is the start)."""
    steps, wrong_seen, final_ok = [], False, None
    answers, last_answer = [], None  # roots written on their own lines, like "x = 2" then "x = 3"
    for n, (shown, line) in enumerate(lines, 1):
        if wrong_seen:
            steps.append(_step(n, shown, "after", "Comes after the mistake. Fix the first mistake, then redo this."))
            continue
        got = _solutions(line)
        if got is None:
            steps.append(_step(n, shown, "skipped", "Not checked (we couldn't read this line as an equation)."))
            continue
        if ref is None:  # no problem given: the first equation is the start
            ref = got
            steps.append(_step(n, shown, "ok", "Starting equation."))
            continue
        if _matches_set(ref, got):
            steps.append(_step(n, shown, "ok"))
            if _is_answer_line(line):
                final_ok = True
            continue
        is_part = _is_answer_line(line) and all(any(_same(g, r) for r in ref) for g in got)
        if is_part:  # one of the roots: fine, as long as all of them are found in the end
            answers += [g for g in got if not any(_same(g, a) for a in answers)]
            last_answer = len(steps)
            steps.append(_step(n, shown, "ok", "One of the solutions."))
            if _matches_set(ref, answers):
                final_ok = True
            continue
        wrong_seen = True
        lost = any(not any(_same(o, t) for t in got) for o in ref)
        added = any(not any(_same(t, o) for o in ref) for t in got)
        if lost and not added:
            note = "This step loses a solution. Dividing both sides by something with x in it often does this."
        elif added and not lost:
            note = "This step adds a value that doesn't solve the original equation. Squaring both sides often does this."
        else:
            note = "This step changes the solutions, so the algebra here isn't right. Check signs and each term."
        steps.append(_step(n, shown, "wrong", note))
    if last_answer is not None and not final_ok and not wrong_seen:
        steps[last_answer]["status"] = "wrong"
        steps[last_answer]["note"] = ("You found only some of the solutions. Check whether one was lost "
                                      "(for example by dividing by x).")
        for s in steps[last_answer + 1:]:
            s["status"], s["note"] = "after", "Comes after the mistake. Fix the first mistake, then redo this."
    return steps, final_ok


def _pieces(line):
    """Expressions in one line: "= 2x(x+1) = 2x^2 + 2x" -> ["2x(x+1)", "2x^2 + 2x"].
    A left side like f'(x) or dy/dx can't be read and is ignored."""
    parts = [p.strip() for p in line.split("=") if p.strip()]
    found = []
    for p in parts:
        expr = _math(p)
        if expr is not None:
            found.append(expr)
    return found


def _maths_expression(problem, lines, kind, start, target):
    """kind "simplify": every step equals the start.
    "derivative": steps equal the function (still rewriting it) or its derivative.
    "integral": steps equal the integrand (still rewriting it) or have the integrand as derivative."""
    x = sp.Symbol("x")
    ref = start
    steps, wrong_seen, worked = [], False, False
    for n, (shown, line) in enumerate(lines, 1):
        if wrong_seen:
            steps.append(_step(n, shown, "after", "Comes after the mistake. Fix the first mistake, then redo this."))
            continue
        pieces = _pieces(line)
        if not pieces:
            steps.append(_step(n, shown, "skipped", "Not checked (we couldn't read this line as maths)."))
            continue
        if ref is None:
            ref = pieces[0]
            pieces = pieces[1:]
            if not pieces:
                steps.append(_step(n, shown, "ok", "Starting expression."))
                continue
        bad = None
        for p in pieces:
            if kind == "derivative":
                if _same(p, target):
                    worked = True
                elif worked or not _same(p, ref):
                    bad = "This isn't equal to the derivative. Check the rule you used here (product, chain or power rule)."
            elif kind == "integral":
                antideriv = not p.has(sp.Integral) and _same(sp.diff(p, x), ref)
                if antideriv:
                    worked = True
                elif worked or not _same(p, ref):
                    bad = "Differentiating this doesn't give back the function you are integrating. Check this step."
            elif not _same(p, ref):
                bad = "This isn't equal to the line before. Check the signs, brackets and powers here."
            if bad:
                break
        if bad:
            wrong_seen = True
            steps.append(_step(n, shown, "wrong", bad))
        else:
            steps.append(_step(n, shown, "ok"))
    final_ok = worked if kind in ("derivative", "integral") else None
    return steps, final_ok


def check_maths_working(problem, lines):
    understood = _understand(problem) if problem else None
    kind = understood[0] if understood else None
    if kind == "equation" or (not problem and lines and "=" in lines[0][1] and _solutions(lines[0][1])
                              and not re.match(r"^\s*[a-z]\s*=", _plain(lines[0][1]))):
        ref = None
        if kind == "equation":
            found = sp.solveset(understood[1], sp.Symbol("x"), domain=sp.S.Reals)
            ref = list(found) if isinstance(found, sp.FiniteSet) and len(found) <= 12 else None
        steps, final_ok = _maths_equation(ref, lines)
        return _finish("SymPy", "equation", steps, final_ok)
    if kind == "derivative":
        _, f, d = understood
        steps, final_ok = _maths_expression(problem, lines, "derivative", f, d)
        return _finish("SymPy", "derivative", steps, final_ok)
    if kind == "integral":
        _, f, _ = understood
        steps, final_ok = _maths_expression(problem, lines, "integral", f, None)
        return _finish("SymPy", "integral", steps, final_ok)
    start = _math(problem) if problem else None
    steps, final_ok = _maths_expression(problem, lines, "simplify", start, None)
    return _finish("SymPy", "simplify", steps, final_ok)


# ---------- Digital logic ----------

def _logic_text(text):
    """Small fixes so verify._logic reads what students write by hand:
    B(A' + A) -> B (A' + A), and A.B -> A*B."""
    text = re.sub(r"(?<=[A-Za-z0-9')])\s*\.\s*(?=[A-Za-z0-9(])", " * ", text)
    return re.sub(r"([A-Za-z0-9')])\(", r"\1 (", text)


def check_logic_working(problem, lines):
    ref = _logic(_logic_text(problem)) if problem else None
    steps, wrong_seen = [], False
    for n, (shown, line) in enumerate(lines, 1):
        if wrong_seen:
            steps.append(_step(n, shown, "after", "Comes after the mistake. Fix the first mistake, then redo this."))
            continue
        # "Y = A'B + AB = B(A' + A)" -> each side after the first "Y ="
        text = _logic_text(re.sub(r"^\s*[A-Za-z]\w*\s*=", "", line))
        if ref is not None:
            # The constants 1 and 0, written with an input: 1 = (A + A'), 0 = (A A')
            v = str(ref[1][0])
            text = re.sub(r"(?<![A-Za-z0-9])1(?![0-9])", f"({v} + {v}')", text)
            text = re.sub(r"(?<![A-Za-z0-9])0(?![0-9])", f"({v} {v}')", text)
        parts = [_logic(p) for p in text.split("=") if p.strip()]
        parts = [p for p in parts if p is not None]
        if not parts:
            steps.append(_step(n, shown, "skipped", "Not checked (we couldn't read this line as a Boolean expression)."))
            continue
        if ref is None:
            ref = parts[0]
            parts = parts[1:]
            if not parts:
                steps.append(_step(n, shown, "ok", "Starting expression."))
                continue
        ref_expr, ref_inputs = ref
        bad = None
        for expr, inputs in parts:
            if not set(inputs) <= set(ref_inputs):
                bad = "This step uses an input that isn't in the original expression."
                break
            rows = _truth_rows(expr, ref_inputs)
            ref_rows = _truth_rows(ref_expr, ref_inputs)
            diff = next((a for a, b in zip(ref_rows, rows) if a != b), None)
            if diff:
                where = ", ".join(f"{s}={v}" for s, v in zip(ref_inputs, diff[:-1]))
                bad = (f"The truth table changes here: for {where} the original gives {diff[-1]} "
                       f"but this step gives {1 - diff[-1]}. Check the Boolean law you used.")
                break
        if bad:
            wrong_seen = True
            steps.append(_step(n, shown, "wrong", bad))
        else:
            steps.append(_step(n, shown, "ok"))
    simplest = sp.simplify_logic(ref[0], form="dnf") if ref else None
    final_ok = None
    if simplest is not None and steps and steps[-1]["status"] == "ok" and not any(s["status"] == "wrong" for s in steps):
        last = _logic(_logic_text(re.sub(r"^\s*[A-Za-z]\w*\s*=", "", lines[-1][1])).split("=")[-1])
        if last is not None:
            final_ok = sp.count_ops(last[0]) <= sp.count_ops(simplest)
    return _finish("the truth-table engine", "logic", steps, final_ok)


# ---------- Quantum ----------

KET = re.compile(r"\|\s*([01]{1,5})\s*(?:⟩|>|〉|\\rangle)")


def _state(line, n):
    """Reads a state like 1/sqrt(2)(|00> + |11>) or (|0⟩ - |1⟩)/√2 into a vector of 2^n numbers."""
    text = line.replace("√", "sqrt").replace("−", "-").replace("\\frac", "").replace("$", "")
    text = re.sub(r"sqrt\s*(\d+)", r"sqrt(\1)", text)
    names = {}

    def name(m):
        bits = m.group(1)
        if len(bits) != n:
            raise ValueError("wrong number of qubits")
        names[f"qk{bits}"] = sp.Symbol(f"qk{bits}")
        return f" qk{bits} "

    try:
        text = KET.sub(name, text)
    except ValueError:
        return None
    if not names or len(text) > 300 or not re.fullmatch(r"[0-9a-z+\-*/^().\s{}]+", text.replace("{", "(").replace("}", ")")):
        return None
    if any(w not in ("sqrt", "i", "pi", "e", "exp") and not re.fullmatch(r"qk[01]+", w) for w in re.findall(r"[a-z]+[01]*", text)):
        return None
    try:
        local = {**names, "sqrt": sp.sqrt, "i": sp.I, "pi": sp.pi, "e": sp.E, "exp": sp.exp}
        expr = sp.expand(parse_expr(text.replace("{", "(").replace("}", ")"), local_dict=local, transformations=TRANSFORMS))
    except Exception:
        return None
    vec = np.zeros(2 ** n, dtype=complex)
    rest = expr
    for key, sym in names.items():
        c = expr.coeff(sym)
        rest -= c * sym
        if c.free_symbols:
            return None
        vec[int(key[2:], 2)] = complex(sp.N(c))
    if sp.simplify(rest) != 0:
        return None
    return vec


def _probabilities(line, n):
    found = re.findall(r"\|?([01]{1,5})⟩?\s*[:=]\s*([0-9./]+%?)", line)
    if not found or KET.search(line) and "+" in line:
        return None
    probs = {}
    for bits, value in found:
        try:
            v = float(sp.N(sp.Rational(value.rstrip("%")))) / (100 if value.endswith("%") else 1)
        except Exception:
            return None
        probs[bits.zfill(n)] = v
    return probs


def check_quantum_working(problem, lines):
    ran = simulate(problem or "") if problem else None
    if ran is None:
        return {"tool": "the quantum simulator", "kind": "quantum", "steps": [], "first_wrong": None, "final_ok": False,
                "summary": "Write the circuit in the problem box (for example H 0; CNOT 0 1), then your state after each gate, one per line."}
    n, final_probs, gates = ran
    # The state after each gate: after_gate[0] is the start |00..0>
    states = [np.eye(2 ** n, dtype=complex)[0]]
    for k in range(1, len(gates) + 1):
        partial = "; ".join(
            f"{g['name']}{'(' + g['arg'] + ')' if g['arg'] else ''} {' '.join(map(str, g['qubits']))}" for g in gates[:k])
        states.append(_state_of(partial, n))
    steps, wrong_seen, last_match, final_ok = [], False, 0, False
    for num, (shown, line) in enumerate(lines, 1):
        if wrong_seen:
            steps.append(_step(num, shown, "after", "Comes after the mistake. Fix the first mistake, then redo this."))
            continue
        probs = _probabilities(line, n)
        if probs is not None:
            ok = all(abs(probs.get(b, 0) - p) < 0.01 for b, p in final_probs.items()) and \
                all(b in final_probs or v < 0.01 for b, v in probs.items())
            if ok:
                final_ok = True
                steps.append(_step(num, shown, "ok", "Final measurement probabilities."))
            else:
                wrong_seen = True
                steps.append(_step(num, shown, "wrong", "These probabilities don't match the final state. Square the size of each amplitude."))
            continue
        vec = _state(line, n)
        if vec is None:
            steps.append(_step(num, shown, "skipped", f"Not checked (write a state like 1/sqrt(2)(|{'0' * n}> + |{'1' * n}>))."))
            continue
        # The step may be the state after any gate from the last matched one onward
        match = None
        for k in range(last_match, len(states)):
            size = np.linalg.norm(vec)
            if size > 1e-9 and abs(abs(np.vdot(states[k], vec)) / size - 1) < 1e-3:  # same state, up to a global phase
                match = k
                break
        if match is None:
            wrong_seen = True
            steps.append(_step(num, shown, "wrong", "This isn't the state after any gate in the circuit. Apply the next gate again, one qubit at a time."))
        elif abs(np.linalg.norm(vec) - 1) > 1e-3:
            wrong_seen = True
            steps.append(_step(num, shown, "wrong", "Right direction, but the state isn't normalised: the squared amplitudes must add up to 1."))
        else:
            last_match = match
            if match == len(states) - 1:
                final_ok = True
            steps.append(_step(num, shown, "ok", "The start state." if match == 0 else f"The state after gate {match}."))
    return _finish("the quantum simulator", "quantum", steps, final_ok)


def _state_of(circuit, n):
    """The full state vector after a circuit (reusing verify.simulate's gates)."""
    from verify import GATES_1, _apply_1, _apply_controlled, _rotation
    state = np.zeros(2 ** n, dtype=complex)
    state[0] = 1
    for step in [s.strip() for s in circuit.split(";") if s.strip()]:
        m = re.fullmatch(r"([A-Za-z]+)\s*(?:\(\s*([^)]*)\s*\))?\s*((?:\d+\s*)+)", step)
        name, arg, qs = m.group(1).upper(), m.group(2), [int(q) for q in m.group(3).split()]
        if name in GATES_1:
            state = _apply_1(state, GATES_1[name], qs[0], n)
        elif name in ("RX", "RY", "RZ"):
            state = _apply_1(state, _rotation(name, float(sp.N(_math(arg)))), qs[0], n)
        elif name in ("CNOT", "CX"):
            state = _apply_controlled(state, GATES_1["X"], qs[0], qs[1], n)
        elif name == "CZ":
            state = _apply_controlled(state, GATES_1["Z"], qs[0], qs[1], n)
        elif name == "SWAP":
            a, b = qs
            for c, t in ((a, b), (b, a), (a, b)):
                state = _apply_controlled(state, GATES_1["X"], c, t, n)
    return state


# ---------- Main entry point ----------

CHECKERS = {"maths": check_maths_working, "digital_logic": check_logic_working, "quantum": check_quantum_working}


def diagnose(subject, problem, working):
    """Checks a student's worked solution. Returns
    {"tool", "kind", "steps": [{n, text, status, note}], "first_wrong", "final_ok", "summary"}."""
    lines = _lines(working)
    if subject not in CHECKERS or not lines:
        return None
    problem = (problem or "").strip()
    try:
        return POOL.submit(CHECKERS[subject], problem, lines).result(timeout=TIME_LIMIT * 2)
    except Exception as e:
        print(f"[diagnose] {subject} check failed: {e}", flush=True)
        return None


def diagnosis_markdown(result):
    """The result as Markdown, for the chat (it is saved, so History shows it again)."""
    marks = {"ok": "✓ Right", "wrong": "✗ First mistake", "after": "… After the mistake", "skipped": "– Not checked"}
    rows = ["| Step | Your working | Check |", "|---|---|---|"]
    for s in result["steps"]:
        working = s["text"].replace("|", "\\|").replace("`", "'")
        note = (" " + s["note"].replace("|", "\\|")) if s["note"] and s["status"] in ("wrong", "skipped") else ""
        rows.append(f"| {s['n']} | `{working}` | **{marks[s['status']]}**{note} |")
    text = "\n".join(rows) + f"\n\n{result['summary']}"
    if result.get("explanation"):
        text += "\n\n> [!why] " + result["explanation"].strip().replace("\n", "\n> ")
    return text
