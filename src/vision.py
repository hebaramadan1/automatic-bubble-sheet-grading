from dataclasses import dataclass
from io import BytesIO
from itertools import combinations

import cv2
import numpy as np
from PIL import Image, ImageOps

from .model import CHOICES, classify
from .sheet import CODE_CENTERS, HEIGHT, MARKERS, RADIUS, WIDTH, geometry, signature


class ScanError(ValueError):
    stages = None


@dataclass
class Scan:
    stages: dict
    marks: list


def load_image(data):
    if len(data) > 20 * 1024 * 1024:
        raise ScanError("The image exceeds 20 MB.")
    try:
        with Image.open(BytesIO(data)) as source:
            if source.format not in {"PNG", "JPEG"}:
                raise ScanError("Choose a JPEG or PNG image.")
            if min(source.size) < 450 or source.width * source.height > 28_000_000:
                raise ScanError("Use an image at least 450 pixels on each side and at most 28 megapixels.")
            rgb = np.asarray(ImageOps.exif_transpose(source).convert("RGB"))
    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ScanError("The image is damaged or unreadable.") from error
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def fill_ratio(region, mask):
    return float(np.count_nonzero(region[mask]) / np.count_nonzero(mask))


def patch(img, x, y, r):
    x, y = round(x), round(y)
    return img[y-r:y+r+1, x-r:x+r+1]


def segments(gray, block, bias):
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY_INV, block, bias)


def preprocess(image, block, bias):
    scale = min(1.0, 1800 / max(image.shape[:2]))
    working = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(working, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 45, 135)
    _, otsu = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    adaptive = segments(blur, block, bias)
    kernel = np.ones((3, 3), np.uint8)
    closed = cv2.morphologyEx(adaptive, cv2.MORPH_CLOSE, kernel)
    cleaned = cv2.morphologyEx(closed, cv2.MORPH_OPEN, kernel)
    stages = {"Original": image, "Grayscale": gray, "Gaussian blur": blur, "Canny edges": edges,
              "Otsu threshold": otsu, "Adaptive threshold": adaptive, "Morphology": cleaned}
    return working, stages


def marker_candidates(stages):
    points = []
    for name in ("Morphology", "Otsu threshold", "Canny edges"):
        binary = stages[name]
        contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        area_limit = binary.size
        for contour in sorted(contours, key=cv2.contourArea, reverse=True):
            area = cv2.contourArea(contour)
            if not 0.00011 * area_limit <= area <= 0.012 * area_limit:
                continue
            polygon = cv2.approxPolyDP(contour, 0.045 * cv2.arcLength(contour, True), True)
            if len(polygon) != 4 or not cv2.isContourConvex(polygon):
                continue
            (_, _), (width, height), _ = cv2.minAreaRect(contour)
            if min(width, height) < 8 or max(width, height) / min(width, height) > 1.8:
                continue
            if area / (width * height) < 0.67:
                continue
            moments = cv2.moments(contour)
            center = np.array([moments["m10"], moments["m01"]]) / moments["m00"]
            if all(np.linalg.norm(center - old) > 9 for old in points):
                points.append(center)
        if len(points) >= 12:
            break
    return points[:12]


def candidate_quads(points, image_area):
    quads = []
    for group in combinations(points, 4):
        corners = cv2.convexHull(np.float32(group)).reshape(-1, 2)
        area = cv2.contourArea(corners)
        if len(corners) != 4 or area < image_area * 0.17:
            continue
        edges = np.linalg.norm(corners - np.roll(corners, 1, axis=0), axis=1)
        if min(edges) / max(edges) >= 0.32:
            quads.append((area, corners))
    return sorted(quads, key=lambda item: item[0], reverse=True)


def register(working, stages, exam):
    gray = stages["Grayscale"]
    target = np.float32(MARKERS)
    quads = candidate_quads(marker_candidates(stages), gray.size)
    other_layouts = set()
    for _, corners in quads[:24]:
        for turn in range(4):
            ordered = np.roll(corners, turn, axis=0)
            transform = cv2.getPerspectiveTransform(ordered, target)
            inverse = np.linalg.inv(transform)
            # Test a small set of template points before warping the full image.
            samples = [*CODE_CENTERS, *MARKERS,
                       *((x + 21, y) for x, y in MARKERS)]
            mapped = cv2.perspectiveTransform(np.float32([samples]), inverse)[0]
            mapped = np.rint(mapped).astype(int)
            if (np.any(mapped < 0) or np.any(mapped[:, 0] >= gray.shape[1])
                    or np.any(mapped[:, 1] >= gray.shape[0])):
                continue
            levels = gray[mapped[:, 1], mapped[:, 0]].astype(float)
            black = np.median(levels[13:17])
            white = np.median(levels[:13][np.array(signature(exam)) == 0])
            if white - black < 48 or np.max(levels[13:17]) >= (white + black) / 2:
                continue
            if levels[17] >= (white + black) / 2 or sum(levels[18:] > (white + black) / 2) < 2:
                continue
            bits = tuple((levels[:13] < (white + black) / 2).astype(int))
            expected = signature(exam)
            if bits != expected:
                if bits[:3] == expected[:3]:
                    number = sum(bit << (9 - index) for index, bit in enumerate(bits[3:]))
                    questions, choices = number >> 3, number & 7
                    if 1 <= questions <= 80 and 2 <= choices <= 6:
                        other_layouts.add((questions, choices))
                continue
            corrected = cv2.warpPerspective(working, transform, (WIDTH, HEIGHT),
                                            borderValue=(255, 255, 255))
            found = working.copy()
            cv2.polylines(found, [np.int32(ordered)], True, (44, 145, 28), 3)
            for i, point in enumerate(ordered, 1):
                x, y = map(int, point)
                cv2.circle(found, (x, y), 12, (44, 145, 28), 3)
                cv2.putText(found, str(i), (x + 14, y + 5), cv2.FONT_HERSHEY_SIMPLEX,
                            0.7, (44, 145, 28), 2)
            return found, corrected
    if len(other_layouts) == 1:
        questions, choices = next(iter(other_layouts))
        raise ScanError(
            f"This sheet has {questions} questions and {choices} choices per question. "
            f"The selected exam expects {len(exam.key)} questions and {exam.choices} choices. "
            "Select the matching exam and version, then retry."
        )
    raise ScanError(
        "Could not read the sheet markers or template code. Use a GradeFlow answer sheet "
        "and retake the photo with all four corner squares and the bottom code visible."
    )


def process(data, exam, threshold=0.55, margin=0.15, block=61, bias=12):
    if not 0 < margin < threshold < 1 or block < 3 or block % 2 == 0 or bias < 1:
        raise ValueError("Use an odd threshold window and a margin smaller than the fill threshold.")
    working, stages = preprocess(load_image(data), block, bias)
    try:
        found, corrected = register(working, stages, exam)
    except ScanError as error:
        error.stages = stages
        raise
    normalized_gray = cv2.cvtColor(corrected, cv2.COLOR_BGR2GRAY)
    binary = segments(cv2.GaussianBlur(normalized_gray, (3, 3), 0), block, bias)
    regions = corrected.copy()
    yy, xx = np.ogrid[-14:15, -14:15]
    distance = xx**2 + yy**2
    interior = distance <= 8**2
    ring = (distance >= 10**2) & (distance <= 14**2)
    marks, rings = [], []
    for centers in geometry(len(exam.key), exam.choices):
        ratios = []
        for x, y in centers:
            region = patch(binary, x, y, 14)
            if region.shape != interior.shape:
                raise ScanError("An answer region falls outside the registered sheet.")
            ratios.append(fill_ratio(region, interior))
            rings.append(fill_ratio(region, ring))
            cv2.circle(regions, (round(x), round(y)), 8, (135, 114, 0), 1)
        marks.append(classify(ratios, threshold, margin))
    stages.update({"Registration": found, "Perspective correction": corrected,
                   "Answer regions": regions, "Normalized threshold": binary})
    if np.mean(np.array(rings) >= 0.11) < 0.85:
        error = ScanError("Too many printed bubble outlines are faint or misaligned. Rescan the sheet.")
        error.stages = stages
        raise error
    return Scan(stages, marks)


COLORS = {"Correct": (38, 136, 24), "Incorrect": (36, 38, 213),
          "Unanswered": (120, 120, 120), "Multiple": (0, 112, 234),
          "Ambiguous": (0, 112, 234)}


def annotate(scan, exam, rows):
    image = scan.stages["Perspective correction"].copy()
    for centers, row in zip(geometry(len(exam.key), exam.choices), rows):
        status = row["Classification"]
        selected = row["Detected"].split(", ")
        if status == "Incorrect":
            x, y = centers[CHOICES.index(row["Key"])]
            cv2.circle(image, (round(x), round(y)), RADIUS + 4, (225, 97, 25), 3)
        for letter, (x, y) in zip(CHOICES, centers):
            if letter in selected or status == "Unanswered":
                cv2.circle(image, (round(x), round(y)), RADIUS + 4, COLORS[status], 3)
    return image


def png(image):
    ok, buffer = cv2.imencode(".png", image)
    if not ok:
        raise ScanError("The result image could not be encoded.")
    return buffer.tobytes()

