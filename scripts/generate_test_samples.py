import argparse
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
import pymupdf

from src.model import CHOICES, Exam, grade
from src.sheet import HEIGHT, WIDTH, geometry, pdf_sheet
from src.vision import ScanError, png, process

CASE_NAMES = ("aligned", "quarter_turn", "tilt", "perspective", "reduced", "brightness",
              "shadow", "noise", "missing_marker", "corrupt")
DEMO = Exam("Image Processing Quiz", "Digital Image Processing", 4, 1.0, tuple("ABCD" * 5))


def blank(exam):
    with pymupdf.open(stream=pdf_sheet(exam), filetype="pdf") as document:
        pixmap = document[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
        return cv2.resize(np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.width),
                          (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)


def sample(exam, case):
    if case == "corrupt":
        return b"broken image", None
    image = blank(exam)
    expected = []
    for index, centers in enumerate(geometry(len(exam.key), exam.choices)):
        selection = (CHOICES.index(exam.key[index]),)
        status = "Correct"
        if index == 1:
            selection, status = ((selection[0] + 1) % exam.choices,), "Incorrect"
        elif index == 2:
            selection, status = (), "Unanswered"
        elif index == 3:
            selection, status = (0, 1), "Multiple"
        elif index == 4:
            selection, status = (0,), "Ambiguous"
        for option in selection:
            x, y = centers[option]
            if status == "Ambiguous":
                cv2.circle(image, (round(x), round(y)), 5, 35, -1)
            else:
                cv2.circle(image, (round(x), round(y)), 10, 35, -1)
        expected.append({"classification": status,
                         "answer": ", ".join(CHOICES[option] for option in selection)})
    if case == "quarter_turn":
        image = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
    elif case == "tilt":
        matrix = cv2.getRotationMatrix2D((WIDTH/2, HEIGHT/2), 11, 0.83)
        image = cv2.warpAffine(image, matrix, (WIDTH, HEIGHT), borderValue=210)
    elif case == "perspective":
        source = np.float32([[0, 0], [WIDTH, 0], [WIDTH, HEIGHT], [0, HEIGHT]])
        target = np.float32([[152, 61], [928, 168], [986, 1321], [48, 1362]])
        image = cv2.warpPerspective(image, cv2.getPerspectiveTransform(source, target),
                                    (WIDTH, HEIGHT), borderValue=179)
    elif case == "reduced":
        image = cv2.resize(image, (560, 792), interpolation=cv2.INTER_AREA)
    elif case == "brightness":
        image = (image * np.linspace(0.59, 1.0, WIDTH)).astype(np.uint8)
    elif case == "shadow":
        darkening = np.where(np.arange(WIDTH) < 490, 0.64, 1.0)
        image = (image * darkening).astype(np.uint8)
    elif case == "noise":
        noise = np.random.default_rng(3821).normal(0, 8, image.shape)
        image = np.clip(image + noise, 0, 255).astype(np.uint8)
    elif case == "missing_marker":
        image[:75, :75] = 255
        expected = None
    return png(image), expected


def evaluate(exam, samples):
    results = []
    for name, (data, expected) in samples.items():
        start = perf_counter()
        try:
            scan = process(data, exam)
            summary, rows = grade(exam, scan.marks)
        except ScanError as error:
            results.append({"case": name, "expected_rejection": expected is None, "rejected": True,
                            "seconds": round(perf_counter() - start, 4), "message": str(error)})
            continue
        actual = [{"classification": row["Classification"], "answer": row["Detected"]} for row in rows]
        correct = sum(a == b for a, b in zip(actual, expected or ()))
        expected_score = sum(mark["classification"] == "Correct" for mark in expected or ()) * exam.marks
        results.append({"case": name, "expected_rejection": expected is None, "rejected": False,
                        "seconds": round(perf_counter() - start, 4), "matched": correct,
                        "questions": len(rows), "exact_score": summary["Score"] == expected_score,
                        "review_count": summary["Ambiguous"], "actual": actual})
    return results


def main():
    parser = argparse.ArgumentParser(description="Generate deterministic PDF-backed OMR samples.")
    parser.add_argument("--output", type=Path, default=Path("data/samples"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    samples = {case: sample(DEMO, case) for case in CASE_NAMES}
    (args.output / "blank.pdf").write_bytes(pdf_sheet(DEMO))
    for name, (data, _) in samples.items():
        (args.output / f"{name}.png").write_bytes(data)
    truth = {name: expected for name, (_, expected) in samples.items()}
    (args.output / "ground_truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")
    results = evaluate(DEMO, samples)
    (args.output / "evaluation.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    for row in results:
        print({key: value for key, value in row.items() if key != "actual"})


if __name__ == "__main__":
    main()
