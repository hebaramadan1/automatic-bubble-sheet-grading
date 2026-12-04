from pathlib import Path

import cv2
import streamlit as st

from .model import CHOICES, grade, review
from .reports import student_report
from .ui_common import header, link, select_exam, thresholds
from .vision import ScanError, annotate, load_image, png, process

STAGES = {
    "Original": "Decode the photograph and apply its EXIF orientation. OpenCV represents color as BGR.",
    "Grayscale": "Combine color channels into a single intensity channel and resize for registration.",
    "Gaussian blur": "Apply a weighted neighborhood average to suppress high-frequency noise.",
    "Canny edges": "Use intensity gradients and hysteresis to find boundaries. Square edge contours supplement threshold candidates.",
    "Otsu threshold": "Select one global threshold by maximizing between-class variance.",
    "Adaptive threshold": "Compare each pixel to its Gaussian-weighted neighborhood to compensate for uneven light.",
    "Morphology": "Closing (dilation then erosion) joins small gaps. Opening (erosion then dilation) removes specks.",
    "Registration": "Find square contours, test quadrilaterals, and verify the printed template code.",
    "Perspective correction": "A homography maps the four registration centers onto fixed A4 coordinates.",
    "Answer regions": "Interior circular masks locate the pixels used to score each bubble.",
    "Normalized threshold": "Segment dark marks after rectification. The fill ratio is the fraction of foreground pixels inside each mask.",
    "Annotated result": "Apply the answer key and draw the classification of each response.",
}


def show(image):
    st.image(image, channels="BGR" if image.ndim == 3 else "RGB", width="stretch")


def upload(repo):
    header("Grade Answer Sheets", "Upload a scan or photo of the generated sheet with all four corner markers visible.")
    exam = select_exam(repo, choose_revision=True)
    batch = st.radio("Grading mode", ["Single", "Batch"], horizontal=True) == "Batch"
    chosen = st.file_uploader("Answer sheet images", type=["jpg", "jpeg", "png"],
                              accept_multiple_files=batch, key=f"upload_{batch}")
    files = chosen if batch else [chosen] if chosen else []
    params = thresholds("grade")
    if not files:
        return
    if len(files) > 20:
        st.error("Process up to 20 images per batch.")
        return
    with st.expander("Preview upload"):
        index = st.selectbox("Image", range(len(files)), format_func=lambda i: f"{i+1}. {files[i].name}")
        try:
            image = load_image(files[index].getvalue())
            height, width = image.shape[:2]
            st.caption(f"{width} × {height} pixels")
            show(image)
        except ScanError as error:
            st.error(str(error))
    if st.button("Process answer sheets", type="primary"):
        drafts, errors = [], []
        progress = st.progress(0)
        for index, file in enumerate(files, 1):
            data = file.getvalue()
            progress.progress((index - 1) / len(files), text=f"Processing {file.name}")
            try:
                scan = process(data, exam, *params)
                scan.stages = {"Perspective correction": scan.stages["Perspective correction"]}
                drafts.append({"exam": exam, "name": file.name, "data": data, "scan": scan,
                               "marks": list(scan.marks)})
            except (ScanError, cv2.error) as error:
                errors.append((file.name, str(error)))
        progress.progress(1.0, text=f"{len(drafts)} processed · {len(errors)} failed")
        st.session_state["batch_number"] = st.session_state.get("batch_number", 0) + 1
        st.session_state["drafts"] = drafts
        st.session_state["scan_errors"] = errors
    for filename, error in st.session_state.get("scan_errors", []):
        st.error(f"{filename} — {error}")
    if st.session_state.get("drafts"):
        link("results", "Review latest batch", ":material/fact_check:")


def details_table(rows):
    st.dataframe(rows, hide_index=True, width="stretch",
                 column_config={"Fill margin": st.column_config.NumberColumn(format="%.3f")})
    st.caption("Fill margin is the difference between the two highest fill ratios.")


def new_results(repo):
    drafts = st.session_state.get("drafts", [])
    if not drafts:
        st.info("Process answer sheets to start a review.")
        link("grade", "Grade answer sheets", ":material/document_scanner:")
        return
    batch = st.session_state["batch_number"]
    summary_rows = []
    for draft in drafts:
        summary, _ = grade(draft["exam"], draft["marks"])
        summary_rows.append({"Image": draft["name"], "Exam": draft["exam"].title,
                             "Status": "Finalized" if "saved" in draft else
                             "Needs review" if summary["Ambiguous"] else "Ready", **summary})
    st.dataframe(summary_rows, hide_index=True, width="stretch")
    index = st.selectbox("Inspect answer sheet", range(len(drafts)),
                         format_func=lambda i: f"{i+1}. {drafts[i]['name']}", key=f"draft{batch}")
    draft = drafts[index]
    exam, scan, marks = draft["exam"], draft["scan"], draft["marks"]
    tag = f"{batch}_{index}"
    st.subheader(exam.title)
    a, b = st.columns(2)
    saved = draft.get("saved")
    draft_name, draft_id = draft.get("metadata", ("", ""))
    name = a.text_input("Student name", value=draft_name, max_chars=100, key=f"name{tag}",
                        disabled=bool(saved))
    student_id = b.text_input("Student ID", value=draft_id, max_chars=100, key=f"id{tag}",
                              disabled=bool(saved))
    if not saved:
        draft["metadata"] = (name, student_id)
    unresolved = [i for i, mark in enumerate(scan.marks) if mark.status == "Ambiguous"]
    if unresolved and "saved" not in draft:
        with st.expander("Review ambiguous marks", expanded=True):
            for i in unresolved:
                options = [None, "", *CHOICES[:exam.choices]]
                previous = (marks[i].selected[0] if marks[i].selected else "") if marks[i].reviewed else None
                selection = st.selectbox(f"Question {i+1}", options, index=options.index(previous),
                                         format_func=lambda choice: "Needs review" if choice is None
                                         else choice or "Unanswered", key=f"review{tag}_{i}")
                marks[i] = scan.marks[i] if selection is None else review(scan.marks[i], selection)
    summary, rows = grade(exam, marks)
    a, b, c = st.columns(3)
    a.metric("Score", f"{summary['Score']:g} / {summary['Maximum']:g}", border=True)
    b.metric("Grade", f"{summary['Percentage']:g}%", border=True)
    c.metric("Awaiting review", summary["Ambiguous"], border=True)
    annotated = annotate(scan, exam, rows)
    st.caption("🟢 Correct · 🔴 Incorrect · 🔵 Correct option · ⚪ Unanswered · 🟠 Multiple or ambiguous")
    view = st.segmented_control("Sheet view", ["Original", "Processed", "Annotated"],
                                default="Annotated", key=f"view{tag}")
    if view == "Original":
        show(load_image(draft["data"]))
    elif view == "Processed":
        show(scan.stages["Perspective correction"])
    elif view == "Annotated":
        show(annotated)
    details_table(rows)
    image = png(annotated)
    if "saved" in draft:
        st.success("Grade finalized.")
    elif st.button("Finalize grade", type="primary",
                   disabled=bool(summary["Ambiguous"]) or not (name.strip() or student_id.strip()),
                   key=f"save{tag}"):
        try:
            draft["saved"] = repo.finalize(exam, name, student_id, draft["name"], draft["data"],
                                           summary, rows, image)
            draft["metadata"] = (name.strip(), student_id.strip())
        except ValueError as error:
            st.error(str(error))
        else:
            st.rerun()
    st.download_button("Download annotated PNG", image, "annotated.png", "image/png")
    if "saved" in draft:
        st.download_button("Download student report", student_report(exam, name, student_id, summary, rows),
                           "student-report.pdf", "application/pdf", key="draft_pdf")


def saved_results(repo):
    exams = {0: "All examinations", **{e.exam_id: f"{e.title} · #{e.exam_id}" for e in repo.exams()}}
    exam_id = st.selectbox("Examination filter", list(exams), format_func=exams.__getitem__)
    search = st.text_input("Search name or student ID")
    if not search.strip():
        st.info("Enter a student name or ID to find saved results.")
        return
    records = repo.records(exam_id, search)
    if not records:
        st.info("No finalized grades match these filters.")
        return
    record = st.selectbox("Open saved result", records,
                          index=None, placeholder="Choose a result",
                          format_func=lambda row: f"#{row['Record']} · {row['Student'] or row['Student ID']}")
    if record is None:
        return
    result = record["Record"]
    try:
        image, rows = repo.detail(result)
    except ValueError as error:
        st.info(str(error))
        return
    st.metric("Score", f"{record['Score']:g} / {record['Maximum']:g}", border=True)
    st.image(image, width=560)
    details_table(rows)
    st.download_button("Download saved annotation", image, "annotated.png", "image/png")
    st.download_button("Download saved report",
                       student_report(repo.exam(record["Revision"]), record["Student"],
                                      record["Student ID"], record, rows), "student-report.pdf",
                       "application/pdf")
    with st.expander("Edit student details"):
        with st.form(f"student{result}"):
            name = st.text_input("Student name", record["Student"], max_chars=100)
            student_id = st.text_input("Student ID", record["Student ID"], max_chars=100)
            if st.form_submit_button("Update student"):
                try:
                    repo.update_student(result, name, student_id)
                except ValueError as error:
                    st.error(str(error))
                else:
                    st.rerun()
    with st.expander("Delete record"):
        confirmed = st.checkbox("Permanently delete this finalized record", key=f"confirm{result}")
        if st.button("Delete result", disabled=not confirmed, key=f"delete{result}"):
            repo.delete(result)
            st.rerun()


def results(repo):
    header("Grading Results", "Review detected marks, finalize grades, and manage saved records.")
    if st.segmented_control("Results view", ["Latest batch", "Saved results"], default="Latest batch") == "Saved results":
        saved_results(repo)
    else:
        new_results(repo)


def lab(repo):
    header("Processing Lab", "Inspect the image-processing stages and experiment with detection settings.")
    exam = select_exam(repo)
    file = st.file_uploader("Lab image", type=["jpg", "jpeg", "png"])
    if file is None:
        return
    data = file.getvalue()
    params = thresholds("lab")
    try:
        scan = process(data, exam, *params)
    except ScanError as error:
        st.error(str(error))
        stages = error.stages
        if not stages:
            return
    except cv2.error as error:
        st.error(str(error))
        return
    else:
        _, rows = grade(exam, scan.marks)
        stages = scan.stages
        stages["Annotated result"] = annotate(scan, exam, rows)
    stage = st.selectbox("Processing stage", [name for name in STAGES if name in stages])
    st.write(STAGES[stage])
    show(stages[stage])

