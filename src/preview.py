from html import escape

from .model import CHOICES
from .sheet import CODE_CENTERS, HEIGHT, MARKERS, MARKER_SIZES, RADIUS, WIDTH, geometry, signature


def preview_svg(exam):
    items = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}">',
             f'<rect width="{WIDTH}" height="{HEIGHT}" fill="white"/>']

    def text(value, x, y, size):
        items.append(f'<text x="{x}" y="{y}" font-size="{size}" font-family="sans-serif">'
                     f'{escape(value)}</text>')

    def square(x, y, size, fill):
        items.append(f'<rect x="{x-size/2}" y="{y-size/2}" width="{size}" height="{size}" '
                     f'fill="{fill}" stroke="black"/>')

    text(exam.title, 95, 95, min(32, 1400 / len(exam.title)))
    text(exam.subject, 95, 129, 21)
    text("Student name ___________________________________", 95, 179, 17)
    text("Student ID ___________________", 620, 179, 17)
    text("Fill one bubble completely per question. Erase changes fully.", 95, 219, 17)
    text("Keep the four corner squares visible and free of marks.", 95, 245, 15)
    for center, size in zip(MARKERS, MARKER_SIZES):
        square(*center, size, "black")
    for index, centers in enumerate(geometry(len(exam.key), exam.choices), 1):
        x, y = centers[0]
        text(str(index), x - 47, y + 5, 13)
        for letter, (cx, cy) in zip(CHOICES, centers):
            if y == 304:
                text(letter, cx - 5, cy - 22, 15)
            items.append(f'<circle cx="{cx}" cy="{cy}" r="{RADIUS}" fill="none" stroke="black"/>')
    for bit, center in zip(signature(exam), CODE_CENTERS):
        square(*center, 12, "black" if bit else "white")
    text(f"Template v1 | {len(exam.key)} questions | {exam.choices} choices", 95, 1366, 13)
    return "".join([*items, "</svg>"])
