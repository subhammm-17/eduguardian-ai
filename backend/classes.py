"""Teacher accounts and classes for EduGuardian AI.

A teacher makes a class and gets a short join code (like "K7M4QX").
Students type that code in their account menu ("Join a class").
The teacher then sees each student's progress on teacher.html:
questions and hints this week, quiz average, flashcards reviewed, roadmap
progress, and which quiz topics the class finds hard.

Like parents, teachers never see chats or question texts.

A teacher can also turn on hint mode for a whole class (for homework or a test):
then main.py gives those students hints and partial steps, never final answers
(see answer_mode_for() in family.py).

Tables (in the same database as everything else):
- classes:        id, teacher, name, join code, hint mode
- class_members:  which student is in which class
"""
import re
import secrets
import time
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from auth import _db, current_user
from family import CODE_LETTERS, SUBJECTS, _clean_code
from security import RateLimit, client_ip

router = APIRouter(prefix="/classes", tags=["classes"])

CODE_LENGTH = 6
MAX_CLASSES = 20          # per teacher
MAX_STUDENTS = 200        # per class
MAX_CLASSES_PER_STUDENT = 10
WEAK_SCORE = 60           # a quiz topic with a class average below this % counts as "hard"

JOIN_PER_USER = RateLimit(10, 15 * 60, "Too many wrong codes. Please wait 15 minutes and try again.")
JOIN_PER_IP = RateLimit(30, 15 * 60, "Too many wrong codes. Please wait 15 minutes and try again.")
CHANGES_PER_TEACHER = RateLimit(60, 60, "Too many changes. Please wait a minute.")


def init_classes_db():
    with _db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS classes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                teacher_id INTEGER NOT NULL REFERENCES users(id),
                name TEXT NOT NULL,
                code TEXT NOT NULL UNIQUE,
                hint_mode INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            )""")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS class_members (
                class_id INTEGER NOT NULL REFERENCES classes(id),
                student_id INTEGER NOT NULL REFERENCES users(id),
                joined_at INTEGER NOT NULL,
                PRIMARY KEY (class_id, student_id)
            )""")


def teacher_user(user=Depends(current_user)):
    if user["role"] != "teacher":
        raise HTTPException(status_code=403, detail="Only teacher accounts can do this.")
    return user


def student_user(user=Depends(current_user)):
    if user["role"] != "student":
        raise HTTPException(status_code=403, detail="Only student accounts can join a class.")
    return user


def _new_code(conn):
    """A join code no other class has."""
    for _ in range(20):
        code = "".join(secrets.choice(CODE_LETTERS) for _ in range(CODE_LENGTH))
        if conn.execute("SELECT 1 FROM classes WHERE code = ?", (code,)).fetchone() is None:
            return code
    raise HTTPException(status_code=500, detail="Couldn't make a code. Please try again.")


def _own_class(conn, teacher_id, class_id):
    """The class row, or a 404. This check stops a teacher from opening another teacher's class."""
    row = conn.execute("SELECT * FROM classes WHERE id = ? AND teacher_id = ?", (class_id, teacher_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Class not found.")
    return row


def _class_card(conn, row):
    count = conn.execute("SELECT COUNT(*) FROM class_members WHERE class_id = ?", (row["id"],)).fetchone()[0]
    return {"id": row["id"], "name": row["name"], "code": row["code"],
            "hint_mode": bool(row["hint_mode"]), "students": count}


def _clean_name(text):
    return re.sub(r"[\x00-\x1f\x7f]", "", text).strip()


# ---------- Teacher routes ----------
class ClassRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@router.post("")
def create_class(req: ClassRequest, user=Depends(teacher_user)):
    CHANGES_PER_TEACHER.hit(user["id"])
    name = _clean_name(req.name)
    if not name:
        raise HTTPException(status_code=400, detail="Please give the class a name.")
    with _db() as conn:
        if conn.execute("SELECT COUNT(*) FROM classes WHERE teacher_id = ?", (user["id"],)).fetchone()[0] >= MAX_CLASSES:
            raise HTTPException(status_code=400, detail=f"You can have up to {MAX_CLASSES} classes.")
        class_id = conn.execute(
            "INSERT INTO classes (teacher_id, name, code, hint_mode, created_at) VALUES (?, ?, ?, 0, ?) RETURNING id",
            (user["id"], name, _new_code(conn), int(time.time()))).fetchone()[0]
        return _class_card(conn, _own_class(conn, user["id"], class_id))


@router.get("")
def my_classes(user=Depends(teacher_user)):
    with _db() as conn:
        rows = conn.execute("SELECT * FROM classes WHERE teacher_id = ? ORDER BY id", (user["id"],)).fetchall()
        return {"classes": [_class_card(conn, r) for r in rows]}


@router.get("/{class_id}")
def class_details(class_id: int, user=Depends(teacher_user)):
    """Everything the teacher dashboard shows for one class."""
    now = int(time.time())
    week_ago = now - 7 * 24 * 3600
    month_ago = now - 30 * 24 * 3600
    first_day = time.strftime("%Y-%m-%d", time.gmtime(week_ago))
    with _db() as conn:
        cls = _own_class(conn, user["id"], class_id)
        members = conn.execute(
            """SELECT users.id, users.name, users.email, class_members.joined_at
               FROM class_members JOIN users ON users.id = class_members.student_id
               WHERE class_members.class_id = ? ORDER BY users.name""", (class_id,)).fetchall()
        students = []
        by_subject = {name: 0 for name in SUBJECTS.values()}
        topics = defaultdict(lambda: [0, 0, set()])  # topic -> [score sum %, quizzes, students]
        for m in members:
            sid = m["id"]
            week = conn.execute("SELECT kind, subject FROM activity WHERE user_id = ? AND created_at > ?",
                                (sid, week_ago)).fetchall()
            for r in week:
                if r["kind"] == "question":
                    name = SUBJECTS.get(r["subject"], r["subject"])
                    by_subject[name] = by_subject.get(name, 0) + 1
            last = conn.execute("SELECT MAX(created_at) FROM activity WHERE user_id = ?", (sid,)).fetchone()[0]
            road = conn.execute("SELECT percent FROM progress WHERE user_id = ?", (sid,)).fetchone()
            quizzes = conn.execute("SELECT topic, score, total, created_at FROM quiz_results WHERE user_id = ? AND created_at > ?",
                                   (sid, month_ago)).fetchall()
            cards = conn.execute("SELECT COALESCE(SUM(count), 0) FROM card_reviews WHERE user_id = ? AND day >= ?",
                                 (sid, first_day)).fetchone()[0]
            week_quiz = [q for q in quizzes if q["created_at"] > week_ago]
            for q in quizzes:
                t = topics[q["topic"].strip().lower()[:60]]
                t[0] += q["score"] * 100 / q["total"]
                t[1] += 1
                t[2].add(sid)
            students.append({
                "id": sid, "name": m["name"], "email": m["email"], "joined_at": m["joined_at"],
                "questions_week": sum(1 for r in week if r["kind"] == "question"),
                "hints_week": sum(1 for r in week if r["kind"] == "hint"),
                "quizzes_week": len(week_quiz),
                "quiz_average": round(sum(q["score"] * 100 / q["total"] for q in quizzes) / len(quizzes)) if quizzes else None,
                "cards_week": int(cards),
                "roadmap_percent": road["percent"] if road else None,
                "last_active": last,
            })
    active = [s for s in students if s["last_active"] and s["last_active"] > week_ago]
    averages = [s["quiz_average"] for s in students if s["quiz_average"] is not None]
    hard = sorted(
        ({"topic": t, "average": round(v[0] / v[1]), "quizzes": v[1], "students": len(v[2])}
         for t, v in topics.items() if v[0] / v[1] < WEAK_SCORE),
        key=lambda x: x["average"])[:8]
    return {
        **_class_card_from(cls, len(students)),
        "students_list": students,
        "active_week": len(active),
        "questions_week": sum(s["questions_week"] for s in students),
        "quiz_average": round(sum(averages) / len(averages)) if averages else None,
        "by_subject": by_subject,
        "hard_topics": hard,
    }


def _class_card_from(row, count):
    return {"id": row["id"], "name": row["name"], "code": row["code"],
            "hint_mode": bool(row["hint_mode"]), "students": count}


class HintModeRequest(BaseModel):
    hint_mode: bool


@router.post("/{class_id}/mode")
def set_class_mode(class_id: int, req: HintModeRequest, user=Depends(teacher_user)):
    CHANGES_PER_TEACHER.hit(user["id"])
    with _db() as conn:
        _own_class(conn, user["id"], class_id)
        conn.execute("UPDATE classes SET hint_mode = ? WHERE id = ?", (1 if req.hint_mode else 0, class_id))
    return {"hint_mode": req.hint_mode}


@router.post("/{class_id}/code")
def new_class_code(class_id: int, user=Depends(teacher_user)):
    """A new join code (the old one stops working). Students already in the class stay."""
    CHANGES_PER_TEACHER.hit(user["id"])
    with _db() as conn:
        _own_class(conn, user["id"], class_id)
        code = _new_code(conn)
        conn.execute("UPDATE classes SET code = ? WHERE id = ?", (code, class_id))
    return {"code": code}


@router.delete("/{class_id}/students/{student_id}")
def remove_student(class_id: int, student_id: int, user=Depends(teacher_user)):
    with _db() as conn:
        _own_class(conn, user["id"], class_id)
        conn.execute("DELETE FROM class_members WHERE class_id = ? AND student_id = ?", (class_id, student_id))
    return {"ok": True}


@router.delete("/{class_id}")
def delete_class(class_id: int, user=Depends(teacher_user)):
    with _db() as conn:
        _own_class(conn, user["id"], class_id)
        conn.execute("DELETE FROM class_members WHERE class_id = ?", (class_id,))
        conn.execute("DELETE FROM classes WHERE id = ?", (class_id,))
    return {"ok": True}


# ---------- Student routes ----------
class JoinRequest(BaseModel):
    code: str = Field(max_length=20)


def _student_classes(conn, student_id):
    rows = conn.execute(
        """SELECT classes.id, classes.name, classes.hint_mode, users.name AS teacher
           FROM class_members JOIN classes ON classes.id = class_members.class_id
           JOIN users ON users.id = classes.teacher_id
           WHERE class_members.student_id = ? ORDER BY class_members.joined_at""", (student_id,)).fetchall()
    return [{"id": r["id"], "name": r["name"], "teacher": r["teacher"], "hint_mode": bool(r["hint_mode"])} for r in rows]


@router.post("/join")
def join_class(req: JoinRequest, request: Request, user=Depends(student_user)):
    JOIN_PER_USER.hit(user["id"])
    JOIN_PER_IP.hit(client_ip(request))
    code = _clean_code(req.code)
    with _db() as conn:
        cls = conn.execute("SELECT * FROM classes WHERE code = ?", (code,)).fetchone()
        if cls is None:
            raise HTTPException(status_code=400, detail="That class code is wrong. Check it with your teacher.")
        if conn.execute("SELECT 1 FROM class_members WHERE class_id = ? AND student_id = ?",
                        (cls["id"], user["id"])).fetchone() is None:
            if conn.execute("SELECT COUNT(*) FROM class_members WHERE class_id = ?", (cls["id"],)).fetchone()[0] >= MAX_STUDENTS:
                raise HTTPException(status_code=400, detail="This class is full.")
            if conn.execute("SELECT COUNT(*) FROM class_members WHERE student_id = ?", (user["id"],)).fetchone()[0] >= MAX_CLASSES_PER_STUDENT:
                raise HTTPException(status_code=400, detail=f"You can be in up to {MAX_CLASSES_PER_STUDENT} classes.")
            conn.execute("INSERT INTO class_members (class_id, student_id, joined_at) VALUES (?, ?, ?)",
                         (cls["id"], user["id"], int(time.time())))
        return {"classes": _student_classes(conn, user["id"])}


@router.get("/mine/list")
def my_student_classes(user=Depends(student_user)):
    with _db() as conn:
        return {"classes": _student_classes(conn, user["id"])}


@router.delete("/mine/{class_id}")
def leave_class(class_id: int, user=Depends(student_user)):
    with _db() as conn:
        conn.execute("DELETE FROM class_members WHERE class_id = ? AND student_id = ?", (class_id, user["id"]))
        return {"classes": _student_classes(conn, user["id"])}
