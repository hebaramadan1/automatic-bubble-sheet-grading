from pathlib import Path

from streamlit.testing.v1 import AppTest

from scripts.generate_test_samples import DEMO, sample
from src.model import grade, review
from src.storage import Repository
from src.vision import annotate, png, process

ROOT = Path(__file__).resolve().parents[1]


def test_dashboard(tmp_path, monkeypatch):
    monkeypatch.setenv("BUBBLE_GRADER_DB", str(tmp_path / "dashboard.sqlite"))
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    assert not app.exception
    assert app.title[0].value == "Dashboard"
    assert len(app.metric) == 3


def test_role_picker_opens_an_empty_instructor_workspace(monkeypatch):
    monkeypatch.delenv("BUBBLE_GRADER_DB", raising=False)
    monkeypatch.delenv("BUBBLE_GRADER_STAFF_POLICY", raising=False)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    assert app.title[0].value == "Choose a demo account"
    next(button for button in app.button if button.label == "Open instructor demo").click().run()
    assert not app.exception
    assert str(app.metric[0].value) == "0"
    assert str(app.metric[1].value) == "0"
    next(button for button in app.button if button.label == "Switch demo account").click().run()
    next(button for button in app.button if button.label == "Open student demo").click().run()
    assert not app.exception and app.title[0].value == "My Results"


def test_instructor_flow(tmp_path):
    path = tmp_path / "exam.sqlite"
    app = AppTest.from_string(
        f"from src.screens import setup\nfrom src.storage import Repository\n"
        f"setup(Repository({str(path)!r}))"
    ).run()
    assert not app.exception
    assert [tab.label for tab in app.tabs] == ["Exam Details", "Model Answer", "Print Answer Sheets"]
    assert [widget.value for widget in app.number_input] == [20, 4, 1.0]
    app.text_input[0].set_value("Test Quiz")
    app.text_input[1].set_value("Digital Image Processing")
    app.button[0].click().run()
    assert not app.exception
    assert app.get("download_button")[0].label == "Download blank sheet"
    repo = Repository(path)
    assert repo.exams()[0].title == "Test Quiz"


def test_finalize_from_review(tmp_path):
    path = tmp_path / "result.sqlite"
    repo = Repository(path)
    exam = repo.exam(repo.save_exam(DEMO))
    data, _ = sample(exam, "aligned")
    scan = process(data, exam)
    app = AppTest.from_string(
        f"from src.review_ui import new_results\nfrom src.storage import Repository\n"
        f"new_results(Repository({str(path)!r}))"
    )
    app.session_state["batch_number"] = 1
    app.session_state["drafts"] = [{"exam": exam, "name": "demo.png", "data": data,
                                   "scan": scan, "marks": list(scan.marks)}]
    app.run()
    assert not app.exception
    assert app.button[0].disabled
    app.text_input[0].set_value("Demo student")
    app.selectbox[1].set_value("A")
    app.run()
    assert not app.exception
    assert not app.button[0].disabled
    app.button[0].click().run()
    assert not app.exception
    assert repo.records()[0]["Score"] == 17


def test_generator_and_analytics(tmp_path):
    path = tmp_path / "analytics.sqlite"
    repo = Repository(path)
    exam = repo.exam(repo.save_exam(DEMO))
    data, _ = sample(exam, "aligned")
    scan = process(data, exam)
    marks = list(scan.marks)
    marks[4] = review(marks[4], "A")
    summary, rows = grade(exam, marks)
    repo.finalize(exam, "Student", "123", "demo.png", data, summary, rows,
                  png(annotate(scan, exam, rows)))
    for screen in ("generator", "analytics"):
        app = AppTest.from_string(
            f"from src.screens import {screen}\nfrom src.storage import Repository\n"
            f"{screen}(Repository({str(path)!r}))"
        ).run()
        assert not app.exception


def test_batch_upload(tmp_path):
    path = tmp_path / "batch.sqlite"
    repo = Repository(path)
    exam = repo.exam(repo.save_exam(DEMO))
    data, _ = sample(exam, "aligned")
    script = (
        "import streamlit as st\n"
        "from src.review_ui import upload\n"
        "from src.storage import Repository\n"
        "st.session_state['routes'] = {'results': 'https://example.invalid'}\n"
        f"repo = Repository({str(path)!r})\n"
    )
    app = AppTest.from_string(script + "upload(repo)").run()
    app.radio[0].set_value("Several papers").run()
    app.file_uploader[0].set_value([
        ("demo.png", data, "image/png"),
        ("corrupt.png", b"broken", "image/png"),
    ]).run()
    app.button[0].click().run()
    assert not app.exception
    assert len(app.session_state["drafts"]) == 1
    assert app.session_state["scan_errors"][0][0] == "corrupt.png"
    assert app.metric[0].label == "Provisional score"
    assert app.metric[0].value.endswith(" / 20")


def test_demo_upload_matches_printed_id_before_running_handwriting_ocr(tmp_path, monkeypatch):
    path = tmp_path / "upload.sqlite"
    repo = Repository(path)
    exam = repo.exam(repo.save_exam(DEMO))
    repo.import_roster(exam.exam_id, [("\u0646\u0648\u0631 \u0639\u0644\u064a", "10001")])
    data, _ = sample(exam, "aligned")
    from src import review_ui

    monkeypatch.setattr(review_ui, "read_identity", lambda *args: ("\u0646\u0648\u0631 \u0639\u0644\u064a", "10001"))
    monkeypatch.setattr(review_ui, "handwriting_fields", lambda *args: ([], True))

    def unexpected_ocr(*args, **kwargs):
        raise AssertionError("A roster match should skip OCR.")

    monkeypatch.setattr(review_ui, "read_student_fields", unexpected_ocr)
    app = AppTest.from_string(
        "import streamlit as st\n"
        "from src.review_ui import upload\n"
        "from src.storage import Repository\n"
        "st.session_state['demo_storage'] = True\n"
        f"upload(Repository({str(path)!r}))"
    ).run()
    app.file_uploader[0].set_value(("demo.png", data, "image/png")).run()
    assert not app.exception
    assert app.metric[0].value.endswith(" / 20")
    assert app.session_state["drafts"][0]["metadata"] == ("\u0646\u0648\u0631 \u0639\u0644\u064a", "10001")
