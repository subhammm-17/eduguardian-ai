# EduGuardian AI

A study companion for college students in **mathematics, digital logic and quantum computing**.
It explains concepts, guides students Socratically, and **checks the AI's answers with exact tools**
(SymPy, a truth-table engine and a quantum simulator), so students know when they can trust a result.

Live site (if it is running): https://eduguardian-ai-efw1.onrender.com

## What it can do

| Part | What the student gets |
|---|---|
| **Ask** | Streamed answers with maths (KaTeX), tables, logic-circuit drawings, flowcharts and a 3-D Bloch sphere. Groq answers first; if it fails or is slow (no words after 8 seconds), Gemini takes over. |
| **Verified answers** | After a Normal answer, an exact tool works the problem out again. Same result: a green **Verified** badge. Different result: a yellow **Check this answer** box with the tool's result. Maths uses SymPy (equations, derivatives, integrals, limits, simplifying), digital logic a truth-table engine, quantum a state-vector simulator. |
| **Graphs and drawings** | Maths answers get an exact graph (roots, derivative, area under a curve). Digital-logic answers get a **Karnaugh map** with the groups of the simplest form circled. Quantum answers get a **circuit diagram** of the circuit the simulator ran. |
| **Exam-style answers** | "Answer style" on the Ask page: Standard, Step by step, 2-mark (short) or 10-mark (exam layout with headings). |
| **Photo of a question** | The camera button on the Ask page: send a photo of a handwritten or printed question (Gemini reads it). On a phone it opens the camera. |
| **Socratic mode first** | Ask starts in Socratic mode: guiding questions and a 3-step hint ladder (nudge, method, first step). Once you have tried (written your attempt, taken a hint or checked your working), **Show full answer** gives the complete, checked solution. The server enforces this, so the button can't be skipped. |
| **Check my working** | Type (or photograph) your own solution, one step per line. SymPy, the truth-table engine or the quantum simulator checks every step and points at the **first wrong step** (for example "this step loses a solution", or an input where the truth table changes). The AI adds a short "why", never the final answer. |
| **Confidence score** | Every full answer gets High / Medium / Low / Not verified with a score out of 100, worked out from the exact tools (not from the AI's opinion of itself). It lists which parts were checked, which disagreed, and that the explanation in words is not tool-checked. Answers from your notes also show the cited pages. |
| **Integrity guard** | A question that looks pasted from an exam paper or assignment (marks like "(5 marks)", "Q3.", course outcomes like CO2, "due tomorrow", several numbered parts...) gets **hints only** for the rest of that chat, with the reason shown. No solver result or graph is given for it. Parents see these questions marked on their dashboard. |
| **Syllabus** | Upload PDF or text notes, then "Ask from this file": answers follow your notes and cite pages like [p. 4]. |
| **Study** | Flashcards with Leitner boxes and keyboard shortcuts. **Make a deck with AI** from any topic or from your notes (saved to your account). **Quizzes are written by the AI for your topic**; maths questions are checked with SymPy and any question the solver disagrees with is thrown away. |
| **Roadmap** | A week-by-week plan that fits before your exam date, with ticks that count towards progress. |
| **Home** | Your real numbers only: cards reviewed, quiz scores, roadmap progress, today's plan and recent chats. |
| **Chat history** | Every question, answer and hint is saved. Open an old chat and keep asking. |
| **Teachers** | A teacher account makes classes with a join code. Students join from their account menu (**My classes**). The teacher sees each student's weekly questions, hints, quizzes, flashcards and roadmap, the topics the class finds hard, and can turn on **hint mode for the whole class**. Teachers never see chats. |
| **Parents** | A parent account links to a student with a one-time code, sees progress (never full chats), and can turn on **hint mode**, which the server enforces: the AI then never gives final answers. |
| **Safety** | Rate limits, security headers with a Content Security Policy, size limits, and API keys that never reach the browser. |

## Run it on your Windows computer (Git Bash)

You need: **Git for Windows** (it includes Git Bash) and **Python 3.11 or newer**
(when installing Python, tick **"Add python.exe to PATH"**).

### The easy way

1. Open your project folder in File Explorer (for example `Documents\eduguardian-ai`).
2. Double-click **`Start EduGuardian.bat`**. The first time it creates `backend\venv` and installs the
   Python packages (a few minutes). Then your browser opens **http://127.0.0.1:8000** by itself.
3. Keep the black window open while you use the site. Close it to stop.

### Step by step in Git Bash

```bash
# 1. Go to your project folder (use the folder where you cloned it)
cd ~/Documents/eduguardian-ai

# 2. Get the newest version
git checkout main
git pull

# 3. First time only: make the Python environment and install the packages
cd backend
python -m venv venv
source venv/Scripts/activate
pip install -r requirements.txt

# (Every other time, only this line is needed in the backend folder:)
# source venv/Scripts/activate

# 4. Start the server (it also serves the website)
uvicorn main:app --reload
```

Then open **http://127.0.0.1:8000** in your browser. Press **Ctrl + C** in Git Bash to stop.

### Your API keys (never share them)

The AI needs keys in a file called **`backend/.env`**. You type them in yourself; never paste a key
into a chat (including with Claude), a screenshot or a commit. `.env` is already in `.gitignore`,
so Git will not upload it.

1. Get a free key from Groq (it answers first) and one from Google AI Studio (Gemini, the backup, which also reads photos).
2. In Git Bash, from the project folder, open the file in Notepad:

   ```bash
   notepad backend/.env
   ```

   (Click **Yes** if Notepad asks to create it.) Put these two lines in it, with your own keys
   after the `=` signs, then save and close Notepad:

   ```
   GEMINI_API_KEY=
   GROQ_API_KEY=
   ```

3. Check the keys are found, without showing them:

   ```bash
   cd backend
   python check_env.py
   ```

   It should say `found=True` for each key. Restart the server after changing `.env`.

Without keys the site still opens: graphs, answer checking, flashcards, the practice quiz,
the roadmap, syllabus uploads and the parent dashboard all work; only new AI answers need a key.

### Check that answer checking works (no key needed)

```bash
cd backend
source venv/Scripts/activate
python test_verify.py
python test_tutor.py
python test_notes.py
```

Every line should say **PASS**. `test_verify.py` has 32 checks (right answers accepted, wrong ones caught,
unsafe input refused). `test_tutor.py` has 52 checks for Socratic mode, Check my working, the confidence score
and the integrity guard; it uses a stand-in AI, so it needs no key. `test_notes.py` has 17 checks for
answers from your notes (search, citations, the "My notes only" switch, and that nobody else can read your file). Useful numbers for the report.

## Try it (5-minute demo)

1. Create an account, go to **Ask** (it starts in **Socratic** mode) and ask `Solve x^2 - 5x + 6 = 0`.
   You get guiding questions. Press **Check my working**, type `(x - 2)(x - 3) = 0` and `x = 3` on two lines:
   step 2 is marked as the first mistake (a solution was lost). Now **Show full answer** works: you get the
   solution, a graph, a green **Verified** badge and a **High confidence** score.
2. Switch to **Normal** and paste `Q3. Solve x^2 - 5x + 6 = 0. (5 marks) CO2`: the **Integrity guard** says why
   it only gives hints.
3. Switch the subject to **Digital logic** and ask `Simplify A'B + AB and show the truth table`.
   Open the "Verified" box to see the truth table from the engine.
4. Switch to **Quantum computing** and ask `What are the measurement probabilities of a Bell state made with H and CNOT?`.
5. Go to **Study → Quiz**, type a topic like `Derivatives`, press **Generate quiz**.
6. **Study → Flashcards → Make a new deck with AI**, topic `Karnaugh maps`.
7. **Syllabus**: upload a PDF of your notes, press **Ask from this file**, ask about it.
8. Pick **10-mark (exam)** under Answer style and ask `Explain Boolean algebra laws`.
9. Press the **camera button** next to the question box and choose a photo of a written question, then **Send**.
10. In a private window, create a **Teacher** account and make a class. As the student, open the account menu →
   **My classes** and type the code. Back as the teacher, you see the student, and you can tick
   **Hint mode for the whole class**.
11. Account menu (round button, top right) → **Parent link** → make a code. In another browser
   (or a private window), create a **Parent** account and type the code. Turn on hint mode and ask
   the same maths question again as the student: now you only get hints.

## Technology

- **Frontend:** plain HTML, CSS and JavaScript (no build step), in `public/`.
  CDN libraries with pinned versions: marked, DOMPurify, KaTeX, Mermaid.
- **Backend:** Python FastAPI in `backend/` (it also serves the website).
  Groq (main) and Gemini (backup, and photos) for AI; SymPy + matplotlib for checking and graphs; pypdf for notes.
- **Database:** SQLite file `backend/users.db` on your computer; Postgres (Neon) online.
- **Hosting:** Render, from `render.yaml`. See [DEPLOY.md](./DEPLOY.md).

| File | What it does |
|---|---|
| `backend/main.py` | Ask, hints, graphs, answer checking, AI quizzes and decks |
| `backend/verify.py` | The exact checkers: SymPy, truth tables, quantum simulator |
| `backend/auth.py`, `family.py`, `classes.py` | Accounts, parent links, teacher classes, hint mode |
| `backend/chats.py`, `study.py`, `syllabus.py`, `notes.py` | Chat history, study data, uploads, picking the right parts of your notes |
| `backend/security.py` | Rate limits, security headers, size limits |
| `public/assets/app.js` | The whole workspace (Home, Ask, Syllabus, Study, Roadmap) |
| `public/assets/figures.js` | Drawings: K-maps, quantum circuits, Bloch sphere, charts |
| `public/parent.html`, `teacher.html` | The parent and teacher dashboards |

## Put it online

See [DEPLOY.md](./DEPLOY.md): free hosting on Render, with a free Neon database so accounts survive restarts.

## Roadmap

See [PLAN.md](./PLAN.md).
