"""Read model answers with explicitly selected choices."""
import csv
from io import BytesIO, StringIO
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

import cv2
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
import pymupdf

from .model import CHOICES
from .vision import ScanError, process


NUMBERED = re.compile(r"^\s*(?:question\s+|q\s*)?(\d{1,3})\s*[.):\-]\s*(.*)$", re.IGNORECASE)
ANSWER = re.compile(r"\b(?:correct\s+answer|answer)\s*[:=]\s*([A-Z])(?=\s*(?:$|[.):–—-]))", re.IGNORECASE)
SHORT_CHOICE = re.compile(r"^\s*([A-Z])\s*[.)]?\s*$", re.IGNORECASE)
MAX_FILE = 20 * 1024 * 1024


def validate_entries(exam, entries):
    key = {}
    for index, choice in entries:
        if index in key:
            raise ValueError(f"Question {index} appears more than once in the model answer.")
        if not 1 <= index <= len(exam.key):
            raise ValueError(f"Question {index} is outside the range of this exam.")
        if len(choice) != 1 or choice not in CHOICES[:exam.choices]:
            raise ValueError(f"Question {index} needs a choice from {CHOICES[:exam.choices]}.")
        key[index] = choice
    missing = sorted(set(range(1, len(exam.key) + 1)) - key.keys())
    if missing:
        raise ValueError("The model answer is missing questions: " + ", ".join(map(str, missing)) + ".")
    return tuple(key[index] for index in range(1, len(exam.key) + 1))


def text_entries(text):
    question = None
    entries = []
    for line in text.splitlines():
        numbered = NUMBERED.match(line)
        if numbered:
            question = int(numbered.group(1))
            content = numbered.group(2)
            answer = ANSWER.search(content) or SHORT_CHOICE.fullmatch(content)
        else:
            answer = ANSWER.search(line)
        if answer and question is not None:
            entries.append((question, answer.group(1).upper()))
    return entries


def table_entries(rows):
    for row in rows:
        if not row or not any(value is not None and str(value).strip() for value in row):
            continue
        if len(row) != 2:
            raise ValueError("Use two columns: question and answer.")
        number, letter = (str(value).strip() for value in row)
        if number.casefold() in {"question", "question number"} and letter.casefold() in {"answer", "correct answer"}:
            continue
        if not number.isascii() or not number.isdecimal() or len(number) > 3:
            raise ValueError("The first column must contain question numbers.")
        yield int(number), letter.upper()


def marked_key(exam, data):
    scan = process(data, exam)
    uncertain = [index for index, mark in enumerate(scan.marks, 1) if mark.status != "Selected"]
    if uncertain:
        numbers = ", ".join(map(str, uncertain))
        raise ScanError(f"Fill one answer clearly for each question. Check questions {numbers}.")
    return tuple(mark.selected[0] for mark in scan.marks)


def pdf_key(exam, data):
    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            if document.needs_pass or not 1 <= len(document) <= 20:
                raise ValueError("Use an unlocked PDF with 1 to 20 pages.")
            entries = text_entries("\n".join(page.get_text(sort=True) for page in document))
            if entries:
                return validate_entries(exam, entries)
            if len(document) == 1:
                page = document[0]
                if page.rect.is_empty:
                    raise ValueError("The PDF page has no printable area.")
                scale = 1600 / max(page.rect.width, page.rect.height)
                image = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("png")
                return marked_key(exam, image)
    except (RuntimeError, pymupdf.FileDataError) as error:
        raise ValueError("The PDF could not be read.") from error
    raise ValueError("Mark each answer explicitly in the PDF, for example: Answer: B.")


def read_answer_key(exam, data, filename):
    if not 0 < len(data) <= MAX_FILE:
        raise ValueError("Choose a nonempty file up to 20 MB.")
    suffix = Path(filename).suffix.lower()
    try:
        if suffix in {".png", ".jpg", ".jpeg"}:
            return marked_key(exam, data)
        if suffix == ".pdf":
            return pdf_key(exam, data)
        if suffix == ".txt":
            return validate_entries(exam, text_entries(data.decode("utf-8-sig")))
        if suffix == ".csv":
            return validate_entries(exam, table_entries(csv.reader(StringIO(data.decode("utf-8-sig")))))
        if suffix == ".xlsx":
            with ZipFile(BytesIO(data)) as archive:
                if sum(item.file_size for item in archive.infolist()) > MAX_FILE * 2:
                    raise ValueError("The Excel file is too large when opened.")
            with BytesIO(data) as stream:
                book = load_workbook(stream, read_only=True, data_only=True)
                try:
                    return validate_entries(exam, table_entries(book.active.values))
                finally:
                    book.close()
    except UnicodeError as error:
        raise ValueError("Save the text file as UTF-8 and try again.") from error
    except (BadZipFile, InvalidFileException, KeyError) as error:
        raise ValueError("The Excel file could not be read.") from error
    except cv2.error as error:
        raise ValueError("The answer sheet could not be scanned.") from error
    raise ValueError("Choose a PNG, JPG, PDF, Excel, CSV, or text file.")

