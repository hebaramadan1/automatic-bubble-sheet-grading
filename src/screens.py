from io import BytesIO
from hashlib import sha256
from zipfile import ZipFile

import pandas as pd
import pymupdf
import streamlit as st

from .model import CHOICES, Exam
from .answer_keys import read_answer_key
from .intake import read_roster
from .reports import excel_report, grade_rows, question_performance, score_distribution
from .sheet import pdf_sheet
from .ui_common import downloads, header, link, select_exam


def dashboard(repo):
    with st.container(key="dashboard_hero"):
        header("Dashboard", "Set up exams, grade answer sheets, and find saved scores.")
        link("grade", "Grade papers", ":material/document_scanner:")
    exams = repo.exams()
    records = repo.records()
    average = sum(row["Percentage"] for row in records) / len(records) if records else None
    with st.container(key="dashboard_metrics"):
        a, b, c = st.columns(3)
        a.metric("Exams", len(exams), border=True)
        b.metric("Papers graded", len(records), border=True)
        c.metric("Average score", f"{average:.1f}%" if average is not None else "—", border=True)
    st.subheader("Exam workspace")
    a, b, c = st.columns(3, border=True)
    if "exam" in st.session_state["routes"]:
        with a:
            link("exam", "Set Up Exam", ":material/edit_document:")
            st.caption("Set the model answer and print sheets for your class.")
    else:
        with a:
            link("grade", "Grade papers", ":material/document_scanner:")
            st.caption("Upload one paper or several at once.")
    with b:
        link("results", "Find Results", ":material/search:")
        st.caption("Search for a student by name or ID.")
    with c:
        if "analytics" in st.session_state["routes"]:
            link("analytics", "Score Summary", ":material/bar_chart:")
            st.caption("Review scores and download a class workbook.")
        else:
            link("lab", "Processing Lab", ":material/science:")
            st.caption("Inspect how answer sheets are processed.")
    st.subheader("Recent exams")
    if exams:
        st.dataframe([{"Exam": exam.title, "Subject": exam.subject,
                       "Questions": len(exam.key), "Maximum marks": exam.maximum}
                      for exam in exams[:8]], width="stretch", hide_index=True)
    else:
        st.info("No exams yet. Set up an exam to get started.")
    if "analytics" in st.session_state["routes"]:
        link("lab", "Processing Lab", ":material/science:")


def setup(repo):
    header("Set Up Exam", "Set the model answer, add students, and print their answer sheets.")
    if getattr(repo, "role", "demo") == "professor":
        key_tab, printing = st.tabs(["Model Answer", "Print Answer Sheets"])
        with key_tab:
            answer_key_upload(repo)
        with printing:
            generator(repo, embedded=True)
        return
    details, key_tab, printing = st.tabs(["Exam Details", "Model Answer", "Print Answer Sheets"])
    with details:
        examination(repo)
    with key_tab:
        answer_key_upload(repo)
    with printing:
        generator(repo, embedded=True)


def answer_key_upload(repo):
    st.subheader("Upload a model answer")
    st.caption("Choose the exam, upload the model answer once, and check the choices before saving.")
    exams = repo.exams()
    if not exams:
        st.info("Save the exam details first.")
        return
    exam = st.selectbox("Exam", exams, format_func=lambda item: item.title, key="model_answer_exam")
    st.caption(f"{len(exam.key)} questions · Choices {', '.join(CHOICES[:exam.choices])}")
    with st.expander("Accepted files"):
        st.write("Upload a photo or PDF of a filled answer sheet. For a solved PDF or text file, "
                 "add a choice such as `Answer: B` below each numbered question. "
                 "For Excel or CSV, use the columns `question` and `answer`.")
    file = st.file_uploader("Model answer file", type=["jpg", "jpeg", "png", "pdf", "xlsx", "csv", "txt"],
                            key="answer_key_file")
    if st.session_state.get("answer_key_saved", (None,))[0] == exam.exam_id:
        st.success("Model answer saved. Grade Papers uses this key for new uploads.")
    if not file:
        return
    data = file.getvalue()
    signature = (exam.version_id, file.name, sha256(data).hexdigest())
    if st.button("Read answers", key="read_key_file"):
        st.session_state.pop("answer_key_preview", None)
        st.session_state.pop("answer_key_saved", None)
        try:
            answers = read_answer_key(exam, data, file.name)
        except ValueError as error:
            st.error(str(error))
        else:
            st.session_state["answer_key_preview"] = (signature, answers)
    preview = st.session_state.get("answer_key_preview")
    if not preview or preview[0] != signature:
        return
    answers = preview[1]
    st.subheader("Check the answers")
    st.dataframe({"Question": list(range(1, len(answers) + 1)), "Answer": answers},
                 hide_index=True, width="stretch", height=300)
    if st.button("Save model answer", key="save_key_file", type="primary"):
        try:
            version = repo.save_answer_key(exam, answers)
        except ValueError as error:
            st.error(str(error))
        else:
            st.session_state.pop("answer_key_preview", None)
            st.session_state["answer_key_saved"] = (exam.exam_id, version)
            st.rerun()


def examination(repo):
    st.caption("Choose the questions, marks, and correct answers. Editing an exam saves a new version.")
    exams = repo.exams()
    selected = st.selectbox("Exam to edit", [None, *exams],
                            format_func=lambda e: f"{e.title} · #{e.exam_id}" if e else "New exam")
    tag = selected.version_id if selected else 0
    a, b = st.columns(2)
    title = a.text_input("Exam name", selected.title if selected else "", max_chars=70, key=f"title{tag}")
    subject = b.text_input("Subject", selected.subject if selected else "", max_chars=70, key=f"subject{tag}")
    a, b, c = st.columns(3)
    count = a.number_input("Questions", 1, 80, len(selected.key) if selected else 20, key=f"count{tag}")
    choices = b.number_input("Choices", 2, 6, selected.choices if selected else 4, key=f"choices{tag}")
    marks = c.number_input("Marks per question", 0.01, 100.0, selected.marks if selected else 1.0,
                           step=0.25, key=f"marks{tag}")
    st.subheader("Answer key")
    st.caption(f"Total marks: {count * marks:g}. Pick the correct answer for each question.")
    letters = list(CHOICES[:choices])
    editor = st.data_editor(
        pd.DataFrame({"Question": list(range(1, count + 1)),
                      "Correct answer": [selected.key[i] if selected and i < len(selected.key)
                                         and selected.key[i] in letters else "A" for i in range(count)]}),
        disabled=["Question"], hide_index=True, width="stretch", height=420,
        key=f"key{tag}_{count}_{choices}",
        column_config={"Correct answer": st.column_config.SelectboxColumn(options=letters, required=True)})
    if st.button("Save exam", type="primary"):
        try:
            exam = Exam(title.strip(), subject.strip(), choices, marks,
                        tuple(editor["Correct answer"]), selected.exam_id if selected else 0)
            repo.save_exam(exam)
            st.success("Exam saved. Open the Print Answer Sheets tab when you are ready to print.")
        except ValueError as error:
            st.error(str(error))


def generator(repo, embedded=False):
    description = "Choose an exam and student, then download the sheet to print."
    if embedded:
        st.subheader("Print Answer Sheets")
        st.caption(description)
    else:
        header("Print Answer Sheets", description)
    if not repo.exams():
        st.info("Set up an exam before printing answer sheets.")
        if not embedded:
            link("exam", "Set up an exam", ":material/add:")
        return
    exam = select_exam(repo, label="Exam", choose_revision=True, revision_label="Exam version")
    st.caption(f"{len(exam.key)} questions · {exam.choices} choices · {exam.maximum:g} marks")
    roster = repo.roster(exam.exam_id)
    roster_changed = False
    with st.expander("Add student list", expanded=not roster):
        st.caption("Upload Excel or CSV once per exam. Name the first column `name` and the second `id`.")
        roster_file = st.file_uploader("Student list file", type=["csv", "xlsx"])
        if roster_file and st.button("Save student list"):
            try:
                repo.import_roster(exam.exam_id, read_roster(roster_file.getvalue(), roster_file.name))
                st.session_state.pop(f"roster_bundle_{exam.version_id}", None)
            except (ValueError, OSError):
                st.error("Check the file. Each row needs a name and a unique student ID with 1 to 16 digits.")
            else:
                st.success("Student list saved.")
                roster_changed = True
    if roster_changed:
        roster = repo.roster(exam.exam_id)
    if roster:
        st.subheader("Print one sheet")
        choice = st.selectbox("Student", roster, format_func=lambda row: f"{row[0]} · {row[1]}")
        st.download_button("Download student sheet", pdf_sheet(exam, choice[1], choice[0]),
                           "student-answer-sheet.pdf", "application/pdf", type="primary")
        with st.expander("Print for the whole class"):
            pack_key = f"roster_bundle_{exam.version_id}"
            if st.button("Make class sheets"):
                package = BytesIO()
                with ZipFile(package, "w") as archive:
                    for index, (student_name, student_id) in enumerate(roster, 1):
                        archive.writestr(f"student-{index:04d}.pdf", pdf_sheet(exam, student_id, student_name))
                st.session_state[pack_key] = package.getvalue()
            if pack_key in st.session_state:
                st.download_button("Download all sheets (.zip)", st.session_state[pack_key],
                                   "personalized-sheets.zip", "application/zip")
    with st.expander("Preview a blank sheet"):
        language = st.selectbox("Handwritten name language", ["English", "Arabic"])
        pdf = pdf_sheet(exam, name_language="ar" if language == "Arabic" else "en")
        with pymupdf.open(stream=pdf, filetype="pdf") as sheet:
            st.image(sheet[0].get_pixmap().tobytes("png"), width=540)
        st.download_button("Download blank sheet", pdf, "answer-sheet.pdf", "application/pdf")


def analytics(repo):
    header("Score Summary", "See how students did on one version of an exam.")
    exam = select_exam(repo, choose_revision=True, revision_label="Exam version")
    revision = exam.version_id
    records = [row for row in repo.records(exam.exam_id) if row["Revision"] == revision]
    if getattr(repo, "manages_exams", True):
        with st.expander("Publish and download grades", expanded=True):
            graded = {row["Student ID"] for row in records}
            roster = [{"name": name, "id": student_id,
                       "status": "Graded" if student_id in graded else "No score for this version"}
                      for name, student_id in repo.roster(exam.exam_id)]
            st.download_button("Download full class workbook (.xlsx)", excel_report(records, roster=roster),
                               "class-workbook.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            st.download_button("Download grades only (.xlsx)",
                               excel_report(grade_rows(records), columns=("name", "id", "grade")),
                               "grades.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            publication_panel(repo, exam.exam_id, revision)
    if not records:
        st.info("Save a score to see the summary.")
        return
    where = st.text_input("Search by name or student ID").strip().casefold()
    records = [row for row in records if where in row["Student"].casefold()
               or where in row["Student ID"].casefold()]
    passing = st.slider("Pass mark (%)", 0, 100, 50)
    if not records:
        st.info("No matching results.")
        return
    scores = [row["Score"] for row in records]
    passed = sum(row["Percentage"] >= passing for row in records)
    values = [("Papers graded", len(scores)), ("Average score", f"{sum(scores)/len(scores):.2f}"),
              ("Highest score", max(scores)), ("Lowest score", min(scores)),
              ("Passed", passed), ("Failed", len(scores) - passed)]
    for column, (label, value) in zip(st.columns(6), values):
        column.metric(label, value, border=True)
    st.subheader("Scores by range")
    st.bar_chart(score_distribution(records), sort=False)
    st.subheader("Results by question")
    detail = question_performance([repo.detail(row["Record"])[1] for row in records])
    st.bar_chart(detail[["Correct"]], y_label="Correct answers (%)")
    st.write("Questions with the most wrong answers")
    st.dataframe(detail.sort_values("Incorrect", ascending=False), width="stretch")
    st.subheader("Matching scores")
    st.dataframe(records, width="stretch")
    if getattr(repo, "manages_exams", True):
        downloads(records, "analytics")


def publication_panel(repo, exam_id, version_id):
    counts = repo.publication_counts(exam_id, version_id)
    published_now = st.session_state.pop(f"published_notice_{version_id}", None)
    if published_now is not None:
        st.success(f"Published {published_now} scores.")
    st.caption("Students see their own grade in My Results. Staff can download the full published list.")
    st.caption(f"{counts['published']} published · {counts['ready']} waiting to publish")
    if counts["published"]:
        st.download_button("Download Published Grades (.xlsx)",
                           excel_report(repo.published_grade_sheet(exam_id, version_id)),
                           f"published-grades-{exam_id}-{version_id}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           key=f"published_excel_{version_id}")
    unmatched = counts["total"] - counts["published"] - counts["ready"]
    if unmatched:
        st.info(f"{unmatched} saved scores need a matching student in this exam's roster.")
    if not counts["ready"]:
        return
    confirm = st.checkbox("I have checked these scores and want students to see them.",
                          key=f"publish_confirm_{version_id}")
    if st.button("Publish scores", type="primary", disabled=not confirm, key=f"publish_{version_id}"):
        st.session_state[f"published_notice_{version_id}"] = repo.publish_scores(exam_id, version_id)
        st.rerun()


def student_results(repo):
    header("My Results", "These are the scores your instructors have published for you.")
    records = repo.results()
    if not records:
        st.info("No scores have been published for you yet.")
        return
    for record in records:
        with st.container(border=True):
            title, score = st.columns([2, 1])
            title.subheader(record["Exam"])
            title.caption(record["Subject"])
            score.metric("Score", f"{record['Score']:g} / {record['Maximum']:g}",
                         f"{record['Percentage']:g}%", delta_color="off")

