from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

from scripts.generate_test_samples import DEMO
from src.access import StaffRepository, StudentRepository, account_scope
from src.model import Mark, grade
from src.reports import excel_report
from src.storage import Repository

ROOT = Path(__file__).resolve().parents[1]


def add_result(repo, exam, name, student_id, incorrect=0):
    marks = [Mark(("D" if i < incorrect else answer,), "Selected", 1.0)
             for i, answer in enumerate(exam.key)]
    summary, rows = grade(exam, marks)
    return repo.finalize(exam, name, student_id, "test.png", student_id.encode(),
                         summary, rows, b"fixture")


def test_portal_only_shows_own_published_scores(tmp_path):
    repo = Repository(tmp_path / "portal.sqlite")
    exam = repo.exam(repo.save_exam(DEMO))
    repo.import_roster(exam.exam_id, [("First", "0001"), ("Second", "0002"), ("Third", "0003")])
    first = add_result(repo, exam, "First", "0001")
    add_result(repo, exam, "Second", "0002", incorrect=1)
    add_result(repo, exam, "Unverified student", "0004")
    professor = StaffRepository(repo, "professor", [exam.exam_id])
    first_student = StudentRepository(repo, "0001")
    assert first_student.results() == []
    assert professor.publication_counts(exam.exam_id) == {"total": 3, "published": 0, "ready": 2}
    assert professor.publish_scores(exam.exam_id, exam.version_id + 1) == 0
    assert professor.publish_scores(exam.exam_id, exam.version_id) == 2
    assert professor.publish_scores(exam.exam_id, exam.version_id) == 0
    assert [row["Score"] for row in first_student.results()] == [20]
    assert [row["Score"] for row in StudentRepository(repo, "0002").results()] == [19]
    add_result(repo, exam, "Third", "0003")
    assert StudentRepository(repo, "0003").results() == []
    assert StudentRepository(repo, "0004").results() == []
    workbook = load_workbook(BytesIO(excel_report(professor.published_grade_sheet(exam.exam_id, exam.version_id))))
    try:
        assert list(workbook.active.values) == [
            ("name", "id", "grade"), ("First", "0001", 20), ("Second", "0002", 19)
        ]
    finally:
        workbook.close()
    assert professor.published_grade_sheet(exam.exam_id, exam.version_id + 1) == []
    with pytest.raises(PermissionError):
        StaffRepository(repo, "assistant", [exam.exam_id]).published_grade_sheet(exam.exam_id, exam.version_id)
    with pytest.raises(ValueError, match="published"):
        repo.update_student(first, "Second", "0002")
    with pytest.raises(PermissionError):
        StaffRepository(repo, "assistant", [exam.exam_id]).publish_scores(exam.exam_id)
    with pytest.raises(PermissionError):
        StaffRepository(repo, "professor", []).publish_scores(exam.exam_id)
    repo.delete(first)
    assert first_student.results() == []


def test_student_mode_uses_server_assigned_id(tmp_path, monkeypatch):
    path = tmp_path / "demo.sqlite"
    repo = Repository(path)
    exam = repo.exam(repo.save_exam(DEMO))
    repo.import_roster(exam.exam_id, [("First", "0001"), ("Second", "0002")])
    add_result(repo, exam, "First", "0001")
    add_result(repo, exam, "Second", "0002", incorrect=1)
    repo.publish_scores(exam.exam_id)
    monkeypatch.delenv("BUBBLE_GRADER_STAFF_POLICY", raising=False)
    monkeypatch.setenv("BUBBLE_GRADER_DB", str(path))
    monkeypatch.setenv("BUBBLE_GRADER_DEMO_STUDENT_ID", "0001")
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20)
    app.query_params["student_id"] = "0002"
    app.run()
    assert not app.exception
    assert app.title[0].value == "My Results"
    assert [metric.value for metric in app.metric] == ["20 / 20"]
    assert not app.text_input and not app.file_uploader


def test_account_routing_requires_approved_identity():
    policy = {"issuer": "university-issuer", "staff": {"faculty": {"role": "professor", "exams": [1]}},
              "students": {"learner": {"student_id": "0001"}}}
    assert account_scope(policy, "university-issuer", "faculty") == ("professor", (1,), None)
    assert account_scope(policy, "university-issuer", "learner") == ("student", (), "0001")
    with pytest.raises(ValueError, match="Unknown"):
        account_scope(policy, "other-issuer", "learner")
    with pytest.raises(KeyError):
        account_scope(policy, "university-issuer", "unlisted")
    policy["students"]["duplicate"] = {"student_id": "0001"}
    with pytest.raises(ValueError, match="one account"):
        account_scope(policy, "university-issuer", "learner")


def test_demo_account_picker_switches_roles_without_shared_widgets(tmp_path, monkeypatch):
    import src.demo as demo

    isolated = tmp_path / "sample-role.sqlite"
    monkeypatch.setattr(demo, "ROLE_DEMO_DB", isolated)
    monkeypatch.delenv("BUBBLE_GRADER_STAFF_POLICY", raising=False)
    monkeypatch.setenv("BUBBLE_GRADER_ROLE_DEMO", "1")
    monkeypatch.setenv("BUBBLE_GRADER_DB", str(tmp_path / "untouched.sqlite"))
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25)
    app.query_params["role"] = "staff"
    app.run()
    assert not app.exception
    assert app.title[0].value == "Choose a demo account"
    app.button[0].click().run()
    assert app.title[0].value == "My Results"
    assert [metric.value for metric in app.metric] == ["18 / 20"]
    assert not app.file_uploader
    assert "role" not in app.query_params
    next(button for button in app.button if button.label == "Change demo account").click().run()
    assert app.title[0].value == "Choose a demo account"
    next(button for button in app.button if button.label == "Open staff demo").click().run()
    assert not app.exception
    assert app.title[0].value == "Dashboard"
    assert not (tmp_path / "untouched.sqlite").exists()

