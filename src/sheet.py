from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from .model import CHOICES

WIDTH, HEIGHT = 1000, 1414
MARKERS = ((42, 42), (958, 42), (958, 1372), (42, 1372))
MARKER_SIZES = (48, 36, 36, 36)
RADIUS = 12
CODE_CENTERS = tuple((325 + i * 28, 1320) for i in range(13))
TEMPLATE_VERSION = 1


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


def pdf_sheet(exam):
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
    title("Student name ___________________________________", 95, 179, 17)
    title("Student ID ___________________", 620, 179, 17)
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
