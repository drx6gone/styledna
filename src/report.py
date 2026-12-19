from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from http.client import HTTPException
from io import BytesIO
from urllib.request import urlopen

from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .analysis import COLORS
from .art import collage
from .stylist import CATALOG_DATE, ROOT, TITLES, Owned, observations


@lru_cache(maxsize=128)
def _download(url):
    with urlopen(url, timeout=4) as response:
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("Слишком большой файл")
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as img:
            if img.width * img.height > 4_000_000:
                raise ValueError("Слишком большое фото")
            img.thumbnail((204, 270))
            thumb = BytesIO()
            img.convert("RGB").save(thumb, "JPEG", quality=86)
            return thumb.getvalue()


def _photo(item):
    if isinstance(item, Owned):
        return None
    try:
        return ImageReader(BytesIO(_download(item.photo)))
    except (OSError, HTTPException, ValueError, Image.DecompressionBombError):
        return None


def shopping_report(pieces, looks):
    # Called only by the download button. Never send the user's picture or text.
    items = list(dict.fromkeys(i for look in looks for i in look.items))
    with ThreadPoolExecutor(max_workers=6) as pool:
        photos = dict(zip(items, pool.map(_photo, items)))
    return report(pieces, looks, photos)


def report(pieces, looks, photos=None):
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
        label(744, look.style or TITLES[n], 27)
        label(709, "На фото  ·  " + "  /  ".join(f"{p.name} — {p.color}" for p in pieces), 11)
        label(655, observations(pieces), 12)
        y = label(606, look.reason, 13, "#953b29") - 8
        show_photos = photos and any(photos.get(item) for item in look.items)
        if not show_photos:
            doc.drawImage(ImageReader(BytesIO(collage(look))), 44, 265, 211, 222)
            label(244, "Схема комплекта", 10, x=92)
        for item in look.items:
            x = 124 if show_photos else 274
            if show_photos and photos.get(item):
                doc.drawImage(photos[item], 44, y - 63, 62, 81, preserveAspectRatio=True)
            label(y, item.name[:36] + ("…" if len(item.name) > 36 else ""), 12, x=x)
            doc.setFillColor(HexColor(COLORS[item.color]))
            doc.circle(x + 4, y - 15, 4, fill=1, stroke=0)
            if isinstance(item, Owned):
                label(y - 19, item.color, 10, x=x + 15)
                label(y - 36, "Ваша вещь с фото · уже есть", 11, "#315d4a", x=x)
                y -= 91
                continue
            label(
                y - 19, f"{item.color}  /  {item.rating:.1f} из 5  /  {item.feedback}", 10, x=x + 15
            )
            label(y - 36, f"Открыть на {item.market}  ·  арт. {item.sku}", 11, "#953b29", x=x)
            if show_photos:
                label(y - 52, item.notes.split(". ")[-1] + ".", 10, x=x)
            doc.linkURL(item.url, (44 if show_photos else x, y - 65, 546, y + 15), relative=0)
            y -= 91
        for tip in look.tips:
            if y > 62:
                y = label(y, tip[:140], 10, "#953b29")
        label(
            32,
            f"Подборка от {CATALOG_DATE}. Цену, размеры и актуальные оценки смотрите по ссылкам на товары.",
            10,
        )
        doc.showPage()
    doc.save()
    return buf.getvalue()
