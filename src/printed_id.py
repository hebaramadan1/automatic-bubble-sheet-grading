"""Read digits printed in fixed slots on a registered answer sheet."""
from functools import lru_cache
import re

import cv2
import numpy as np


ID_X, ID_Y = 619, 174
SLOT_WIDTH, SLOT_HEIGHT, MAX_DIGITS = 20, 32, 16
DIGITS = "0123456789"


def valid_id(value):
    return re.fullmatch(r"[0-9]{1,16}", value) is not None


@lru_cache(maxsize=10)
def glyph(digit):
    image = np.zeros((SLOT_HEIGHT, SLOT_WIDTH), dtype=np.uint8)
    cv2.putText(image, digit, (2, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.76, 255, 2, cv2.LINE_8)
    image.setflags(write=False)
    return image


def print_pixels(student_id):
    if not valid_id(student_id):
        raise ValueError(f"Use a student ID with 1–{MAX_DIGITS} digits.")
    return 255 - np.hstack([glyph(digit) for digit in student_id])


def read_printed_id(corrected):
    crop = corrected[ID_Y:ID_Y + SLOT_HEIGHT, ID_X:ID_X + MAX_DIGITS * SLOT_WIDTH]
    if crop.shape[:2] != (SLOT_HEIGHT, MAX_DIGITS * SLOT_WIDTH):
        return None
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    if np.percentile(gray, 95) - np.min(gray) < 45:
        return None
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    digits = []
    trailing_blank = False
    for offset in range(0, binary.shape[1], SLOT_WIDTH):
        slot = binary[:, offset:offset + SLOT_WIDTH]
        if np.count_nonzero(slot) < 13:
            trailing_blank = True
            continue
        if trailing_blank:
            return None
        padded = cv2.copyMakeBorder(slot, 2, 2, 2, 2, cv2.BORDER_CONSTANT)
        ranked = sorted(
            ((float(cv2.matchTemplate(padded, glyph(digit), cv2.TM_CCORR_NORMED).max()), digit)
             for digit in DIGITS),
            reverse=True,
        )
        (best, digit), (runner_up, _) = ranked[:2]
        if best < 0.76 or best - runner_up < 0.04:
            return None
        digits.append(digit)
    return "".join(digits) or None

