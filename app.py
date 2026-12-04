import os
from pathlib import Path
from tempfile import TemporaryDirectory

import streamlit as st

from src import screens, review_ui
from src.access import StaffRepository, StudentRepository, university_access
from src import demo
from src.printed_id import valid_id
from src.storage import Repository

st.set_page_config(page_title="GradeFlow", page_icon="◉", layout="wide")
st.html(Path(__file__).with_name("assets") / "interface.css")

@st.cache_resource
def configured_repository(path):
    return Repository(path)

db_path = os.environ.get("BUBBLE_GRADER_DB")
policy = os.environ.get("BUBBLE_GRADER_STAFF_POLICY")
if policy:
    if not db_path:
        st.error("Configure the university database before enabling university sign-in.")
        st.stop()
    repo = university_access(configured_repository(db_path), policy)
elif os.environ.get("BUBBLE_GRADER_ROLE_DEMO") == "1" and st.get_option("server.address") == "127.0.0.1":
    sample = configured_repository(str(demo.ROLE_DEMO_DB))
    demo.seed_sample_class(sample)
    repo = demo.demo_role(sample)
elif db_path and st.get_option("server.address") == "127.0.0.1":
    repo = configured_repository(db_path)
    student_id = os.environ.get("BUBBLE_GRADER_DEMO_STUDENT_ID")
    if student_id:
        if not valid_id(student_id):
            st.error("Configure a valid numeric demo student ID.")
            st.stop()
        repo = StudentRepository(repo, student_id)
else:
    if "demo_storage" not in st.session_state:
        st.session_state.demo_storage = TemporaryDirectory(prefix="gradeflow-demo-")
    repo = Repository(Path(st.session_state.demo_storage.name) / "demo.sqlite")
    role = st.session_state.get("demo_account")
    if not role:
        def pick_account():
            st.title("Choose a demo account")
            st.caption("Start with an empty workspace. Use student ID 10001 to test publication.")
            for label, value in (("Open instructor demo", "instructor"),
                                 ("Open assistant demo", "assistant"), ("Open student demo", "student")):
                st.button(label, on_click=lambda selected=value: st.session_state.update(demo_account=selected))

        st.navigation([st.Page(pick_account, title="Choose account", default=True)], position="hidden").run()
        st.stop()
    if st.sidebar.button("Switch demo account"):
        storage = st.session_state.demo_storage
        st.session_state.clear()
        st.session_state.demo_storage = storage
        st.rerun()
    st.sidebar.caption("Demo session · Download results before closing or refreshing.")
    if role == "student":
        repo = StudentRepository(repo, demo.DEMO_STUDENT_ID)
    elif role == "assistant":
        repo = StaffRepository(repo, "assistant", [exam.exam_id for exam in repo.exams()])

if isinstance(repo, StudentRepository):
    st.navigation([st.Page(lambda: screens.student_results(repo), title="My Results",
                           default=True)], position="hidden").run()
    st.stop()

routes = [
    ("Dashboard", "dashboard", ":material/dashboard:", screens.dashboard),
    ("Set Up Exam", "exam", ":material/edit_document:", screens.setup),
    ("Print Answer Sheets", "print", ":material/print:", screens.generator),
    ("Grade Papers", "grade", ":material/document_scanner:", review_ui.upload),
    ("Find Results", "results", ":material/fact_check:", review_ui.results),
    ("Score Summary", "analytics", ":material/monitoring:", screens.analytics),
    ("Processing Lab", "lab", ":material/science:", review_ui.lab),
]
pages = {}
for title, path, icon, view in routes:
    if path in {"exam", "print", "analytics"} and not getattr(repo, "manages_exams", True):
        continue
    def render(view=view):
        view(repo)
    pages[path] = st.Page(render, title=title, url_path=path, icon=icon,
                          default=path == "dashboard", visibility="hidden" if path in {"print", "lab"} else "visible")
st.session_state["routes"] = pages
with st.sidebar:
    st.markdown("### ◉ GradeFlow")
navigation = st.navigation(list(pages.values()))
navigation.run()

