from hashlib import sha256

import cv2
import streamlit as st

from .model import CHOICES, grade, review
from .intake import finalize_draft, read_identity
from .handwriting import handwriting_fields, matching_saved_name, normalize_digits
from .printed_id import valid_id
from .streamlit_handwriting import read_student_fields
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


def show_upload_scores(drafts):
    if len(drafts) == 1:
        draft = drafts[0]
        summary, _ = grade(draft["exam"], draft["marks"])
        label = "Provisional score" if summary["Ambiguous"] else "Score"
        st.metric(label, f"{summary['Score']:g} / {summary['Maximum']:g}", border=True)
        if summary["Ambiguous"]:
            st.caption("Review unclear answers to finalize the score.")
    elif drafts:
        scores = []
        for draft in drafts:
            summary, _ = grade(draft["exam"], draft["marks"])
            scores.append({"Paper": draft["name"],
                           "Score": f"{summary['Score']:g} / {summary['Maximum']:g}",
                           "Answers to check": summary["Ambiguous"]})
        st.dataframe(scores, hide_index=True, width="stretch")


def upload(repo):
    header("Grade Papers", "Choose an exam and upload the completed answer sheets.")
    exam_column, mode_column = st.columns([2, 1])
    with exam_column:
        exam = select_exam(repo, choose_revision=True)
    with mode_column:
        batch = st.radio("How many papers?", ["One paper", "Several papers"], horizontal=True) == "Several papers"
    require_identity = ("demo_storage" in st.session_state or hasattr(repo, "role")
                        or repo.has_roster(exam.exam_id))
    with st.container(border=True, key="grade_upload"):
        st.markdown("#### Upload papers")
        chosen = st.file_uploader("Student answer sheets", type=["jpg", "jpeg", "png"],
                                  accept_multiple_files=batch, key=f"upload_{batch}", label_visibility="collapsed")
        hint = "Use clear images with all four corner squares visible."
        if require_identity:
            hint += " The score appears first. Check the name and ID if the paper needs review."
        st.caption(hint)
    files = chosen if batch else [chosen] if chosen else []
    if not files:
        st.session_state.pop("processed_intake", None)
        return
    if len(files) > 20:
        st.error("Upload up to 20 papers at a time.")
        return
    if st.checkbox("Preview uploaded paper"):
        index = st.selectbox("Image", range(len(files)), format_func=lambda i: f"{i+1}. {files[i].name}")
        try:
            image = load_image(files[index].getvalue())
            height, width = image.shape[:2]
            st.caption(f"{width} × {height} pixels")
            show(image)
        except ScanError as error:
            st.error(str(error))
    fingerprint = (exam.version_id,
                   tuple((file.name, sha256(file.getvalue()).hexdigest()) for file in files))
    already_processed = fingerprint == st.session_state.get("processed_intake")
    if require_identity:
        process_now = not already_processed
    else:
        process_now = st.button("Grade papers", type="primary")
    if not process_now and not already_processed:
        return
    scores_panel = st.container()
    if process_now:
        drafts, errors = [], []
        progress = st.progress(0, text="Grading answer bubbles")
        for index, file in enumerate(files, 1):
            data = file.getvalue()
            progress.progress((index - 1) / len(files), text=f"Grading {file.name}")
            try:
                scan = process(data, exam)
                scan.stages = {"Perspective correction": scan.stages["Perspective correction"]}
                drafts.append({"exam": exam, "name": file.name, "data": data, "scan": scan,
                               "marks": list(scan.marks)})
            except (ValueError, cv2.error) as error:
                errors.append((file.name, str(error)))
        with scores_panel:
            show_upload_scores(drafts)
        for index, draft in enumerate(drafts, 1):
            corrected = draft["scan"].stages["Perspective correction"]
            progress.progress((index - 1) / len(drafts), text=f"Reading name and ID on {draft['name']}")
            try:
                identity = read_identity(repo, exam, corrected)
                handwritten = None
                if identity and handwriting_fields(corrected) is not None:
                    draft["metadata"] = identity
                    draft["identity_review"] = "The printed ID matched the student list. Check the name and ID before saving."
                    continue
                if not identity:
                    handwritten = read_student_fields(corrected, cloud_models="demo_storage" in st.session_state)
                if handwritten is not None:
                    name, student_id, message = handwritten
                    if name and student_id:
                        registered = repo.identity(exam.exam_id, student_id)
                        candidates = [registered[0]] if registered else []
                        name = matching_saved_name(name, candidates) or name
                    draft["metadata"] = (name, student_id)
                    draft["identity_review"] = message
                elif identity:
                    draft["metadata"] = identity
                    draft["verified_identity"] = True
                    if not any(mark.status == "Ambiguous" for mark in draft["marks"]):
                        try:
                            finalize_draft(repo, draft)
                        except ValueError as error:
                            draft["submission_error"] = str(error)
                elif repo.has_roster(exam.exam_id):
                    draft["submission_error"] = "The printed student ID could not be matched to this exam roster. Check the ID and rescan the personalized sheet."
                elif require_identity:
                    draft["identity_review"] = "Enter the student name and ID from the paper before saving."
            except (ValueError, cv2.error) as error:
                draft["identity_review"] = f"The identity could not be read. Check the paper before saving. {error}"
        saved_count = sum("saved" in draft for draft in drafts)
        progress.progress(1.0, text=f"{len(drafts)} processed · {saved_count} saved · {len(errors)} failed")
        st.session_state["batch_number"] = st.session_state.get("batch_number", 0) + 1
        st.session_state["processed_intake"] = fingerprint
        st.session_state["drafts"] = drafts
        st.session_state["scan_errors"] = errors
    else:
        with scores_panel:
            show_upload_scores(st.session_state.get("drafts", []))
    for filename, error in st.session_state.get("scan_errors", []):
        st.error(f"{filename} — {error}")
    if st.session_state.get("drafts"):
        if st.button("Review results", type="primary", icon=":material/fact_check:"):
            st.session_state["results_view"] = "Recent papers"
            st.switch_page(st.session_state["routes"]["results"])


def details_table(rows):
    st.dataframe(rows, hide_index=True, width="stretch",
                 column_config={"Fill margin": st.column_config.NumberColumn(format="%.3f")})
    st.caption("A small gap means the two darkest bubbles were shaded by similar amounts.")


def new_results(repo):
    drafts = st.session_state.get("drafts", [])
    if not drafts:
        st.info("Grade papers to start a review.")
        link("grade", "Grade papers", ":material/document_scanner:")
        return
    batch = st.session_state["batch_number"]
    summary_rows = []
    for draft in drafts:
        summary, _ = grade(draft["exam"], draft["marks"])
        summary_rows.append({"Image": draft["name"], "Exam": draft["exam"].title,
                             "Student": draft.get("metadata", ("", ""))[0],
                             "Student ID": draft.get("metadata", ("", ""))[1],
                             "Status": "Finalized" if "saved" in draft else
                             "Blocked" if draft.get("submission_error") else
                             "Needs review" if summary["Ambiguous"] else "Ready", **summary})
    st.dataframe(summary_rows, hide_index=True, width="stretch")
    index = st.selectbox("Choose a paper", range(len(drafts)),
                         format_func=lambda i: f"{i+1}. {drafts[i]['name']}", key=f"draft{batch}")
    draft = drafts[index]
    exam, scan, marks = draft["exam"], draft["scan"], draft["marks"]
    tag = f"{batch}_{index}"
    st.subheader(exam.title)
    a, b = st.columns(2)
    saved = draft.get("saved")
    draft_name, draft_id = draft.get("metadata", ("", ""))
    handwriting_review = draft.get("identity_review", "")
    confirmation = f"checked_identity_{tag}"
    if not saved and handwriting_review:
        st.caption(handwriting_review)
    if draft.get("verified_identity") or (not handwriting_review and
            (hasattr(repo, "role") or repo.has_roster(exam.exam_id))):
        a.metric("Student", draft_name or "Unidentified", border=True)
        b.metric("Student ID", draft_id or "—", border=True)
        name, student_id = draft_name, draft_id
    else:
        def reset_confirmation():
            st.session_state[confirmation] = False

        name = a.text_input("Student name", value=draft_name, max_chars=100, key=f"name{tag}",
                            disabled=bool(saved), on_change=reset_confirmation if handwriting_review else None)
        student_id = b.text_input("Student ID", value=draft_id, max_chars=100, key=f"id{tag}",
                                  disabled=bool(saved), on_change=reset_confirmation if handwriting_review else None)
        if handwriting_review:
            student_id = normalize_digits(student_id.strip())
        if not saved:
            draft["metadata"] = (name, student_id)
    unresolved = [i for i, mark in enumerate(scan.marks) if mark.status == "Ambiguous"]
    if unresolved and "saved" not in draft:
        with st.expander("Check unclear answers", expanded=True):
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
    c.metric("Answers to check", summary["Ambiguous"], border=True)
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
    checked = not handwriting_review or bool(saved) or st.checkbox(
        "I checked the name and ID against the paper", key=confirmation)
    can_save = bool(name.strip() or student_id.strip()) and not summary["Ambiguous"] and checked
    if handwriting_review:
        can_save = can_save and bool(name.strip()) and valid_id(student_id)
    if draft.get("submission_error"):
        st.error(draft["submission_error"])
    elif "saved" in draft:
        st.success("Score saved.")
        if draft.get("export_pending"):
            st.warning("The score is saved. The Excel file could not be updated. Download a fresh copy from Score Summary.")
    elif st.button("Save score", type="primary", disabled=not can_save, key=f"save{tag}"):
        try:
            if handwriting_review and repo.has_roster(exam.exam_id):
                registered = repo.identity(exam.exam_id, student_id)
                if not registered or registered[0].casefold() != name.strip().casefold():
                    raise ValueError("The name and ID must match this exam's student list.")
                draft["metadata"] = registered
            finalize_draft(repo, draft)
        except ValueError as error:
            st.error(str(error))
        else:
            st.rerun()
    st.download_button("Download marked paper", image, "annotated.png", "image/png")
    if "saved" in draft:
        st.download_button("Download student report", student_report(exam, name, student_id, summary, rows),
                           "student-report.pdf", "application/pdf", key="draft_pdf")


def saved_results(repo):
    exams = {0: "All exams", **{e.exam_id: f"{e.title} · #{e.exam_id}" for e in repo.exams()}}
    with st.form("find_student"):
        search_column, exam_column = st.columns([2, 1])
        search = search_column.text_input("Search by name or student ID", placeholder="Enter a name or ID").strip()
        exam_id = exam_column.selectbox("Exam", list(exams), format_func=exams.__getitem__)
        submitted = st.form_submit_button("Search", type="primary")
    if submitted:
        st.session_state["student_search"] = (search, exam_id)
        change_search_page(0)
    term, selected_exam = st.session_state.get("student_search", ("", 0))
    if not term:
        if submitted:
            st.info("Enter a student name or ID to search.")
        return
    if selected_exam not in exams:
        st.info("Choose an exam and search again.")
        return
    page = st.session_state.get("student_search_page", 0)
    page_size = 20
    matches = repo.records(selected_exam, term, limit=page_size + 1, offset=page * page_size)
    has_next = len(matches) > page_size
    if page or has_next:
        previous, current, following = st.columns([1, 2, 1])
        previous.button("Previous", disabled=page == 0, on_click=change_search_page, args=(page - 1,))
        current.caption(f"Page {page + 1}")
        following.button("Next", disabled=not has_next, on_click=change_search_page, args=(page + 1,))
    if not matches:
        st.info("No students match your search.")
        return
    record = st.selectbox("Open a student result", matches[:page_size], index=None, key="open_student_result",
                          placeholder="Choose a student",
                          format_func=lambda row: f"{row['Student']} · {row['Student ID']} · {row['Exam']}")
    if record is None:
        return
    st.subheader(record["Student"] or record["Student ID"])
    st.caption(f"{record['Student ID']} · {record['Exam']}")
    score, percent = st.columns(2)
    score.metric("Score", f"{record['Score']:g} / {record['Maximum']:g}", border=True)
    percent.metric("Grade", f"{record['Percentage']:g}%", border=True)
    result = record["Record"]
    try:
        image, rows = repo.detail(result)
    except ValueError as error:
        st.info(str(error))
        return
    st.image(image, width=560)
    details_table(rows)
    st.download_button("Download marked paper", image, "annotated.png", "image/png")
    st.download_button("Download saved report",
                       student_report(repo.exam(record["Revision"]), record["Student"],
                                      record["Student ID"], record, rows), "student-report.pdf",
                       "application/pdf")
    if not getattr(repo, "manages_exams", True):
        return
    if not hasattr(repo, "role"):
        edit_student(repo, result, record)
    with st.expander("Delete record"):
        confirmed = st.checkbox("I want to permanently delete this score", key=f"confirm{result}")
        if st.button("Delete result", disabled=not confirmed, key=f"delete{result}"):
            repo.delete(result)
            st.rerun()


def change_search_page(page):
    st.session_state["student_search_page"] = page
    st.session_state.pop("open_student_result", None)


def edit_student(repo, result, record):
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


def results(repo):
    header("Find Results", "Search for a student to view their saved score.")
    st.session_state.setdefault("results_view", "Saved scores")
    view = st.segmented_control("Results view", ["Saved scores", "Recent papers"],
                                key="results_view", label_visibility="collapsed")
    if view == "Recent papers":
        new_results(repo)
    else:
        saved_results(repo)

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
