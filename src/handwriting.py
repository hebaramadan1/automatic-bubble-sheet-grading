"""Read the two handwriting fields on the registered blank template."""

from functools import lru_cache
from difflib import SequenceMatcher
import logging
import os
from pathlib import Path
import re
from threading import Lock
import unicodedata

import cv2
import numpy as np
from PIL import Image

from .sheet import ARABIC_NAME_MARK, HANDWRITING_FIELDS, HANDWRITING_MARKS

lock = Lock()
logger = logging.getLogger(__name__)
DIGIT_MAP = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


@lru_cache(maxsize=2)
def recognizer(folder):
    import torch
    from transformers import TrOCRProcessor, VisionEncoderDecoderModel

    processor = TrOCRProcessor.from_pretrained(folder, local_files_only=True)
    model = VisionEncoderDecoderModel.from_pretrained(folder, local_files_only=True)
    return torch, processor, model.eval()


def is_marked(gray, point):
    x, y = point
    return np.mean(gray[y - 2:y + 3, x - 2:x + 3]) < 110


def handwriting_fields(corrected):
    gray = cv2.cvtColor(corrected, cv2.COLOR_BGR2GRAY)
    if not all(is_marked(gray, point) for point in HANDWRITING_MARKS):
        return None
    fields = [gray[top:bottom, left:right] for left, top, right, bottom in HANDWRITING_FIELDS]
    return fields, is_marked(gray, ARABIC_NAME_MARK)


def line_image(field):
    # Registration can pull the printed frame into the outer pixels of the box.
    field = field[2:-2, 2:-2]
    _, ink = cv2.threshold(field, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    ink[field > 190] = 0
    points = cv2.findNonZero(ink)
    if points is None or cv2.countNonZero(ink) < 30:
        return None
    x, y, width, height = cv2.boundingRect(points)
    if width < 6 or height < 8:
        return None
    line = cv2.copyMakeBorder(field[y:y + height, x:x + width], 5, 5, 8, 8,
                              cv2.BORDER_CONSTANT, value=255)
    return Image.fromarray(line).convert("RGB")


def recognize_lines(images, folder):
    with lock:
        torch, processor, model = recognizer(folder)
        if torch.get_num_threads() > 4:
            torch.set_num_threads(4)
        with torch.inference_mode():
            pixels = processor(images=images, return_tensors="pt").pixel_values
            generated = model.generate(pixels, max_new_tokens=36)
        return processor.batch_decode(generated, skip_special_tokens=True)


def suggest(lines, config, *, arabic=False):
    path = os.environ.get(config, "")
    if not path or not Path(path).exists() or not any(line is not None for line in lines):
        return [""] * len(lines)
    try:
        images = [line for line in lines if line is not None]
        if arabic:
            from .arabic_handwriting import read_arabic_line

            with lock:
                return [read_arabic_line(images[0], path).strip()]
        decoded = iter(recognize_lines(images, path))
        return [next(decoded).strip() if line is not None else "" for line in lines]
    except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError) as error:
        logger.warning("Handwriting recognizer unavailable (%s)", type(error).__name__)
        return [""] * len(lines)


def normalize_digits(text):
    return text.translate(DIGIT_MAP)


def matching_saved_name(suggestion, candidates):
    def letters(text):
        return "".join(char.casefold() for char in unicodedata.normalize("NFKC", text)
                       if char.isalpha() and char != "ـ")

    names = {}
    for name in candidates:
        if key := letters(name):
            names.setdefault(key, name)
    recognized = letters(suggestion)
    if len(recognized) < 4:
        return None
    arabic = bool(re.search(r"[\u0600-\u06ff]", recognized))
    names = {key: name for key, name in names.items()
             if bool(re.search(r"[\u0600-\u06ff]", key)) == arabic}
    if len(names) != 1:
        return None
    key, name = next(iter(names.items()))
    if SequenceMatcher(None, recognized, key, autojunk=False).ratio() >= 0.75:
        return name
    return None


def read_handwriting(corrected, *, arabic_model_path=None, printed_student_id=""):
    layout = handwriting_fields(corrected)
    if layout is None:
        return None
    fields, arabic = layout
    lines = [line_image(field) for field in fields]
    if not any(line is not None for line in lines):
        return "", printed_student_id, "The handwriting boxes are blank or too faint. Check the original paper."
    if arabic:
        if arabic_model_path is not None and lines[0] is not None:
            from .arabic_handwriting import read_arabic_line

            with lock:
                name = read_arabic_line(lines[0], arabic_model_path)
        else:
            name, = suggest(lines[:1], "GRADEFLOW_ARABIC_HANDWRITING_MODEL", arabic=True)
        student_id, = (printed_student_id,) if printed_student_id else suggest(
            lines[1:], "GRADEFLOW_HANDWRITING_MODEL"
        )
        if not any("\u0600" <= letter <= "\u06ff" and letter.isalpha() for letter in name):
            name = ""
    elif printed_student_id:
        name, = suggest(lines[:1], "GRADEFLOW_HANDWRITING_MODEL")
        student_id = printed_student_id
    else:
        name, student_id = suggest(lines, "GRADEFLOW_HANDWRITING_MODEL")
    name = " ".join(name.split()).strip(" .,:;")
    student_id = re.sub(r"\s+", "", normalize_digits(student_id))
    if len(name) > 100 or not any(letter.isalpha() for letter in name):
        name = ""
    if not re.fullmatch(r"[0-9]{1,16}", student_id):
        student_id = ""
    if not name or not student_id:
        return name, student_id, "Check the paper and fill in any name or ID the app could not read."
    return name, student_id, "Check the name and ID against the original paper before saving."
