"""Local sample accounts. University users are routed by OIDC in access.py."""
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from .model import CHOICES, Exam, grade
from .sheet import HEIGHT, WIDTH, geometry, pdf_sheet
from .vision import annotate, png, process

DEMO_STUDENT_ID = "10001"
DEMO_CLASSMATE_ID = "10002"
ROLE_DEMO_DB = Path(__file__).resolve().parents[1] / "data" / "role-demo.sqlite"


def sample_sheet(exam, name, student_id, wrong_answers, *, name_language="en"):
    with pymupdf.open(stream=pdf_sheet(exam, student_id, name, name_language=name_language),
                      filetype="pdf") as doc:
        raster = doc[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
        image = np.frombuffer(raster.samples, np.uint8).reshape(raster.height, raster.width)
        image = cv2.resize(image, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)
    for index, centers in enumerate(geometry(len(exam.key), exam.choices)):
        correct = CHOICES.index(exam.key[index])
        answer = (correct + 1) % exam.choices if index < wrong_answers else correct
        x, y = centers[answer]
        cv2.circle(image, (round(x), round(y)), 10, 25, -1)
    return png(image)


def seed_sample_class(repository):
    if repository.exams():
        return
    exam = repository.exam(repository.save_exam(
        Exam("Sample Midterm", "Mathematics", 4, 1, tuple("ABCD" * 5))))
    roster = [("Demo Student", DEMO_STUDENT_ID), ("Sample Classmate", DEMO_CLASSMATE_ID)]
    repository.import_roster(exam.exam_id, roster)
    for (name, student_id), errors in zip(roster, (2, 5)):
        data = sample_sheet(exam, name, student_id, errors)
        scan = process(data, exam)
        summary, questions = grade(exam, scan.marks)
        repository.finalize(exam, name, student_id, "sample-sheet.png", data, summary,
                            questions, png(annotate(scan, exam, questions)))
    repository.publish_scores(exam.exam_id)


def change_demo_account(role=None):
    import streamlit as st

    st.session_state.clear()
    st.query_params.clear()
    if role is not None:
        st.session_state["sample_account_role"] = role


def demo_role(repository):
    import streamlit as st

    from .access import StaffRepository, StudentRepository

    role = st.session_state.get("sample_account_role")
    if role in {"student", "staff"}:
        st.sidebar.button("Change demo account", on_click=change_demo_account)
        if role == "student":
            return StudentRepository(repository, DEMO_STUDENT_ID)
        return StaffRepository(repository, "professor", [exam.exam_id for exam in repository.exams()])

    def account_picker():
        st.title("Choose a demo account")
        st.caption("Explore either view with sample data.")
        student, staff = st.columns(2, border=True)
        with student:
            st.subheader("Student")
            st.write("View your published exam scores.")
            st.button("Open student demo", icon=":material/school:", type="primary",
                      width="stretch", on_click=change_demo_account, args=("student",))
        with staff:
            st.subheader("Staff")
            st.write("Set model answers, grade papers, and publish scores.")
            st.button("Open staff demo", icon=":material/grading:", type="primary",
                      width="stretch", on_click=change_demo_account, args=("staff",))

    st.navigation([st.Page(account_picker, title="Demo accounts", default=True)], position="hidden").run()
    st.stop()

