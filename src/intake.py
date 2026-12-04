from io import BytesIO, StringIO
import csv
import sqlite3
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from .model import grade
from .printed_id import read_printed_id
from .vision import annotate, png


def read_roster(data, filename):
    if len(data) > 2_000_000:
        raise ValueError("Use a roster smaller than 2 MB.")
    try:
        if filename.lower().endswith(".xlsx"):
            with BytesIO(data) as stream:
                workbook = load_workbook(stream, read_only=True, data_only=True)
                try:
                    sheet = workbook.active
                    if sheet is None or (sheet.max_column and sheet.max_column > 2):
                        raise ValueError("The roster needs exactly two columns: name, id.")
                    if sheet.max_row and sheet.max_row > 1001:
                        raise ValueError("Use a roster with at most 1,000 students.")
                    rows = list(sheet.iter_rows(min_row=1, max_row=1002, max_col=2, values_only=True))
                finally:
                    workbook.close()
        elif filename.lower().endswith(".csv"):
            rows = list(csv.reader(StringIO(data.decode("utf-8-sig")), strict=True))
        else:
            raise ValueError("Choose a CSV or Excel (.xlsx) student list.")
    except (BadZipFile, InvalidFileException, KeyError) as error:
        raise ValueError("Could not read this Excel workbook. Save it as .xlsx and try again.") from error
    except (UnicodeError, csv.Error) as error:
        raise ValueError("Could not read this CSV. Save it as UTF-8 CSV and try again.") from error
    if not rows or tuple(str(value).strip().lower() for value in rows[0]) != ("name", "id"):
        raise ValueError("The roster needs two columns in this order: name, id.")
    entries = [(str(row[0] or "").strip(), str(row[1] or "").strip())
               for row in rows[1:] if len(row) == 2 and any(row)]
    malformed = any(len(row) != 2 and any(row) for row in rows[1:])
    if malformed or not 1 <= len(entries) <= 1000:
        raise ValueError("Use 1–1000 roster entries with exactly two columns.")
    return entries


def read_identity(repo, exam, corrected):
    student_id = read_printed_id(corrected)
    return repo.identity(exam.exam_id, student_id) if student_id else None


def finalize_draft(repo, draft):
    exam = draft["exam"]
    name, student_id = draft["metadata"]
    summary, rows = grade(exam, draft["marks"])
    annotation = png(annotate(draft["scan"], exam, rows))
    draft["saved"] = repo.finalize(exam, name, student_id, draft["name"], draft["data"],
                                  summary, rows, annotation)
    try:
        repo.sync_workbook(exam.exam_id)
    except (OSError, RuntimeError, sqlite3.Error):
        draft["export_pending"] = True
    return draft["saved"]

