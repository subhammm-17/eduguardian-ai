"""Tests for answer checking (verify.py). No API key or internet needed.

Run it from the backend folder (Git Bash):
    source venv/Scripts/activate
    python test_verify.py

Every line should say PASS. These numbers are also useful for your report:
they show the checker accepts right answers and catches wrong ones.
"""
from verify import verify


def block(*lines):
    """An answer that ends with the hidden ```check block, like the AI writes it."""
    return "Some explanation.\n\n```check\n" + "\n".join(lines) + "\n```"


# (subject, question, answer, expected status)
CASES = [
    # Maths: right answers
    ("maths", "Solve x^2 - 5x + 6 = 0", block("solve: x^2 - 5x + 6 = 0", "answer: x = 2 or x = 3"), "verified"),
    ("maths", "Solve 2x^2 - 3x - 2 = 0", block("solve: 2x^2 - 3x - 2 = 0", "answer: x = -\\frac{1}{2}, x = 2"), "verified"),
    ("maths", "Solve x^2 + 1 = 0", block("solve: x^2 + 1 = 0", "answer: \\pm i"), "verified"),
    ("maths", "Differentiate x^3 sin x", block("derivative: x^3 sin(x)", "answer: 3x^2 sin(x) + x^3 cos(x)"), "verified"),
    ("maths", "Integrate 2x cos(x^2)", block("integral: 2x cos(x^2)", "answer: sin(x^2)"), "verified"),
    ("maths", "Limit of sin x / x at 0", block("limit: sin(x)/x, x -> 0", "answer: 1"), "verified"),
    ("maths", "1/2 + 1/3", block("evaluate: 1/2 + 1/3", "answer: 5/6"), "verified"),
    # Maths: wrong answers must be caught
    ("maths", "Solve x^2 - 5x + 6 = 0", block("solve: x^2 - 5x + 6 = 0", "answer: 2, 4"), "mismatch"),
    ("maths", "Differentiate x^3", block("derivative: x^3", "answer: 3x^3"), "mismatch"),
    ("maths", "Integrate x", block("integral: x", "answer: x^2"), "mismatch"),
    # Maths: no block, but SymPy can still work the question out
    ("maths", "Find the derivative of x^2 sin x", "An answer without a block.", "computed"),
    ("maths", "What is a matrix?", "An explanation.", "unchecked"),
    # Digital logic
    ("digital_logic", "Simplify A'B + AB", block("simplify: A'B + AB", "answer: B"), "verified"),
    ("digital_logic", "Simplify", block("simplify: (NOT A AND B) OR (A AND B) OR (A AND NOT B)", "answer: A + B"), "verified"),
    ("digital_logic", "XOR", block("simplify: A XOR B", "answer: A'B + AB'"), "verified"),
    ("digital_logic", "NAND", block("simplify: A NAND B", "answer: A' + B'"), "verified"),
    ("digital_logic", "Consensus", block("simplify: AB + AC + BC'", "answer: AC + BC'"), "verified"),
    ("digital_logic", "Wrong", block("simplify: A'B + AB", "answer: A"), "mismatch"),
    # Digital logic from minterm lists, with don't-cares (X cells on the K-map)
    ("digital_logic", "Minterms", block("simplify: F(A,B,C,D) = Σm(1,3,7,11,15) + d(0,2,5)", "answer: CD + A'B'"), "verified"),
    ("digital_logic", "Minterms", block("simplify: sum m(0,2,8,10)", "answer: B'D'"), "verified"),
    ("digital_logic", "Maxterms", block("simplify: F(A,B,C) = ΠM(0,4)", "answer: B + C"), "verified"),
    ("digital_logic", "Don't-care", block("simplify: m(1,2) + d(3)", "answer: A + B"), "verified"),
    ("digital_logic", "Always 1", block("simplify: A + A'", "answer: 1"), "verified"),
    ("digital_logic", "Wrong", block("simplify: F(A,B,C,D) = Σm(1,3,7,11,15) + d(0,2,5)", "answer: CD"), "mismatch"),
    # Quantum
    ("quantum", "Bell state", block("circuit: H 0; CNOT 0 1", "answer: 00: 0.5, 11: 0.5"), "verified"),
    ("quantum", "X then H", block("circuit: X 0; H 1", "answer: |10⟩: 50%, |11⟩: 50%"), "verified"),
    ("quantum", "H twice", block("circuit: H 0; H 0", "answer: 0: 1"), "verified"),
    ("quantum", "RY", block("circuit: RY(pi/2) 0", "answer: 0: 0.5, 1: 0.5"), "verified"),
    ("quantum", "Wrong Bell", block("circuit: H 0; CNOT 0 1", "answer: 00: 0.5, 01: 0.5"), "mismatch"),
    # Unsafe input is refused, never run
    ("maths", "x", block("solve: __import__('os') = 0", "answer: 1"), "unchecked"),
    ("maths", "x", block("evaluate: 9^9^9^9", "answer: 1"), "unchecked"),
    ("digital_logic", "x", block("simplify: __class__ + A", "answer: A"), "unchecked"),
]

if __name__ == "__main__":
    passed = 0
    for subject, question, answer, expected in CASES:
        got = verify(subject, question, answer)["status"]
        ok = got == expected
        passed += ok
        task = answer.split("```check\n")[-1].split("\n")[0] if "```check" in answer else question
        print(f"{'PASS' if ok else 'FAIL'}  {subject:14} {task[:45]:45} expected {expected:9} got {got}")
    print(f"\n{passed} of {len(CASES)} checks passed.")
    raise SystemExit(0 if passed == len(CASES) else 1)
