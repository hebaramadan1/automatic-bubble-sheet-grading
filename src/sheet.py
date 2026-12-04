from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from PIL import Image

from .model import CHOICES
from .printed_id import ID_X, ID_Y, SLOT_HEIGHT, print_pixels

WIDTH, HEIGHT = 1000, 1414
MARKERS = ((42, 42), (958, 42), (958, 1372), (42, 1372))
MARKER_SIZES = (48, 36, 36, 36)
RADIUS = 12
CODE_CENTERS = tuple((325 + i * 28, 1320) for i in range(13))
TEMPLATE_VERSION = 1
HANDWRITING_MARKS = ((916, 151), (936, 151))
ARABIC_NAME_MARK = (896, 151)
HANDWRITING_FIELDS = ((98, 169, 587, 208), (623, 169, 937, 208))


def signature(exam):
    number = (len(exam.key) << 3) | exam.choices
    return (1, 0, TEMPLATE_VERSION, *(int(bit) for bit in f"{number:010b}"))


def geometry(question_count, choices):
    columns = 1 if question_count <= 40 else 2
    rows = (question_count + columns - 1) // columns
    step = min(50, 990 / rows)
    return tuple(tuple((160 + (index // rows) * 450 + option * 49,
                        304 + (index % rows) * step) for option in range(choices))
                 for index in range(question_count))


def pdf_sheet(exam, printed_id="", student_name="", *, name_language="en"):
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4, invariant=1)
    pdf.setTitle(exam.title)
    pdf.translate(0, A4[1])
    pdf.scale(A4[0] / WIDTH, A4[1] / HEIGHT)

    def title(text, x, y, size, face="Helvetica"):
        pdf.setFont(face, min(size, size * 800 / max(800, stringWidth(text, face, size))))
        pdf.drawString(x, -y, text)

    title(exam.title, 95, 95, 32, "Helvetica-Bold")
    title(exam.subject, 95, 129, 21)
    if student_name and student_name.isascii():
        title("Student name", 95, 164, 15)
        pdf.setFont("Helvetica", min(17, 480 * 17 / max(480, stringWidth(student_name, "Helvetica", 17))))
        pdf.drawString(95, -187, student_name)
    elif printed_id:
        title("Student name ___________________________________", 95, 179, 17)
    if printed_id:
        title("Student ID", 620, 164, 15)
        digits = print_pixels(printed_id)
        pdf.drawImage(ImageReader(Image.fromarray(digits)), ID_X, -(ID_Y + SLOT_HEIGHT),
                      width=digits.shape[1], height=SLOT_HEIGHT)
    else:
        language = "Arabic" if name_language == "ar" else "English"
        title(f"Student name ({language})", 95, 159, 15)
        title("Student ID (0–9)", 620, 159, 15)
        for left, top, right, bottom in HANDWRITING_FIELDS:
            pdf.rect(left - 3, -bottom - 3, right - left + 6, bottom - top + 6, stroke=1)
        for x, y in HANDWRITING_MARKS:
            pdf.rect(x - 4, -y - 4, 8, 8, fill=1, stroke=0)
        if name_language == "ar":
            x, y = ARABIC_NAME_MARK
            pdf.rect(x - 4, -y - 4, 8, 8, fill=1, stroke=0)
    title("Fill one bubble completely per question. Erase changes fully.", 95, 219, 17)
    title("Keep the four corner squares visible and free of marks.", 95, 245, 15)

    for (x, y), size in zip(MARKERS, MARKER_SIZES):
        pdf.rect(x - size / 2, -y - size / 2, size, size, fill=1, stroke=0)

    for index, centers in enumerate(geometry(len(exam.key), exam.choices), 1):
        x, y = centers[0]
        if y == 304:
            for letter, (cx, _) in zip(CHOICES, centers):
                title(letter, cx - 5, y - 22, 15, "Helvetica-Bold")
        title(str(index), x - 47, y + 5, 13)
        for cx, cy in centers:
            pdf.circle(cx, -cy, RADIUS, fill=0, stroke=1)

    for bit, (x, y) in zip(signature(exam), CODE_CENTERS):
        pdf.rect(x - 6, -y - 6, 12, 12, fill=bit, stroke=1)
    title(f"Template v{TEMPLATE_VERSION}  |  {len(exam.key)} questions  |  {exam.choices} choices",
          95, 1366, 13)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()

