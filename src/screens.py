import pandas as pd
import streamlit as st

from .model import CHOICES, Exam
from .reports import question_performance, score_distribution
from .preview import preview_svg
from .sheet import pdf_sheet
from .ui_common import downloads, header, link, select_exam


def dashboard(repo):
    header("Dashboard", "Create exams, scan answer sheets, and review student performance.")
    exams = repo.exams()
    records = repo.records()
    a, b, c = st.columns(3)
    a.metric("Examinations", len(exams), border=True)
    b.metric("Finalized sheets", len(records), border=True)
    average = sum(row["Percentage"] for row in records) / len(records) if records else None
    c.metric("Average grade", f"{average:.1f}%" if average is not None else "—", border=True)
    st.subheader("Quick actions")
    a, b, c = st.columns(3)
    with a:
        link("exam", "Create examination", ":material/add:")
    with b:
        link("grade", "Grade answer sheets", ":material/document_scanner:")
    with c:
        link("lab", "Open processing lab", ":material/science:")
    st.subheader("Recent examinations")
    if exams:
        st.dataframe([{"Examination": exam.title, "Subject": exam.subject,
                       "Questions": len(exam.key), "Maximum marks": exam.maximum}
                      for exam in exams[:8]], width="stretch")
    else:
        st.info("Your examination list will appear here after you save an exam.")


def examination(repo):
    header("Create Examination", "Set the format and answer key. Saving an edit creates a new revision.")
    exams = repo.exams()
    selected = st.selectbox("Configuration", [None, *exams],
                            format_func=lambda e: f"{e.title} · #{e.exam_id}" if e else "New examination")
    tag = selected.version_id if selected else 0
    a, b = st.columns(2)
    title = a.text_input("Examination name", selected.title if selected else "", max_chars=70, key=f"title{tag}")
    subject = b.text_input("Subject", selected.subject if selected else "", max_chars=70, key=f"subject{tag}")
    a, b, c = st.columns(3)
    count = a.number_input("Questions", 1, 80, len(selected.key) if selected else 20, key=f"count{tag}")
    choices = b.number_input("Choices", 2, 6, selected.choices if selected else 4, key=f"choices{tag}")
    marks = c.number_input("Marks per question", 0.01, 100.0, selected.marks if selected else 1.0,
                           step=0.25, key=f"marks{tag}")
    st.subheader("Answer key")
    st.caption(f"Maximum grade {count * marks:g}. Select a correct option for each question.")
    letters = list(CHOICES[:choices])
    editor = st.data_editor(
        pd.DataFrame({"Question": list(range(1, count + 1)),
                      "Correct answer": [selected.key[i] if selected and i < len(selected.key)
                                         and selected.key[i] in letters else "A" for i in range(count)]}),
        disabled=["Question"], hide_index=True, width="stretch", height=420,
        key=f"key{tag}_{count}_{choices}",
        column_config={"Correct answer": st.column_config.SelectboxColumn(options=letters, required=True)})
    if st.button("Save examination", type="primary"):
        try:
            exam = Exam(title.strip(), subject.strip(), choices, marks,
                        tuple(editor["Correct answer"]), selected.exam_id if selected else 0)
            repo.save_exam(exam)
            st.success("Examination saved.")
            link("print", "Generate a printable sheet", ":material/print:")
        except ValueError as error:
            st.error(str(error))


def generator(repo):
    header("Bubble Sheet Generator", "Preview and print an A4 sheet for the selected examination.")
    exam = select_exam(repo, choose_revision=True)
    st.write(f"{len(exam.key)} questions · {exam.choices} choices · {exam.maximum:g} marks")
    pdf = pdf_sheet(exam)
    st.download_button("Download A4 PDF", pdf, "answer-sheet.pdf", "application/pdf", type="primary")
    st.image(preview_svg(exam), width=540)


def analytics(repo):
    header("Examination Analytics", "Analyze finalized results for a single answer-key revision.")
    exam = select_exam(repo)
    records = repo.records(exam.exam_id)
    if not records:
        st.info("Finalize a grade to view analytics.")
        return
    revisions = sorted({row["Revision"] for row in records}, reverse=True)
    revision = st.selectbox("Answer key revision", revisions)
    records = [row for row in records if row["Revision"] == revision]
    where = st.text_input("Filter student name or ID").strip().casefold()
    records = [row for row in records if where in row["Student"].casefold()
               or where in row["Student ID"].casefold()]
    passing = st.slider("Passing percentage", 0, 100, 50)
    if not records:
        st.info("No matching results.")
        return
    scores = [row["Score"] for row in records]
    passed = sum(row["Percentage"] >= passing for row in records)
    values = [("Graded sheets", len(scores)), ("Average score", f"{sum(scores)/len(scores):.2f}"),
              ("Highest score", max(scores)), ("Lowest score", min(scores)),
              ("Passed", passed), ("Failed", len(scores) - passed)]
    for column, (label, value) in zip(st.columns(6), values):
        column.metric(label, value, border=True)
    st.subheader("Score distribution")
    st.bar_chart(score_distribution(records), sort=False)
    st.subheader("Question performance")
    detail = question_performance([repo.detail(row["Record"])[1] for row in records])
    st.bar_chart(detail[["Correct"]], y_label="Correct answers (%)")
    st.write("Highest incorrect-answer rates")
    st.dataframe(detail.sort_values("Incorrect", ascending=False), width="stretch")
    st.subheader("Filtered results")
    st.dataframe(records, width="stretch")
    downloads(records, "analytics")
