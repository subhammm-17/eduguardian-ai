"""Tests for answers from your notes (notes.py), with a stand-in AI (no API keys, no internet).

What is tested:
1. Pages are split into parts (whole paragraphs) that are labelled like [p. 2 ¶1].
2. BM25 search finds the part that matches the question, even in a long file.
3. "My notes only" and "Notes + general knowledge" send different rules to the AI.
4. Clicking a citation gets the exact words back (GET /syllabus/{id}/passage), only for your own files.
5. The confidence score sees [p. 4 ¶2] and [¶2] citations.

Run it from the backend folder (Git Bash):
    source venv/Scripts/activate
    python test_notes.py

It uses its own throw-away database, so your accounts in users.db are not touched.
Every line should say PASS.
"""
import base64
import os
import tempfile
from pathlib import Path

os.environ.pop("DATABASE_URL", None)
import db  # noqa: E402

db.DB_PATH = Path(tempfile.mkdtemp()) / "test.db"

import main  # noqa: E402
import notes  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from verify import verify  # noqa: E402

PROMPTS = []


def fake_answer(req, prompt, photo=None):
    PROMPTS.append(prompt)
    return "A Karnaugh map", iter([" groups ones [p. 2 ¶1]."]), "stand-in-ai"


main.start_answer = fake_answer
main.GEMINI_API_KEY = "stand-in"
client = TestClient(main.app)
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"   ({detail})" if detail and not ok else ""))


# ---------- 1. Parts and labels ----------
PAGE1 = ("Boolean algebra uses AND, OR and NOT.\n\nA truth table lists every input.\n\n"
         "De Morgan's laws swap AND and OR when you invert.")
PAGE2 = ("A Karnaugh map groups ones in blocks of 1, 2, 4 or 8 cells.\n\n"
         "Each group becomes one product term of the simplest SOP.")
TEXT = PAGE1 + notes.PAGE_BREAK + PAGE2
pieces = notes._pieces(TEXT)
check("Every part knows its page", {p for p, _, _ in pieces} == {1, 2})
check("Short paragraphs are kept together in one part", pieces[-1][1] == 1 and "product term" in pieces[-1][2])
check("Parts are numbered from 1 on each page", [pt for pg, pt, _ in pieces if pg == 1][0] == 1)
check("A PDF part is cited like [p. 2 ¶1]", notes.label(2, 1) == "[p. 2 ¶1]")
check("A text-file part is cited like [¶3]", notes.label(1, 3, is_pdf=False) == "[¶3]")

# PDFs often have no blank lines: a line that ends a sentence ends a paragraph
paras = notes._paragraphs("Line one of a\nsentence.\nSecond sentence here.")
check("Paragraphs without blank lines", paras == ["Line one of a sentence.", "Second sentence here."], paras)

# ---------- 2. BM25 search ----------
filler = "\n\n".join(f"Chapter {i} talks about number systems, binary and octal conversion." for i in range(400))
big = filler + notes.PAGE_BREAK + PAGE2 + notes.PAGE_BREAK + filler
excerpt = notes.best_excerpt(big, "How do I group the ones in a Karnaugh map?")
check("A long file is cut to the limit", len(excerpt) <= notes.MAX_EXCERPT + 2000)
check("The matching part is found and labelled", "[p. 2 ¶1]" in excerpt and "Karnaugh" in excerpt)
best = notes.rank(notes._pieces(big), "karnaugh maps")[0][1]
check("'maps' finds 'map' (simple stemming)", "Karnaugh" in notes._pieces(big)[best][2])

# ---------- 3. The two modes ----------
r = client.post("/auth/signup", json={"name": "Note Taker", "email": "n1@example.com",
                                      "password": "a-long-test-password", "role": "student"})
me = {"Authorization": f"Bearer {r.json()['token']}"}
data = base64.b64encode((PAGE1 + "\n\n" + PAGE2).encode()).decode()
r = client.post("/syllabus", headers=me, json={"subject": "digital_logic", "name": "logic-notes.txt", "data": data})
file_id = r.json()["id"]


def ask(**extra):
    return client.post("/ask/stream", headers=me, json={"subject": "digital_logic", "mode": "normal",
                                                         "question": "How does a Karnaugh map work?",
                                                         "file_id": file_id, **extra})


r = ask()
check("A file answer works", r.status_code == 200, r.text)
check("'My notes only' is the default", "MY NOTES ONLY" in PROMPTS[-1] and "[¶" in PROMPTS[-1])
r = ask(notes_only=False)
check("'Notes + general knowledge' marks extra facts", "NOTES + GENERAL KNOWLEDGE" in PROMPTS[-1]
      and "Beyond your notes" in PROMPTS[-1])

# ---------- 4. The words behind a citation ----------
r = client.get(f"/syllabus/{file_id}/passage?page=1&part=1", headers=me)
check("A citation gives back the exact words", r.status_code == 200 and "Boolean algebra" in r.json()["text"], r.text)
r = client.get(f"/syllabus/{file_id}/passage?page=9&part=1", headers=me)
check("A part that doesn't exist is 404", r.status_code == 404)
r = client.post("/auth/signup", json={"name": "Someone Else", "email": "n2@example.com",
                                      "password": "a-long-test-password", "role": "student"})
other = {"Authorization": f"Bearer {r.json()['token']}"}
r = client.get(f"/syllabus/{file_id}/passage?page=1&part=1", headers=other)
check("Nobody else can read your file", r.status_code == 404)

# ---------- 5. Confidence sees the new citations ----------
c = verify("maths", "What is a matrix?", "A grid [p. 3 ¶2] and [p. 5].", True)["confidence"]
check("[p. 3 ¶2] counts as a page citation", any("p. 3, p. 5" in i["text"] for i in c["items"]))
c = verify("maths", "What is a matrix?", "A grid [¶2] of numbers [¶4].", True)["confidence"]
check("[¶2] counts as a citation", any(i["state"] == "cited" for i in c["items"]))

print(f"\n{sum(results)} of {len(results)} checks passed.")
