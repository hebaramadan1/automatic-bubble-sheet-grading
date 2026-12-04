from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from .model import Exam

SCHEMA = """
CREATE TABLE IF NOT EXISTS exams (
    id INTEGER PRIMARY KEY, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS versions (
    id INTEGER PRIMARY KEY, exam_id INTEGER NOT NULL REFERENCES exams(id),
    title TEXT NOT NULL, subject TEXT NOT NULL,
    choices INTEGER NOT NULL CHECK(choices BETWEEN 2 AND 6),
    marks REAL NOT NULL CHECK(marks > 0),
    template_version INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS questions (
    version_id INTEGER NOT NULL REFERENCES versions(id),
    number INTEGER NOT NULL CHECK(number BETWEEN 1 AND 80), answer TEXT NOT NULL,
    PRIMARY KEY(version_id, number)
);
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, external_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY, exam_id INTEGER NOT NULL REFERENCES exams(id),
    version_id INTEGER NOT NULL REFERENCES versions(id),
    student_id INTEGER NOT NULL REFERENCES students(id),
    image_hash TEXT NOT NULL, source TEXT NOT NULL, summary TEXT NOT NULL,
    annotation BLOB NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(exam_id, image_hash)
);
CREATE TABLE IF NOT EXISTS question_results (
    result_id INTEGER NOT NULL REFERENCES results(id) ON DELETE CASCADE,
    number INTEGER NOT NULL, detail TEXT NOT NULL, PRIMARY KEY(result_id, number)
);
"""


class Repository:
    def __init__(self, path=None):
        self.path = Path(path) if path else Path(__file__).resolve().parents[1] / "data" / "grades.sqlite"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def save_exam(self, exam):
        with self.transaction() as db:
            exam_id = exam.exam_id or db.execute("INSERT INTO exams DEFAULT VALUES").lastrowid
            version = db.execute("INSERT INTO versions(exam_id,title,subject,choices,marks) "
                                 "VALUES(?,?,?,?,?)", (exam_id, exam.title, exam.subject,
                                                       exam.choices, exam.marks)).lastrowid
            db.executemany("INSERT INTO questions VALUES(?,?,?)",
                           ((version, index, answer) for index, answer in enumerate(exam.key, 1)))
        return version

    def exams(self):
        with self.transaction() as db:
            items = db.execute("SELECT * FROM versions WHERE id IN "
                               "(SELECT MAX(id) FROM versions GROUP BY exam_id) ORDER BY id DESC")
            return [self._exam(db, row) for row in items]

    def exam(self, version_id):
        with self.transaction() as db:
            row = db.execute("SELECT * FROM versions WHERE id=?", (version_id,)).fetchone()
            return self._exam(db, row)

    def revisions(self, exam_id):
        with self.transaction() as db:
            items = db.execute("SELECT * FROM versions WHERE exam_id=? ORDER BY id DESC", (exam_id,))
            return [self._exam(db, row) for row in items]

    @staticmethod
    def _exam(db, row):
        answers = db.execute("SELECT answer FROM questions WHERE version_id=? ORDER BY number",
                             (row["id"],))
        return Exam(row["title"], row["subject"], row["choices"], row["marks"],
                    tuple(answer[0] for answer in answers), row["exam_id"], row["id"])

    @staticmethod
    def _student(name, student_id):
        name, student_id = name.strip(), student_id.strip()
        if not (name or student_id) or max(len(name), len(student_id)) > 100:
            raise ValueError("Enter a student name or ID of at most 100 characters.")
        return name, student_id

    @staticmethod
    def _check_student_id(db, exam_id, student_id, exclude_result=None):
        if not student_id:
            return
        db.create_function("casefold", 1, str.casefold, deterministic=True)
        duplicate = db.execute("""
            SELECT 1 FROM results r JOIN students s ON s.id=r.student_id
            WHERE r.exam_id=? AND casefold(s.external_id)=? AND r.id IS NOT ?
            LIMIT 1
            """, (exam_id, student_id.casefold(), exclude_result)).fetchone()
        if duplicate:
            raise ValueError("This student ID already has a finalized result for this examination.")

    def finalize(self, exam, name, student_id, source, data, summary, rows, annotation):
        name, student_id = self._student(name, student_id)
        if summary["Ambiguous"]:
            raise ValueError("Resolve ambiguous answers before finalizing.")
        if exam != self.exam(exam.version_id):
            raise ValueError("Save the examination configuration before finalizing.")
        digest = sha256(data).hexdigest()
        with self.transaction() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM results WHERE exam_id=? AND image_hash=?",
                          (exam.exam_id, digest)).fetchone():
                raise ValueError("This image already has a finalized result for this examination.")
            self._check_student_id(db, exam.exam_id, student_id)
            student = db.execute("INSERT INTO students(name,external_id) VALUES(?,?)",
                                 (name, student_id)).lastrowid
            result = db.execute("INSERT INTO results(exam_id,version_id,student_id,image_hash,source,"
                                "summary,annotation) VALUES(?,?,?,?,?,?,?)",
                                (exam.exam_id, exam.version_id, student, digest, source,
                                 json.dumps(summary), annotation)).lastrowid
            db.executemany("INSERT INTO question_results VALUES(?,?,?)",
                           ((result, row["Question"], json.dumps(row)) for row in rows))
        return result

    def records(self, exam_id=0, search=""):
        with self.transaction() as db:
            query = db.execute("""
                SELECT r.id, r.version_id, r.source, r.created, r.summary, v.title,
                       s.name, s.external_id
                FROM results r JOIN students s ON s.id=r.student_id
                JOIN versions v ON v.id=r.version_id
                WHERE (?=0 OR r.exam_id=?) ORDER BY r.id DESC
                """, (exam_id, exam_id))
            query_text = search.strip().casefold()
            return [{"Record": row["id"], "Exam": row["title"], "Revision": row["version_id"],
                     "Student": row["name"], "Student ID": row["external_id"],
                     "Image": row["source"], "Saved (UTC)": row["created"], **json.loads(row["summary"])}
                    for row in query if query_text in row["name"].casefold()
                    or query_text in row["external_id"].casefold()]

    def detail(self, result):
        with self.transaction() as db:
            record = db.execute("SELECT annotation FROM results WHERE id=?", (result,)).fetchone()
            if record is None:
                raise ValueError("This result is no longer available.")
            rows = db.execute("SELECT detail FROM question_results WHERE result_id=? ORDER BY number",
                              (result,))
            return record[0], [json.loads(row[0]) for row in rows]

    def update_student(self, result, name, student_id):
        name, student_id = self._student(name, student_id)
        with self.transaction() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT exam_id FROM results WHERE id=?", (result,)).fetchone()
            if row is None:
                raise ValueError("This result is no longer available.")
            self._check_student_id(db, row["exam_id"], student_id, exclude_result=result)
            db.execute("UPDATE students SET name=?, external_id=? WHERE id="
                       "(SELECT student_id FROM results WHERE id=?)", (name, student_id, result))

    def delete(self, result):
        with self.transaction() as db:
            student = db.execute("SELECT student_id FROM results WHERE id=?", (result,)).fetchone()
            if student:
                db.execute("DELETE FROM results WHERE id=?", (result,))
                db.execute("DELETE FROM students WHERE id=?", (student[0],))

