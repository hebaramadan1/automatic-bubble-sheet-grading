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


def test_demo_sessions_do_not_share_results(monkeypatch):
    monkeypatch.delenv("BUBBLE_GRADER_DB", raising=False)
    first = AppTest.from_file(str(ROOT / "app.py")).run()
    store = first.session_state["demo_storage"]
    repo = Repository(Path(store.name) / "demo.sqlite")
    repo.save_exam(DEMO)
    first.run()
    second = AppTest.from_file(str(ROOT / "app.py")).run()
    assert not first.exception and not second.exception
    assert str(first.metric[0].value) == "1"
    assert str(second.metric[0].value) == "0"


def test_saved_result_is_hidden_until_selected(tmp_path):
    path = tmp_path / "private.sqlite"
    repo = Repository(path)
    exam = repo.exam(repo.save_exam(DEMO))
    data, _ = sample(exam, "aligned")
    scan = process(data, exam)
    marks = list(scan.marks)
    marks[4] = review(marks[4], "A")
    summary, rows = grade(exam, marks)
    repo.finalize(exam, "Demo learner", "00042", "demo.png", data, summary, rows,
                  png(annotate(scan, exam, rows)))
    app = AppTest.from_string(
        f"from src.review_ui import saved_results\nfrom src.storage import Repository\n"
        f"saved_results(Repository({str(path)!r}))"
    ).run()
    assert not app.metric
    app.text_input[0].set_value("00042").run()
    assert not app.metric
    app.selectbox[1].set_value(repo.records()[0]).run()
    assert not app.exception and app.metric[0].value == "17 / 20"


def test_instructor_flow(tmp_path):
    path = tmp_path / "exam.sqlite"
    app = AppTest.from_string(
        f"from src.screens import examination\nfrom src.storage import Repository\n"
        f"examination(Repository({str(path)!r}))"
    ).run()
    assert not app.exception
    assert [widget.value for widget in app.number_input] == [20, 4, 1.0]
    app.text_input[0].set_value("Test Quiz")
    app.text_input[1].set_value("Digital Image Processing")
    # A no-op page link keeps this test focused on the page's widgets.
    app.session_state["routes"] = {"print": "https://example.invalid"}
    app.button[0].click().run()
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


def test_batch_upload_and_lab(tmp_path):
    path = tmp_path / "batch.sqlite"
    repo = Repository(path)
    exam = repo.exam(repo.save_exam(DEMO))
    data, _ = sample(exam, "aligned")
    script = (
        "import streamlit as st\n"
        "from src.review_ui import upload, lab\n"
        "from src.storage import Repository\n"
        "st.session_state['routes'] = {'results': 'https://example.invalid'}\n"
        f"repo = Repository({str(path)!r})\n"
    )
    app = AppTest.from_string(script + "upload(repo)").run()
    app.radio[0].set_value("Batch").run()
    app.file_uploader[0].set_value([
        ("demo.png", data, "image/png"),
        ("corrupt.png", b"broken", "image/png"),
    ]).run()
    app.button[0].click().run()
    assert not app.exception
    assert len(app.session_state["drafts"]) == 1
    assert app.session_state["scan_errors"][0][0] == "corrupt.png"

    app = AppTest.from_string(script + "lab(repo)").run()
    app.file_uploader[0].upload("demo.png", data, "image/png").run()
    app.selectbox[1].set_value("Normalized threshold").run()
    assert not app.exception
    assert "Fill ratio" in app.markdown[0].value or "fill ratio" in app.markdown[0].value

