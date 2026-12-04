from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile

from .model import Exam
from .printed_id import valid_id

ROSTER_SCHEMA = """
CREATE TABLE IF NOT EXISTS exam_roster (
    exam_id INTEGER NOT NULL REFERENCES exams(id), external_id TEXT NOT NULL COLLATE NOCASE,
    name TEXT NOT NULL, PRIMARY KEY(exam_id, external_id)
)
"""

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
CREATE TABLE IF NOT EXISTS published_results (
    result_id INTEGER PRIMARY KEY REFERENCES results(id) ON DELETE CASCADE,
    published_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS version_settings (
    version_id INTEGER PRIMARY KEY REFERENCES versions(id) ON DELETE CASCADE,
    passing_percentage INTEGER NOT NULL CHECK(passing_percentage BETWEEN 0 AND 100)
);
"""


class Repository:
    def __init__(self, path=None):
        self.path = Path(path) if path else Path(__file__).resolve().parents[1] / "data" / "grades.sqlite"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(exam_roster)")}
            if "token" in columns:
                db.execute("ALTER TABLE exam_roster RENAME TO old_exam_roster")
                db.execute(ROSTER_SCHEMA)
                db.execute("INSERT INTO exam_roster SELECT exam_id, external_id, name FROM old_exam_roster")
                db.execute("DROP TABLE old_exam_roster")
            else:
                db.execute(ROSTER_SCHEMA)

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

    def save_exam(self, exam, passing_percentage=None):
        with self.transaction() as db:
            version = self._insert_exam_version(db, exam)
            if passing_percentage is not None:
                db.execute("INSERT INTO version_settings VALUES (?, ?)", (version, passing_percentage))
            elif exam.version_id:
                self._copy_version_settings(db, exam.version_id, version)
            return version

    @staticmethod
    def _copy_version_settings(db, old, new):
        db.execute("INSERT INTO version_settings(version_id, passing_percentage) "
                   "SELECT ?, passing_percentage FROM version_settings WHERE version_id=?", (new, old))

    def passing_percentage(self, version_id):
        with self.transaction() as db:
            row = db.execute("SELECT passing_percentage FROM version_settings WHERE version_id=?",
                             (version_id,)).fetchone()
            return row[0] if row else 50

    @staticmethod
    def _insert_exam_version(db, exam):
        exam_id = exam.exam_id or db.execute("INSERT INTO exams DEFAULT VALUES").lastrowid
        version = db.execute("INSERT INTO versions(exam_id,title,subject,choices,marks) "
                             "VALUES(?,?,?,?,?)", (exam_id, exam.title, exam.subject,
                                                   exam.choices, exam.marks)).lastrowid
        db.executemany("INSERT INTO questions VALUES(?,?,?)",
                       ((version, index, answer) for index, answer in enumerate(exam.key, 1)))
        return version

    def save_answer_key(self, exam, answers):
        if len(answers) != len(exam.key):
            raise ValueError("The key must include every question in this exam.")
        updated = replace(exam, key=tuple(answers))
        with self.transaction() as db:
            db.execute("BEGIN IMMEDIATE")
            latest = db.execute("SELECT * FROM versions WHERE exam_id=? ORDER BY id DESC LIMIT 1",
                                (exam.exam_id,)).fetchone()
            if latest is None or self._exam(db, latest) != exam:
                raise ValueError("This exam changed. Open the latest version and check the key again.")
            if updated.key == exam.key:
                return exam.version_id
            version = self._insert_exam_version(db, updated)
            self._copy_version_settings(db, exam.version_id, version)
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

    def import_roster(self, exam_id, entries):
        prepared = [self._student(name, external_id) for name, external_id in entries]
        if any(not name or not external_id for name, external_id in prepared):
            raise ValueError("Each roster row needs a name and student ID.")
        if any(not valid_id(external_id) for _, external_id in prepared):
            raise ValueError("Automatic identification needs a student ID with 1–16 digits.")
        ids = [external_id.casefold() for _, external_id in prepared]
        if not ids or len(set(ids)) != len(ids):
            raise ValueError("Supply a nonempty roster with unique student IDs.")
        with self.transaction() as db:
            db.executemany(
                "INSERT INTO exam_roster(exam_id,external_id,name) VALUES(?,?,?) "
                "ON CONFLICT(exam_id,external_id) DO UPDATE SET name=excluded.name",
                ((exam_id, external_id, name) for name, external_id in prepared))

    def roster(self, exam_id):
        with self.transaction() as db:
            return [tuple(row) for row in db.execute(
                "SELECT name,external_id FROM exam_roster WHERE exam_id=? ORDER BY name,external_id",
                (exam_id,))]

    def identity(self, exam_id, student_id):
        with self.transaction() as db:
            row = db.execute("SELECT name,external_id FROM exam_roster WHERE exam_id=? AND external_id=?",
                             (exam_id, student_id)).fetchone()
            return tuple(row) if row else None

    def has_roster(self, exam_id):
        with self.transaction() as db:
            return db.execute("SELECT 1 FROM exam_roster WHERE exam_id=? LIMIT 1",
                              (exam_id,)).fetchone() is not None

    def saved_names_for_id(self, student_id):
        with self.transaction() as db:
            rows = db.execute(
                "SELECT DISTINCT s.name FROM students s JOIN results r ON r.student_id=s.id "
                "WHERE s.external_id=? COLLATE NOCASE ORDER BY s.name", (student_id,))
            return [row[0] for row in rows]

    def sync_workbook(self, exam_id):
        from .reports import excel_report, grade_rows

        folder = self.path.parent / f"{self.path.stem}-exports"
        folder.mkdir(exist_ok=True)
        target = folder / f"exam-{exam_id:06d}.xlsx"
        # Serialize snapshot publication across sessions and worker processes.
        with self.transaction() as db:
            db.execute("BEGIN IMMEDIATE")
            payload = excel_report(grade_rows(self.records(exam_id)), columns=("name", "id", "grade"))
            with NamedTemporaryFile(dir=folder, suffix=".tmp", delete=False) as temp:
                scratch = Path(temp.name)
                temp.write(payload)
            try:
                scratch.replace(target)
            finally:
                scratch.unlink(missing_ok=True)
        return target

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
            if student_id and db.execute(
                "SELECT 1 FROM results r JOIN students s ON s.id=r.student_id "
                "WHERE r.exam_id=? AND s.external_id=? COLLATE NOCASE",
                (exam.exam_id, student_id),
            ).fetchone():
                raise ValueError("This student already has a finalized result for this examination.")
            student = db.execute("INSERT INTO students(name,external_id) VALUES(?,?)",
                                 (name, student_id)).lastrowid
            result = db.execute("INSERT INTO results(exam_id,version_id,student_id,image_hash,source,"
                                "summary,annotation) VALUES(?,?,?,?,?,?,?)",
                                (exam.exam_id, exam.version_id, student, digest, source,
                                 json.dumps(summary), annotation)).lastrowid
            db.executemany("INSERT INTO question_results VALUES(?,?,?)",
                           ((result, row["Question"], json.dumps(row)) for row in rows))
        return result

    def records(self, exam_id=0, search="", *, limit=None, offset=0, exam_scope=None,
                minimum_grade=None, reviewed=None, sort="recent"):
        scope = tuple(exam_scope) if exam_scope is not None else None
        if scope == ():
            return []
        filters, bindings = [], []
        if exam_id:
            filters.append("r.exam_id=?")
            bindings.append(exam_id)
        if scope:
            filters.append("r.exam_id IN (" + ",".join("?" for _ in scope) + ")")
            bindings.extend(scope)
        if term := search.strip().casefold():
            filters.append("(instr(casefold(s.name), ?) > 0 OR instr(casefold(s.external_id), ?) > 0)")
            bindings.extend((term, term))
        if minimum_grade is not None:
            filters.append("json_extract(r.summary, '$.Percentage') >= ?")
            bindings.append(minimum_grade)
        if reviewed is not None:
            overrides = "EXISTS (SELECT 1 FROM question_results q WHERE q.result_id=r.id AND json_extract(q.detail, '$.Reviewed')=1)"
            filters.append(overrides if reviewed else "NOT " + overrides)
        order = {"recent": "r.id DESC", "name": "casefold(s.name), r.id DESC",
                 "grade": "json_extract(r.summary, '$.Percentage') DESC, r.id DESC"}.get(sort, "r.id DESC")
        where = " WHERE " + " AND ".join(filters) if filters else ""
        with self.transaction() as db:
            db.create_function("casefold", 1, str.casefold, deterministic=True)
            query = db.execute("""
                SELECT r.id, r.version_id, r.source, r.created, r.summary, v.title,
                       s.name, s.external_id
                FROM results r JOIN students s ON s.id=r.student_id
                JOIN versions v ON v.id=r.version_id
                """ + where + " ORDER BY " + order + " LIMIT ? OFFSET ?",
                (*bindings, -1 if limit is None else limit, offset))
            return [{"Record": row["id"], "Exam": row["title"], "Revision": row["version_id"],
                     "Student": row["name"], "Student ID": row["external_id"],
                     "Image": row["source"], "Saved (UTC)": row["created"], **json.loads(row["summary"])}
                    for row in query]

    def detail(self, result):
        with self.transaction() as db:
            record = db.execute("SELECT annotation FROM results WHERE id=?", (result,)).fetchone()
            if record is None:
                raise ValueError("This result is no longer available.")
            rows = db.execute("SELECT detail FROM question_results WHERE result_id=? ORDER BY number",
                              (result,))
            return record[0], [json.loads(row[0]) for row in rows]

    def publication_counts(self, exam_id, version_id=None):
        with self.transaction() as db:
            counts = db.execute("""
                SELECT COUNT(*) AS total, COUNT(p.result_id) AS published,
                    COUNT(CASE WHEN p.result_id IS NULL AND roster.external_id IS NOT NULL THEN 1 END)
                        AS ready
                FROM results r JOIN students s ON s.id=r.student_id
                LEFT JOIN exam_roster roster ON roster.exam_id=r.exam_id
                    AND roster.external_id=s.external_id AND roster.name=s.name
                LEFT JOIN published_results p ON p.result_id=r.id
                WHERE r.exam_id=? AND (? IS NULL OR r.version_id=?)
                """, (exam_id, version_id, version_id)).fetchone()
            return dict(counts)

    def publish_scores(self, exam_id, version_id=None):
        with self.transaction() as db:
            return db.execute("""
                INSERT OR IGNORE INTO published_results(result_id)
                SELECT r.id FROM results r JOIN students s ON s.id=r.student_id
                JOIN exam_roster roster ON roster.exam_id=r.exam_id
                    AND roster.external_id=s.external_id AND roster.name=s.name
                WHERE r.exam_id=? AND (? IS NULL OR r.version_id=?)
                """, (exam_id, version_id, version_id)).rowcount

    def published_scores_for(self, student_id):
        if not valid_id(student_id):
            return []
        with self.transaction() as db:
            rows = db.execute("""
                SELECT v.title, v.subject, r.summary, p.published_at
                FROM published_results p JOIN results r ON r.id=p.result_id
                JOIN students s ON s.id=r.student_id
                JOIN exam_roster roster ON roster.exam_id=r.exam_id AND roster.external_id=s.external_id
                JOIN versions v ON v.id=r.version_id
                WHERE s.external_id=?
                ORDER BY p.published_at DESC, r.id DESC
                """, (student_id,))
            return [{"Exam": row["title"], "Subject": row["subject"],
                     "Published (UTC)": row["published_at"],
                     **{key: summary[key] for key in ("Score", "Maximum", "Percentage")}}
                    for row in rows for summary in (json.loads(row["summary"]),)]

    def published_grade_sheet(self, exam_id, version_id):
        with self.transaction() as db:
            rows = db.execute("""
                SELECT s.name, s.external_id, r.summary
                FROM published_results p JOIN results r ON r.id=p.result_id
                JOIN students s ON s.id=r.student_id
                WHERE r.exam_id=? AND r.version_id=?
                ORDER BY s.name COLLATE NOCASE, s.external_id
                """, (exam_id, version_id))
            return [{"name": row["name"], "id": row["external_id"],
                     "grade": json.loads(row["summary"])["Score"]} for row in rows]

    def update_student(self, result, name, student_id):
        name, student_id = self._student(name, student_id)
        with self.transaction() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM published_results WHERE result_id=?", (result,)).fetchone():
                raise ValueError("The student on a published result cannot be changed.")
            row = db.execute("SELECT exam_id FROM results WHERE id=?", (result,)).fetchone()
            if row is None:
                raise ValueError("This result is no longer available.")
            if student_id and db.execute(
                "SELECT 1 FROM results r JOIN students s ON s.id=r.student_id "
                "WHERE r.exam_id=? AND r.id<>? AND s.external_id=? COLLATE NOCASE",
                (row["exam_id"], result, student_id),
            ).fetchone():
                raise ValueError("This student ID already has a finalized result for this examination.")
            db.execute("UPDATE students SET name=?, external_id=? WHERE id="
                       "(SELECT student_id FROM results WHERE id=?)", (name, student_id, result))

    def delete(self, result):
        with self.transaction() as db:
            student = db.execute("SELECT student_id FROM results WHERE id=?", (result,)).fetchone()
            if student:
                db.execute("DELETE FROM results WHERE id=?", (result,))
                db.execute("DELETE FROM students WHERE id=?", (student[0],))

