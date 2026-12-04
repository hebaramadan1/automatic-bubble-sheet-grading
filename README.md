# Automatic Bubble Sheet Grading System

Bubble Sheet Studio is a local Streamlit application for grading multiple-choice examinations. It uses classical OpenCV image processing and optical mark recognition. The application supports 1–80 questions, 2–6 choices, and uniform marks per question. The initial configuration has 20 questions, four choices, and one mark per question.

## Run locally

Install Python 3.11 or later. Open a terminal in this directory.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m streamlit run app.py
```

On Linux or macOS, substitute `.venv/bin/python` for `.venv\Scripts\python`. Open `http://127.0.0.1:8501` if the browser does not open. Installation downloads dependencies. The demo isolates each browser session. Download results before closing or refreshing. To persist data in an access-controlled local installation, set `BUBBLE_GRADER_DB` to a local SQLite path before starting Streamlit.

## Demonstrate the project

1. Create **Image Processing Quiz** with subject **Digital Image Processing**. Keep the defaults and set the key to **A, B, C, D** repeated five times.
2. Open **Bubble Sheet Generator** to preview and download the A4 template.
3. Upload the bundled `assets/demo/aligned.png` in **Grade Answer Sheets**. The sample contains a wrong answer, an unanswered question, a double mark, and a partial mark. Use `perspective.png` in the same folder to demonstrate perspective correction.
4. In **Grading Results**, inspect the annotation and review question 5. Choose **A** to award the mark, or **Unanswered** to leave it blank. Enter a sample name or ID, then finalize the grade.
5. Open **Examination Analytics** to inspect the score and question performance. Open **Processing Lab** with the same image to step through the pipeline.

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
.venv\Scripts\python -m scripts.generate_test_samples
```

The generator creates the source PDF, all ten test images, ground truth, and per-case evaluation. The reproducibility outputs under `data/samples/` and local databases are ignored by Git.

## Submission documentation

- [Project proposal](docs/proposal.md)
- [Requirements](docs/requirements.md)
- [System design](docs/design.md)
- [Image processing methodology](docs/methodology.md)
- [Testing report](docs/testing.md)
- [User manual](docs/user-manual.md)
- [Final academic report](docs/final-report.md)

