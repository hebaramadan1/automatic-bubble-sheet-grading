import streamlit as st

from .reports import csv_report, excel_report


def header(title, description):
    st.title(title)
    st.caption(description)


def link(route, label, icon):
    st.page_link(st.session_state["routes"][route], label=label, icon=icon)


def select_exam(repo, label="Examination", choose_revision=False):
    exams = repo.exams()
    if not exams:
        st.info("Create an examination to continue.")
        link("exam", "Create examination", ":material/add:")
        st.stop()
    selected = st.selectbox(label, exams, format_func=lambda exam: f"{exam.title} · #{exam.exam_id}")
    if choose_revision:
        revisions = repo.revisions(selected.exam_id)
        return st.selectbox("Answer key revision", revisions, key=f"revision_{selected.exam_id}",
                            format_func=lambda exam: f"#{exam.version_id} · {exam.title}")
    return selected


def downloads(records, key):
    a, b = st.columns(2)
    a.download_button("Download CSV", csv_report(records), "results.csv", "text/csv", key=f"{key}_csv")
    b.download_button("Download Excel", excel_report(records), "results.xlsx",
                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                      key=f"{key}_xlsx")


def thresholds(key):
    with st.expander("Detection settings"):
        threshold = st.slider("Fill threshold", 0.35, 0.85, 0.55, 0.01, key=f"{key}_threshold")
        margin = st.slider("Review margin", 0.05, 0.30, 0.15, 0.01, key=f"{key}_margin")
        block = st.slider("Adaptive window (pixels)", 31, 101, 61, 2, key=f"{key}_block")
        bias = st.slider("Adaptive offset", 3, 25, 12, key=f"{key}_bias")
    return threshold, margin, block, bias
