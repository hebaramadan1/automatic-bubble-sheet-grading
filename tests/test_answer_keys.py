from io import BytesIO

import pytest
from openpyxl import Workbook
from reportlab.pdfgen.canvas import Canvas
from streamlit.testing.v1 import AppTest

from src.answer_keys import read_answer_key
from src.model import Exam, grade
from src.storage import Repository

EXAM = Exam("Test exam", "Math", 4, 1, ("A", "A", "A"))
KEY = ("B", "C", "D")


def solved_pdf():
    stream = BytesIO()
    pdf = Canvas(stream)
    for index, choice in enumerate(KEY, 1):
        pdf.drawString(50, 790 - index * 55, f"Question {index}: sample question")
        pdf.drawString(50, 770 - index * 55, f"Answer: {choice}")
    pdf.save()
    return stream.getvalue()


def excel_key():
    stream = BytesIO()
    workbook = Workbook()
    workbook.active.append(["question", "answer"])
    for index, choice in enumerate(KEY, 1):
        workbook.active.append([index, choice])
    workbook.save(stream)
    workbook.close()
    return stream.getvalue()


@pytest.mark.parametrize(("filename", "data"), [
    ("answer.txt", b"1. Sample question\nAnswer: B\n2: C\n3) D"),
    ("answer.csv", b"question,answer\n3,d\n1,b\n2,c\n"),
    ("answer.xlsx", excel_key()),
    ("solved.pdf", solved_pdf()),
])
def test_file_formats(filename, data):
    assert read_answer_key(EXAM, data, filename) == KEY


@pytest.mark.parametrize(("data", "message"), [
    (b"1: B\n1: C\n2: C\n3: D", "appears more than once"),
    (b"1: B\n2: C", "missing questions: 3"),
    (b"1: B\n2: C\n3: E", "needs a choice"),
    (b"1: B\n2: C\n3. Sample question\nAnswer: A and B", "missing questions: 3"),
])
def test_rejects_incomplete_or_unclear_keys(data, message):
    with pytest.raises(ValueError, match=message):
        read_answer_key(EXAM, data, "answer.txt")


def test_professor_can_preview_and_save_uploaded_key(tmp_path):
    path = tmp_path / "keys.sqlite"
    repo = Repository(path)
    original_version = repo.save_exam(EXAM)
    exam = repo.exam(original_version)
    app = AppTest.from_string(
        f"from src.screens import answer_key_upload\nfrom src.storage import Repository\n"
        f"from src.access import StaffRepository\n"
        f"answer_key_upload(StaffRepository(Repository({str(path)!r}), 'professor', [{exam.exam_id}]))",
        default_timeout=15,
    ).run()
    app.file_uploader[0].upload("solved.pdf", solved_pdf(), "application/pdf").run()
    app.button(key="read_key_file").click().run()
    assert not app.exception
    assert app.dataframe[0].value["Answer"].tolist() == list(KEY)
    assert repo.exams()[0].key == EXAM.key
    app.button(key="save_key_file").click().run()
    assert not app.exception
    assert repo.exams()[0].key == KEY
    assert repo.exam(original_version).key == EXAM.key
    assert "Model answer saved." in app.success[0].value

