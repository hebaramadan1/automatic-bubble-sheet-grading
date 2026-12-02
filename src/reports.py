from io import BytesIO
import textwrap

import pandas as pd
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.pdfgen import canvas


def spreadsheet_frame(records, csv=False):
    def literal(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    frame = pd.DataFrame(records)
    return frame.map(literal) if csv else frame


def csv_report(records):
    return spreadsheet_frame(records, csv=True).to_csv(index=False).encode("utf-8-sig")


def excel_report(records):
    stream = BytesIO()
    with pd.ExcelWriter(stream, engine="openpyxl") as writer:
        spreadsheet_frame(records).to_excel(writer, index=False, sheet_name="Results")
        sheet = writer.sheets["Results"]
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for index, column in enumerate(sheet.columns, 1):
            for cell in column:
                if cell.data_type == "f":
                    cell.data_type = "s"
            column[0].fill = PatternFill("solid", fgColor="13665A")
            column[0].font = Font(bold=True, color="FFFFFF")
            sheet.column_dimensions[get_column_letter(index)].width = min(
                48, max(12, max(len(str(cell.value)) for cell in column) + 3))
    return stream.getvalue()


def student_report(exam, name, student_id, summary, rows):
    stream = BytesIO()
    doc = canvas.Canvas(stream)
    doc.setTitle(f"Grading report - {exam.title}")
    y = 790

    def line(text, size=11):
        nonlocal y
        if y < 55:
            doc.showPage()
            y = 790
        doc.setFont("Helvetica", size)
        doc.drawString(48, y, text)
        y -= 18

    line("Student grading report", 20)
    for text in (exam.title, exam.subject, f"Student: {name}    ID: {student_id}"):
        for part in textwrap.wrap(text, 85):
            line(part)
    line(f"Score: {summary['Score']:g} / {summary['Maximum']:g} ({summary['Percentage']:g}%)")
    for row in rows:
        observed = row["Detected"] or "—"
        suffix = " (reviewed)" if row["Reviewed"] else ""
        line(f"Q{row['Question']:02d}   {observed}   Key {row['Key']}   {row['Classification']}"
             f"   {row['Marks']:g} marks{suffix}")
    doc.save()
    return stream.getvalue()


def question_performance(details):
    frame = pd.DataFrame(row for group in details for row in group)
    ratios = frame.assign(Correct=frame.Classification.eq("Correct"),
                          Incorrect=frame.Classification.eq("Incorrect"))
    return ratios.groupby("Question")[["Correct", "Incorrect"]].mean().mul(100).round(2)


def score_distribution(records):
    percentages = pd.Series([row["Percentage"] for row in records])
    return pd.cut(percentages, [-0.01, 20, 40, 60, 80, 100],
                  labels=["0–20", ">20–40", ">40–60", ">60–80", ">80–100"]
                  ).value_counts(sort=False).rename("Sheets")
