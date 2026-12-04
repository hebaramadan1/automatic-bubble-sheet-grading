from pathlib import Path

import cv2
import numpy as np
import pymupdf
import pytest
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

from scripts.generate_test_samples import DEMO
from src.access import StaffRepository
from src.answer_keys import read_answer_key
from src.intake import finalize_draft, read_identity, read_roster
from src.model import CHOICES, Mark, grade
from src.sheet import HEIGHT, WIDTH, geometry, pdf_sheet
from src.storage import Repository
from src.vision import png, process


def marked_sheet(exam, answers, student_id="", student_name=""):
    with pymupdf.open(stream=pdf_sheet(exam, student_id, student_name), filetype="pdf") as document:
        pixels = document[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
        image = cv2.resize(np.frombuffer(pixels.samples, np.uint8).reshape(pixels.height, pixels.width),
                           (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)
    for centers, option in zip(geometry(len(exam.key), exam.choices), answers):
        x, y = centers[CHOICES.index(option)]
        cv2.circle(image, (round(x), round(y)), 10, 25, -1)
    return png(image)


def test_personalized_scan_to_database_and_excel(tmp_path):
    repo = Repository(tmp_path / "demo.sqlite")
    exam = repo.exam(repo.save_exam(DEMO))
    name = "مهند"
    roster = read_roster(f"name,id\n{name},00217\n".encode(), "class.csv")
    repo.import_roster(exam.exam_id, roster)
    assert repo.identity(exam.exam_id + 1, "00217") is None
    data = marked_sheet(exam, exam.key, "00217")
    scan = process(data, exam)
    identity = read_identity(repo, exam, scan.stages["Perspective correction"])
    assert identity == (name, "00217")
    draft = {"exam": exam, "name": "student.png", "data": data, "scan": scan,
             "marks": scan.marks, "metadata": identity}
    assert finalize_draft(repo, draft)
    assert not draft.get("export_pending")
    assert repo.records(search=name)[0]["Score"] == 20
    assert repo.records(search="00217")[0]["Student ID"] == "00217"
    path = tmp_path / "demo-exports" / f"exam-{exam.exam_id:06d}.xlsx"
    workbook = load_workbook(path)
    try:
        assert "00217" in [cell.value for cell in workbook.active[2]]
    finally:
        workbook.close()
    copy = {**draft, "data": data + b"changed"}
    with pytest.raises(ValueError, match="student already"):
        finalize_draft(repo, copy)
    next_id = "241050162"
    repo.import_roster(exam.exam_id, [("Heba", next_id)])
    next_data = marked_sheet(exam, exam.key, next_id)
    turn = cv2.rotate(process(next_data, exam).stages["Original"], cv2.ROTATE_90_CLOCKWISE)
    next_data = png(turn)
    next_scan = process(next_data, exam)
    next_identity = read_identity(repo, exam, next_scan.stages["Perspective correction"])
    assert next_identity == ("Heba", next_id)
    finalize_draft(repo, {"exam": exam, "name": "next.png", "data": next_data,
                          "scan": next_scan, "marks": next_scan.marks, "metadata": next_identity})
    workbook = load_workbook(path)
    try:
        values = list(workbook.active.values)
        assert values[0] == ("name", "id", "grade")
        assert {row[1] for row in values[1:]} == {"00217", next_id}
    finally:
        workbook.close()


def test_answer_key_upload_and_access(tmp_path):
    repo = Repository(tmp_path / "staff.sqlite")
    exam = repo.exam(repo.save_exam(DEMO))
    assistant = StaffRepository(repo, "assistant", [exam.exam_id])
    stranger = StaffRepository(repo, "assistant", [])
    assert assistant.exams() == [exam]
    assert stranger.exams() == []
    with pytest.raises(PermissionError):
        stranger.records(exam.exam_id)
    with pytest.raises(PermissionError):
        stranger.identity(exam.exam_id, "unknown")
    with pytest.raises(PermissionError):
        assistant.import_roster(exam.exam_id, [("Test", "1")])
    with pytest.raises(PermissionError):
        assistant.save_exam(exam)
    with pytest.raises(PermissionError):
        assistant.save_answer_key(exam, exam.key)
    master = marked_sheet(exam, "C" * len(exam.key))
    answers = read_answer_key(exam, master, "key.png")
    current = repo.exam(repo.save_answer_key(exam, answers))
    assert current.key == ("C",) * len(exam.key)
    assert repo.exam(exam.version_id).key == exam.key
    assert repo.save_answer_key(current, answers) == current.version_id
    with pytest.raises(ValueError, match="changed"):
        repo.save_answer_key(exam, answers)


@pytest.mark.parametrize("several", [False, True], ids=["one-paper", "several-papers"])
def test_upload_saves_automatically_in_staff_mode(tmp_path, several):
    path = tmp_path / "ui.sqlite"
    repo = Repository(path)
    exam = repo.exam(repo.save_exam(DEMO))
    repo.import_roster(exam.exam_id, [("Mohannad", "0242"), ("Demo Student", "0243")])
    data = marked_sheet(exam, exam.key, "0242")
    script = (
        "import streamlit as st\n"
        "from src.review_ui import upload\n"
        "from src.storage import Repository\n"
        "from src.access import StaffRepository\n"
        "st.session_state['routes'] = {'results': 'https://example.invalid'}\n"
        f"upload(StaffRepository(Repository({str(path)!r}), 'assistant', [{exam.exam_id}]))\n"
    )
    app = AppTest.from_string(script, default_timeout=15).run()
    if several:
        alternate = "B" if exam.key[-1] == "A" else "A"
        second = marked_sheet(exam, (*exam.key[:-1], alternate), "0243")
        app.radio[0].set_value("Several papers").run()
        app.file_uploader[0].set_value([
            ("first.png", data, "image/png"),
            ("damaged.png", b"not an image", "image/png"),
            ("second.png", second, "image/png"),
        ]).run()
        assert len(app.session_state["scan_errors"]) == 1
        assert repo.records(search="0243")[0]["Score"] == 19
    else:
        app.file_uploader[0].upload("scan.png", data, "image/png").run()
    assert not app.exception
    assert repo.records(search="0242")[0]["Student"] == "Mohannad"
    assert repo.records(search="0242")[0]["Score"] == 20
    assert not app.text_input
    assert len(repo.records(exam.exam_id)) == (2 if several else 1)
    export = tmp_path / "ui-exports" / f"exam-{exam.exam_id:06d}.xlsx"
    with export.open("rb") as stream:
        workbook = load_workbook(stream, read_only=True)
        try:
            header, *rows = workbook.active.values
        finally:
            workbook.close()
    assert header == ("name", "id", "grade")
    scores = {row[1]: row[2] for row in rows}
    assert scores == ({"0242": 20, "0243": 19} if several else {"0242": 20})
    if several:
        results_app = AppTest.from_string(
            f"from src.review_ui import results\nfrom src.storage import Repository\n"
            f"results(Repository({str(path)!r}))",
            default_timeout=15,
        ).run()
        assert not results_app.exception
        assert not results_app.metric and not results_app.dataframe
        assert len(results_app.selectbox) == 1
        results_app.text_input[0].set_value("demo student")
        results_app.button[0].click().run()
        assert results_app.selectbox[1].options == ["Demo Student · 0243 · Image Processing Quiz"]
        assert not results_app.metric and not results_app.dataframe
        results_app.selectbox[1].select_index(0).run()
        assert results_app.metric[0].value == "19 / 20"
        results_app.text_input[0].set_value("0242")
        results_app.button[0].click().run()
        assert results_app.selectbox[1].options == ["Mohannad · 0242 · Image Processing Quiz"]
        assert not results_app.metric and not results_app.dataframe
        assert not results_app.exception


def test_search_pages_large_match_list(tmp_path):
    path = tmp_path / "many-results.sqlite"
    repo = Repository(path)
    exam = repo.exam(repo.save_exam(DEMO))
    summary, rows = grade(exam, [Mark((answer,), "Selected", 1.0) for answer in exam.key])
    for index in range(21):
        student_id = f"{index:03d}"
        repo.finalize(exam, "Test Student", student_id, f"{index}.png", student_id.encode(),
                      summary, rows, b"fixture")
    app = AppTest.from_string(
        f"from src.review_ui import saved_results\nfrom src.storage import Repository\n"
        f"saved_results(Repository({str(path)!r}))",
        default_timeout=15,
    ).run()
    app.text_input[0].set_value("Test Student")
    app.button[0].click().run()
    assert len(app.selectbox[1].options) == 20
    assert not app.metric and not app.dataframe
    next_page = next(button for button in app.button if button.label == "Next")
    next_page.click().run()
    assert app.selectbox[1].options == ["Test Student · 000 · Image Processing Quiz"]
    assert not app.exception

