import os
from pathlib import Path
from tempfile import TemporaryDirectory

import streamlit as st

from src import screens, review_ui
from src.storage import Repository

st.set_page_config(page_title="Bubble Sheet Studio", page_icon="◉", layout="wide")

@st.cache_resource
def configured_repository(path):
    return Repository(path)

db_path = os.environ.get("BUBBLE_GRADER_DB")
if db_path:
    repo = configured_repository(db_path)
else:
    if "demo_storage" not in st.session_state:
        st.session_state.demo_storage = TemporaryDirectory(prefix="gradeflow-demo-")
    repo = Repository(Path(st.session_state.demo_storage.name) / "demo.sqlite")
routes = [
    ("Dashboard", "dashboard", ":material/dashboard:", screens.dashboard),
    ("Create Examination", "exam", ":material/edit_document:", screens.examination),
    ("Bubble Sheet Generator", "print", ":material/print:", screens.generator),
    ("Grade Answer Sheets", "grade", ":material/document_scanner:", review_ui.upload),
    ("Grading Results", "results", ":material/fact_check:", review_ui.results),
    ("Examination Analytics", "analytics", ":material/monitoring:", screens.analytics),
    ("Processing Lab", "lab", ":material/science:", review_ui.lab),
]
pages = {}
for title, path, icon, view in routes:
    def render(view=view):
        view(repo)
    pages[path] = st.Page(render, title=title, url_path=path, icon=icon, default=path == "dashboard")
st.session_state["routes"] = pages
with st.sidebar:
    st.markdown("### ◉ Bubble Sheet Studio")
    st.caption("Digital Image Processing")
    if not db_path:
        st.caption("Demo session · Download results before closing or refreshing.")
navigation = st.navigation(list(pages.values()))
navigation.run()

