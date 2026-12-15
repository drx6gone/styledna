from io import BytesIO

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .analysis import COLORS
from .art import collage
from .stylist import ROOT, TITLES, observations


def report(pieces, looks):
    pdfmetrics.registerFont(TTFont("PT", str(ROOT / "assets/PTSans.ttf")))
    buf = BytesIO()
    doc = canvas.Canvas(buf, pagesize=A4)
    doc.setTitle("StyleDNA — персональный разбор")
    for n, look in enumerate(looks):

        def label(y, text, size=12, color="#292723", x=44):
            doc.setFillColor(HexColor(color))
            doc.setFont("PT", size)
            for line in simpleSplit(text, "PT", size, 545 - x):
                doc.drawString(x, y, line)
                y -= size + 4
            return y

        label(
            792,
            f"StyleDNA      /      ПЕРСОНАЛЬНЫЙ РАЗБОР                                        0{n + 1}     ИЗ     03",
            12,
            "#953b29",
        )
        label(744, TITLES[n], 27)
        label(709, "На фото  ·  " + "  /  ".join(f"{p.name} — {p.color}" for p in pieces), 11)
        label(655, observations(pieces), 12)
        doc.drawImage(ImageReader(BytesIO(collage(look))), 44, 355, 234, 247)
        y = 585
        for item in look.items:
            label(y, item.name, 13, x=302)
            doc.setFillColor(HexColor(COLORS[item.color]))
            doc.circle(307, y - 16, 5, fill=1, stroke=0)
            label(y - 20, item.color, 11, x=319)
            y -= 48
        y = label(319, look.reason, 14, "#953b29") - 10
        for item in look.items:
            y = label(y, item.name + "  /  " + item.notes.split(". ")[-1] + ".", 11) - 5
        for tip in look.tips:
            y = label(y, tip, 11, "#953b29")
        label(32, "StyleDNA      /      Цвета на экране могут отличаться от реальных оттенков.", 10)
        doc.showPage()
    doc.save()
    return buf.getvalue()
