from dataclasses import dataclass
from decimal import Decimal
import math

CHOICES = "ABCDEF"
STATES = ("Correct", "Incorrect", "Unanswered", "Multiple", "Ambiguous")


@dataclass(frozen=True)
class Exam:
    title: str
    subject: str
    choices: int
    marks: float
    key: tuple[str, ...]
    exam_id: int = 0
    version_id: int = 0

    def __post_init__(self):
        if not (1 <= len(self.title.strip()) <= 70 and 1 <= len(self.subject.strip()) <= 70):
            raise ValueError("Enter a title and subject of 1–70 characters each.")
        if not (2 <= self.choices <= 6 and 1 <= len(self.key) <= 80):
            raise ValueError("Use 1–80 questions and 2–6 choices.")
        if not math.isfinite(self.marks) or not 0.01 <= self.marks <= 100:
            raise ValueError("Marks per question must be between 0.01 and 100.")
        if any(choice not in tuple(CHOICES[:self.choices]) for choice in self.key):
            raise ValueError("Every question needs one valid correct answer.")

    @property
    def maximum(self):
        return float(Decimal(str(self.marks)) * len(self.key))


@dataclass(frozen=True)
class Mark:
    selected: tuple[str, ...]
    status: str
    margin: float
    ratios: tuple[float, ...] = ()
    reviewed: bool = False


def classify(ratios, threshold=0.55, margin=0.15):
    ranked = sorted(ratios, reverse=True)
    gap = ranked[0] - ranked[1]
    selected = tuple(CHOICES[i] for i, ratio in enumerate(ratios) if ratio >= threshold)
    if len(selected) > 1:
        status = "Multiple"
    elif len(selected) == 1 and gap >= margin:
        status = "Selected"
    elif ranked[0] < threshold - margin:
        status = "Unanswered"
    else:
        status = "Ambiguous"
        selected = tuple(CHOICES[i] for i, ratio in enumerate(ratios)
                         if ratio >= threshold - margin)
    return Mark(selected, status, gap, tuple(ratios))


def review(mark, choice):
    return Mark((choice,) if choice else (), "Selected" if choice else "Unanswered",
                mark.margin, mark.ratios, True)


def grade(exam, marks):
    if len(marks) != len(exam.key):
        raise ValueError("Question count does not match the examination.")
    rows = []
    for index, (key, mark) in enumerate(zip(exam.key, marks), 1):
        status = mark.status
        if status == "Selected":
            status = "Correct" if mark.selected == (key,) else "Incorrect"
        rows.append({"Question": index, "Detected": ", ".join(mark.selected), "Key": key,
                     "Classification": status, "Marks": exam.marks if status == "Correct" else 0,
                     "Fill margin": round(mark.margin, 3), "Reviewed": mark.reviewed,
                     "Fill ratios": [round(ratio, 3) for ratio in mark.ratios]})
    totals = {state: sum(row["Classification"] == state for row in rows) for state in STATES}
    score = float(Decimal(str(exam.marks)) * totals["Correct"])
    return {"Questions": len(rows), **totals, "Score": score, "Maximum": exam.maximum,
            "Percentage": round(100 * score / exam.maximum, 4)}, rows
