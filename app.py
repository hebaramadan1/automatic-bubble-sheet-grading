import os

import streamlit as st

from src import screens, review_ui
from src.storage import Repository

st.set_page_config(page_title="Bubble Sheet Studio", page_icon="◉", layout="wide")

@st.cache_resource
def repository():
    return Repository(os.environ.get("BUBBLE_GRADER_DB"))

repo = repository()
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
navigation = st.navigation(list(pages.values()))
navigation.run()
