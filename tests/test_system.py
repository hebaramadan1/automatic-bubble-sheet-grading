from io import BytesIO

import numpy as np
from openpyxl import load_workbook
from PIL import Image
import pytest

from scripts.generate_test_samples import CASE_NAMES, DEMO, evaluate, sample
from src.model import Exam, classify, grade, review
from src.reports import csv_report, excel_report, student_report
from src.sheet import HEIGHT, RADIUS, WIDTH, geometry, pdf_sheet
from src.storage import Repository
from src.vision import ScanError, annotate, fill_ratio, png, preprocess, process


@pytest.mark.parametrize(("ratios", "status"), [
    ([0.0, 0.0], "Unanswered"), ([0.8, 0.02], "Selected"),
    ([0.9, 0.62], "Multiple"), ([0.49, 0.03], "Ambiguous"),
    ([0.58, 0.52], "Ambiguous"),
])
def test_classification(ratios, status):
    assert classify(ratios).status == status


def test_fill_ratio():
    assert fill_ratio(np.array([[0, 255], [255, 255]]),
                      np.array([[True, True], [False, False]])) == 0.5


def test_score_and_validation():
    exam = Exam("Quiz", "DIP", 2, 0.3, ("B", "A", "B"))
    marks = [classify([0.05, 0.9]), classify([0.05, 0.9]), classify([0.48, 0.0])]
    summary, _ = grade(exam, marks)
    assert summary["Score"] == 0.3 and summary["Maximum"] == 0.9
    assert summary["Percentage"] == pytest.approx(100 / 3, abs=0.0001)
    assert summary["Ambiguous"] == 1
    marks[2] = review(marks[2], "B")
    assert grade(exam, marks)[0]["Score"] == 0.6
    with pytest.raises(ValueError):
        Exam("Quiz", "DIP", 2, 1, ("C",))


@pytest.mark.parametrize("questions", [1, 20, 39, 40, 41, 79, 80])
def test_layout(questions):
    rows = geometry(questions, 6)
    centers = [point for row in rows for point in row]
    assert len(centers) == questions * 6
    assert min(x for x, _ in centers) > RADIUS
    assert max(x for x, _ in centers) + RADIUS < WIDTH
    assert max(y for _, y in centers) + RADIUS < HEIGHT
    # At maximum density the printed circles have a 24-pixel diameter.
    assert min(np.linalg.norm(np.subtract(a, b)) for i, a in enumerate(centers)
               for b in centers[i+1:]) >= 2 * RADIUS


def test_complete_workflow(tmp_path):
    repo = Repository(tmp_path / "grades.sqlite")
    version = repo.save_exam(DEMO)
    exam = repo.exam(version)
    assert pdf_sheet(exam).startswith(b"%PDF")
    data, _ = sample(exam, "aligned")
    scan = process(data, exam)
    marks = list(scan.marks)
    marks[4] = review(marks[4], exam.key[4])
    summary, rows = grade(exam, marks)
    assert summary["Score"] == 17
    image = png(annotate(scan, exam, rows))
    record = repo.finalize(exam, "Demo student", "001", "aligned.png", data, summary, rows, image)
    with pytest.raises(ValueError, match="already"):
        repo.finalize(exam, "Demo student", "001", "duplicate.png", data, summary, rows, image)
    another_scan = data + b"new scan"
    with pytest.raises(ValueError, match="student ID already"):
        repo.finalize(exam, "Demo student", "001", "new-scan.png", another_scan, summary, rows, image)
    other = repo.finalize(exam, "Other student", "002", "other.png", another_scan, summary, rows, image)
    with pytest.raises(ValueError, match="student ID already"):
        repo.update_student(other, "Other student", "001")
    assert repo.records(search="002")[0]["Student"] == "Other student"
    repo.delete(other)
    with pytest.raises(ValueError, match="no longer available"):
        repo.detail(other)
    assert repo.detail(record) == (image, rows)
    newer = repo.save_exam(Exam("Edited", exam.subject, exam.choices, 2, tuple("D" * 20),
                                exam.exam_id))
    assert repo.exams()[0].version_id == newer
    assert repo.records()[0]["Revision"] == version
    assert repo.records()[0]["Score"] == 17
    assert repo.exam(version).key == exam.key
    assert student_report(exam, "Demo", "001", summary, rows).startswith(b"%PDF")
    repo.update_student(record, "=1+1", "001")
    records = repo.records(exam.exam_id, "001")
    assert b"'=1+1" in csv_report(records)
    with BytesIO(excel_report(records)) as stream:
        sheet = load_workbook(stream).active
        assert sheet["D2"].value == "=1+1" and sheet["D2"].data_type == "s"
    repo.delete(record)
    assert repo.records() == []


def test_synthetic_suite():
    results = evaluate(DEMO, {case: sample(DEMO, case) for case in CASE_NAMES})
    assert all(row["rejected"] == row["expected_rejection"] for row in results)
    accepted = [row for row in results if not row["rejected"]]
    assert sum(row["matched"] for row in accepted) / sum(row["questions"] for row in accepted) >= 0.95
    assert all(row["exact_score"] for row in accepted)


def test_wrong_layout():
    data, _ = sample(DEMO, "aligned")
    with pytest.raises(ScanError, match=r"sheet has 20 questions and 4 choices.*expects 19 questions"):
        process(data, Exam("Other", "DIP", 4, 1, ("A",) * 19))


def test_maximum_layout():
    exam = Exam("Large", "DIP", 6, 1, tuple("ABCDEF"[i % 6] for i in range(80)))
    data, _ = sample(exam, "aligned")
    assert grade(exam, process(data, exam).marks)[0]["Correct"] == 76


def test_jpeg_exif_orientation():
    data, _ = sample(DEMO, "aligned")
    with Image.open(BytesIO(data)) as source:
        jpeg = BytesIO()
        exif = source.getexif()
        exif[274] = 6
        source.transpose(Image.Transpose.ROTATE_90).save(jpeg, format="JPEG", quality=88, exif=exif)
    assert grade(DEMO, process(jpeg.getvalue(), DEMO).marks)[0]["Correct"] == 16


def test_morphology_preserves_markers_and_removes_isolated_dark_pixels():
    image = np.full((220, 220, 3), 255, np.uint8)
    image[80:121, 80:121] = 0
    image[40, 40] = 0
    _, stages = preprocess(image, 101, 30)
    assert stages["Adaptive threshold"][40, 40] == 255
    assert stages["Morphology"][40, 40] == 0
    assert stages["Morphology"][100, 100] == 255

