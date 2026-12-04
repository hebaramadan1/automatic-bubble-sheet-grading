from pathlib import Path
import json

import streamlit as st

from .printed_id import valid_id


class StudentRepository:
    def __init__(self, repository, student_id):
        self._repository = repository
        self._student_id = student_id

    def results(self):
        return self._repository.published_scores_for(self._student_id)


class StaffRepository:
    """Apply course assignments before every read or write in shared mode."""

    def __init__(self, repository, role, exams):
        self.repository = repository
        self.role = role
        self.exams_allowed = frozenset(exams)

    @property
    def manages_exams(self):
        return self.role in {"admin", "professor", "demo"}

    def require_exam(self, exam_id):
        if self.role != "admin" and exam_id not in self.exams_allowed:
            raise PermissionError("You are not assigned to this examination.")

    def require_manager(self):
        if not self.manages_exams:
            raise PermissionError("This operation requires a professor or administrator.")

    def exams(self):
        return [exam for exam in self.repository.exams()
                if self.role == "admin" or exam.exam_id in self.exams_allowed]

    def exam(self, version_id):
        exam = self.repository.exam(version_id)
        self.require_exam(exam.exam_id)
        return exam

    def revisions(self, exam_id):
        self.require_exam(exam_id)
        return self.repository.revisions(exam_id)

    def save_exam(self, exam):
        self.require_manager()
        if exam.exam_id or self.role != "admin":
            self.require_exam(exam.exam_id)
        return self.repository.save_exam(exam)

    def save_answer_key(self, exam, answers):
        self.require_manager()
        self.require_exam(exam.exam_id)
        return self.repository.save_answer_key(exam, answers)

    def roster(self, exam_id):
        self.require_manager()
        self.require_exam(exam_id)
        return self.repository.roster(exam_id)

    def import_roster(self, exam_id, entries):
        self.require_manager()
        self.require_exam(exam_id)
        return self.repository.import_roster(exam_id, entries)

    def identity(self, exam_id, student_id):
        self.require_exam(exam_id)
        return self.repository.identity(exam_id, student_id)

    def has_roster(self, exam_id):
        self.require_exam(exam_id)
        return self.repository.has_roster(exam_id)

    def finalize(self, exam, *args):
        self.require_exam(exam.exam_id)
        return self.repository.finalize(exam, *args)

    def sync_workbook(self, exam_id):
        self.require_exam(exam_id)
        return self.repository.sync_workbook(exam_id)

    def publication_counts(self, exam_id, version_id=None):
        self.require_manager()
        self.require_exam(exam_id)
        return self.repository.publication_counts(exam_id, version_id)

    def publish_scores(self, exam_id, version_id=None):
        self.require_manager()
        self.require_exam(exam_id)
        return self.repository.publish_scores(exam_id, version_id)

    def published_grade_sheet(self, exam_id, version_id):
        self.require_manager()
        self.require_exam(exam_id)
        return self.repository.published_grade_sheet(exam_id, version_id)

    def records(self, exam_id=0, search="", *, limit=None, offset=0):
        if exam_id:
            self.require_exam(exam_id)
        return self.repository.records(exam_id, search, limit=limit, offset=offset,
                                       exam_scope=None if self.role == "admin" else self.exams_allowed)

    def detail(self, result):
        self._require_result(result)
        return self.repository.detail(result)

    def update_student(self, result, name, student_id):
        self.require_manager()
        exam = self._require_result(result)
        self.repository.update_student(result, name, student_id)
        self.repository.sync_workbook(exam.exam_id)

    def delete(self, result):
        self.require_manager()
        exam = self._require_result(result)
        self.repository.delete(result)
        self.repository.sync_workbook(exam.exam_id)

    def _require_result(self, result):
        record = next((row for row in self.records() if row["Record"] == result), None)
        if not record:
            raise PermissionError("You are not assigned to this result.")
        return self.exam(record["Revision"])


def account_scope(policy, issuer, subject):
    if issuer != policy["issuer"] or not subject:
        raise ValueError("Unknown identity provider or account.")
    staff = policy.get("staff", {})
    students = policy.get("students", {})
    if subject in staff and subject in students:
        raise ValueError("An account can only have one portal role.")
    if subject in students:
        student_id = students[subject]["student_id"]
        if not isinstance(student_id, str) or not valid_id(student_id):
            raise ValueError("Invalid student account link.")
        if sum(entry["student_id"] == student_id for entry in students.values()) != 1:
            raise ValueError("A student ID can only be linked to one account.")
        return "student", (), student_id
    account = staff[subject]
    role = account["role"]
    exams = tuple(sorted({int(value) for value in account.get("exams", [])}))
    if role not in {"admin", "professor", "assistant"} or any(exam < 1 for exam in exams):
        raise ValueError("Invalid staff assignment.")
    return role, exams, None


def university_access(repository, policy_path):
    if not st.user.is_logged_in:
        st.title("University sign-in")
        if st.button("Sign in with your university account", type="primary"):
            st.login()
        st.stop()
    try:
        policy = json.loads(Path(policy_path).read_text(encoding="utf-8-sig"))
        role, exams, student_id = account_scope(policy, st.user.get("iss"), st.user["sub"])
    except (KeyError, OSError, TypeError, ValueError):
        st.error("Your account has no access to this app. Ask your university administrator.")
        if st.button("Sign out"):
            st.logout()
        st.stop()
    signature = (st.user["sub"], role, exams, student_id)
    if st.session_state.get("university_scope") != signature:
        st.session_state.clear()
        st.session_state["university_scope"] = signature
    if st.sidebar.button("Sign out"):
        st.session_state.clear()
        st.logout()
    if role == "student":
        return StudentRepository(repository, student_id)
    return StaffRepository(repository, role, exams)

