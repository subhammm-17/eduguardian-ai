# EduGuardian AI — Product roadmap

EduGuardian AI is a study companion for maths, digital logic and quantum computing. It offers Socratic tutoring, notes-grounded answers, flashcards and quizzes, and study roadmaps. Results are checked with exact tools (SymPy, a truth-table engine, a quantum simulator) wherever possible.

The product is built in small, self-contained milestones. Each one ships something a student can use.
The project runs on FastAPI (Python) + plain HTML/JS, hosted on Render with a Neon Postgres database
(the original Netlify plan was replaced; see AGENTS.md).

## Done
- ✅ **1. Product surface:** landing page, sign-in, workspace (Home, Ask, Syllabus, Study, Roadmap), phone layout.
- ✅ **2. Accounts:** sign up / sign in / sign out with the FastAPI backend (`auth.py`); student and parent roles.
- ✅ **3. Tutoring API:** streamed answers (Gemini, Groq as backup), Socratic mode, 3-step hint ladder, follow-up questions from the saved chat.
- ✅ **4. Answer verification:** `verify.py`. The model ends Normal answers with a hidden ```check block; SymPy (equations, derivatives, integrals, limits, simplify, evaluate), a truth-table engine (Boolean expressions) and a state-vector simulator (≤ 5 qubits) work it out again. Verified badge when they agree, a warning when they don't. Graphs under maths answers (`plots.py`). Tests: `python test_verify.py`.
- ✅ **5. Data model:** chats, study data, quiz results, card reviews, uploaded files and decks are saved per account (SQLite locally, Postgres online).
- ✅ **6. Chat with your syllabus:** PDF/text upload, keyword-scored excerpts (no vector database), page citations, "This isn't covered in your file."
- ✅ **7. Generated flashcards and quizzes:** `/generate` makes a quiz or a deck from any topic or uploaded file as JSON, validated and retried once. Quiz questions with a checkable answer are verified with SymPy; ones the solver disagrees with are dropped. Decks are saved per account.
- ✅ **8. Roadmap builder:** template + exam date → week-by-week plan with ticks and progress (shown to parents).
- ✅ **Parental controls:** parent dashboard, one-time link codes, server-enforced hint mode.
- ✅ **Teacher view:** teacher accounts, classes with join codes, class dashboard (per-student progress, hard quiz topics), class-wide hint mode (`classes.py`, `teacher.html`).
- ✅ **Richer answers:** K-maps and quantum circuit diagrams drawn from the exact tools, exam-style answers (step by step, 2-mark, 10-mark), photos of handwritten questions (Gemini only).
- ✅ **Hosting and security:** Render + Neon, rate limits, CSP and security headers.
- ✅ **Tutor, not answer machine:** Socratic mode by default with "Show full answer" only after the student tried (server-checked, `chats.tried_yet`); "Check my working" finds the first wrong step with the exact tools (`diagnose.py`); a confidence score on every full answer (`confidence()` in `verify.py`, one check block per part); an integrity guard that turns exam / assignment questions into hints only (`integrity.py`). Tests: `python test_tutor.py` (stand-in AI, no key).
- ✅ **Faster answers:** Groq answers first (Gemini is the backup and reads photos); the backup starts after 8 s with no words or at once on an error (`start_answer()` in `main.py`); repeated first questions come from an in-memory cache; the page redraws the answer once per frame and asks for the check and the graph at the same time; `[timing]` lines in Render's Logs show where the time goes.
- ✅ **Answers that quote your notes:** BM25 search over paragraph-sized parts, citations like [p. 4 ¶2] that open the exact words from the file, and a "My notes only" / "Notes + general knowledge" switch (`notes.py`, `GET /syllabus/{id}/passage`). Tests: `python test_notes.py`.

## Next
- **9. Polish:** print styles (export the roadmap and a chat as PDF), an accessibility pass, offline/error states.
- **10. Model benchmark:** run 10–15 questions per subject through Gemini and Groq, score them with `verify.py`, and show which model is more accurate per subject (this is also the "Results & Discussion" section of the report).
- **11. Spaced repetition that remembers:** save each card's Leitner box and due date per account, and show "cards due today" on Home.
- See the improvement ideas list in the project thread for more.
