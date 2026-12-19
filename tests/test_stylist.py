from dataclasses import replace
from io import BytesIO

import numpy as np
import pytest
from PIL import Image
from pypdf import PdfReader

from src import report as reports
from src import stylist
from src.analysis import COLORS, Piece
from src.art import SHAPES
from src.report import report
from src.stylist import CATALOG, Filters, recommend, target

PHOTO = [Piece("Верх", "синий", "#232e50", 0.3), Piece("Брюки", "бежевый", "#aa8866", 0.5)]


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr(stylist, "embed", lambda texts: np.zeros((len(texts), 2)))
    monkeypatch.setattr(stylist, "vectors", lambda: np.zeros((len(CATALOG), 2)))


def test_catalog():
    assert len(set(CATALOG)) >= 132
    for g in "wm":
        assert sum(i.gender == g for i in CATALOG) >= 60
    assert all(i.shape in SHAPES and i.color in COLORS for i in CATALOG)
    assert len({(i.market, i.sku) for i in CATALOG}) == len(CATALOG)
    assert all(Filters().accepts(i) and i.sku in i.url for i in CATALOG)
    assert all(
        i.source.startswith("https://www.wildberries.ru/catalog/")
        for i in CATALOG
        if i.market == "Wildberries"
    )


@pytest.mark.parametrize("market", ["Ozon", "Wildberries"])
@pytest.mark.parametrize("gender", ["w", "m"])
@pytest.mark.parametrize("rating,count", [(4.8, 500), (4.9, 1000), (4.9, 3000)])
def test_market_filters_persist_on_edit(offline, market, gender, rating, count):
    filters = Filters(market, rating, count)
    initial = recommend(gender, PHOTO, filters=filters)
    updated = recommend(gender, PHOTO, "второй посветлее", initial, 1, filters)
    assert initial[0] == updated[0] and initial[2] == updated[2]
    for look in updated:
        assert look.items
        assert all(
            i.market == market and i.rating >= rating and i.count >= count for i in look.items
        )
        assert len({i.sku for i in look.items}) == len(look.items)


def test_no_lowering_quality():
    item = CATALOG[0]
    assert not Filters().accepts(replace(item, count=499))
    assert not Filters().accepts(replace(item, rating=4.7))
    assert (
        replace(item, rating=4.9, count=10000).quality
        > replace(item, rating=4.8, count=500).quality
    )
    with pytest.raises(ValueError):
        recommend("m", PHOTO, filters=Filters(count=9999999))


def test_invalid_product_links():
    with pytest.raises(ValueError):
        replace(CATALOG[0], url="https://www.ozon.ru/product/123456789/")
    with pytest.raises(ValueError):
        replace(CATALOG[0], photo="https://example.org/not-a-product.png")


def test_feedback_labels():
    assert (
        replace(next(i for i in CATALOG if i.market == "Ozon"), count=501).feedback == "501 отзыв"
    )
    assert (
        replace(next(i for i in CATALOG if i.market == "Wildberries"), count=1012).feedback
        == "1 012 оценок"
    )


@pytest.mark.parametrize("gender", ["w", "m"])
def test_outfits(offline, gender):
    looks = recommend(gender, PHOTO)
    assert len({l.items for l in looks}) == 3
    assert all(i.gender == gender for l in looks for i in l.items)
    for look in looks:
        slots = {i.slot for i in look.items}
        assert {"top", "bottom"} <= slots or "dress" in slots
        assert {"shoe", "extra"} <= slots


def test_constraints(offline):
    looks = recommend("w", PHOTO, "без юбок и каблуков, не хочу платья, не использовать чёрный")
    for l in looks:
        assert all(
            i.shape not in ("skirt", "heel", "dress", "sundress") and i.color != "чёрный"
            for i in l.items
        )


def test_exclude_genitive_plural_shoes(offline):
    looks = recommend("w", PHOTO, "На вечер без туфель, без кед и лоферов")
    for look in looks:
        assert [i.shape for i in look.items if i.slot == "shoe"] == ["boot"]


def test_targeted(offline):
    first = recommend("w", PHOTO)
    updated = recommend(
        "w", PHOTO, "второй вариант без платьев, хочу джинсы", first, target("измени второй")
    )
    assert first[0] == updated[0] and first[2] == updated[2]
    assert any(i.shape == "jeans" for i in updated[1].items)
    assert target("сделай все теплее") is None


def test_no_results(offline):
    with pytest.raises(ValueError, match="исключений"):
        recommend("m", PHOTO, "без брюк и шорт")


def test_missing(offline):
    result = recommend("m", PHOTO, "на лето хочу сандалии")
    assert "сандалии" in result[0].tips[0]
    assert any(i.slot == "shoe" for i in result[0].items)


def test_missing_shoe_alternative(offline):
    results = recommend("w", PHOTO, "прогулка в кроссовках", filters=Filters("Wildberries"))
    assert any(i.shape == "sneaker" for i in results[0].items)
    assert "кроссовки" in results[0].tips[0]


def test_do_not_suggest_excluded_alternative(offline):
    results = recommend("m", PHOTO, "сапоги без ботинок")
    assert all(i.shape != "boot" for l in results for i in l.items)


def test_cold_weather(offline):
    for l in recommend("m", PHOTO, "прохладная погода, без пиджака"):
        assert any(i.slot == "layer" for i in l.items)
        assert all(i.shape != "blazer" for i in l.items)


def test_pdf(offline):
    looks = recommend("w", PHOTO)
    document = PdfReader(BytesIO(report(PHOTO, looks)))
    assert len(document.pages) == 3
    for page, title, look in zip(document.pages, stylist.TITLES, looks):
        assert title in page.extract_text()
        assert len(page.images) == 1
        assert [node.get_object()["/A"]["/URI"] for node in page["/Annots"]] == [
            i.url for i in look.items
        ]
        assert all(i.sku in page.extract_text() for i in look.items)


def test_shopping_report(offline, monkeypatch):
    looks = recommend("m", PHOTO)
    product = looks[0].items[0]
    source = BytesIO()
    Image.new("RGB", (800, 900), "blue").save(source, "PNG")

    def fetch(url, timeout):
        if url == product.photo:
            return BytesIO(source.getvalue())
        raise TimeoutError

    monkeypatch.setattr(reports, "urlopen", fetch)
    reports._download.cache_clear()
    try:
        pdf = PdfReader(BytesIO(reports.shopping_report(PHOTO, looks)))
        thumb = pdf.pages[0].images[0].image
        assert thumb.width <= 204 and thumb.height <= 270
        for page, look in zip(pdf.pages, looks):
            assert len(page.images) == 1
            assert ("Схема комплекта" in page.extract_text()) == (product not in look.items)
            assert len(page["/Annots"]) == len(look.items)
    finally:
        reports._download.cache_clear()


@pytest.mark.parametrize("gender", ["w", "m"])
@pytest.mark.parametrize("style", stylist.STYLES)
def test_style(offline, gender, style):
    looks = recommend(gender, PHOTO, style)
    assert len({look.items for look in looks}) == 3
    for look in looks:
        assert look.style == style
        assert all(i.shape in stylist.STYLES[style].shapes.split() for i in look.items)
        assert any(i.slot == "shoe" for i in look.items)
        if style == stylist.OLD:
            assert all(i.color not in stylist.ACCENTS for i in look.items)


@pytest.mark.integration
@pytest.mark.parametrize("gender", ["w", "m"])
def test_sport_request(gender):
    looks = recommend(gender, PHOTO, "хочу выглядеть более спортивно")
    for look in looks:
        assert look.style == stylist.SPORT
        assert all(
            i.shape
            in {
                "tee",
                "hoodie",
                "tank",
                "joggers",
                "leggings",
                "shorts",
                "cargo",
                "sneaker",
                "backpack",
                "tote",
            }
            for i in look.items
        )
        assert any(i.shape == "sneaker" for i in look.items)
    assert any(i.name.startswith("Кроссовки") for i in looks[0].items)
    assert any(i.shape == "joggers" for i in looks[0].items)


def test_switch_style(offline):
    initial = recommend("w", PHOTO, "old money")
    updated = recommend("w", PHOTO, "old money\nвторой спортивнее без шорт", initial, 1)
    assert [l.style for l in updated] == [stylist.OLD, stylist.SPORT, stylist.OLD]
    assert not any(i.shape == "shorts" for i in updated[1].items)
    assert initial[0] == updated[0] and initial[2] == updated[2]


def test_incompatible_pairs():
    def item(shape):
        return next(i for i in CATALOG if i.shape == shape)

    for a, b in [
        ("hoodie", "blazer"),
        ("cargo", "heel"),
        ("shorts", "coat"),
        ("joggers", "loafer"),
    ]:
        assert stylist.compatibility((item(a), item(b))) is None


def test_sports_fallback(offline):
    looks = recommend("w", PHOTO, "спорт", filters=Filters("Wildberries"))
    assert all(i.market == "Wildberries" for look in looks for i in look.items)
    assert all("джинсы" in " ".join(look.tips) for look in looks)
    with pytest.raises(ValueError):
        recommend("w", PHOTO, "спорт на тренировку", filters=Filters("Wildberries"))


@pytest.mark.parametrize(
    "name,shape,style",
    [
        ("Верх", "tee", "спорт"),
        ("Брюки", "pants", "олд мани"),
        ("Верх", "blazer", "деловой"),
        ("Обувь", "sneaker", "спорт"),
        ("Сумка", "bag", "минимализм"),
        ("Платье", "dress", "деловой"),
    ],
)
def test_keep_item(offline, name, shape, style):
    own = stylist.Owned(Piece(name, "белый", "#ffffff"), shape)
    looks = recommend("w", PHOTO, style, owned=own)
    for look in looks:
        assert own in look.items
        assert sum(i.slot == own.slot for i in look.items) == 1
        assert stylist.compatibility(look.items) is not None
    pdf = PdfReader(BytesIO(report(PHOTO, looks)))
    for page, look in zip(pdf.pages, looks):
        assert "Ваша вещь" in page.extract_text()
        assert len(page["/Annots"]) == len(look.items) - 1


def test_owned_conflict(offline):
    own = stylist.Owned(PHOTO[0], "shirt")
    with pytest.raises(ValueError, match="с фото"):
        recommend("m", PHOTO, "Спортивный", owned=own)
    with pytest.raises(ValueError, match="с фото"):
        recommend("m", PHOTO, "без рубашки", owned=own)


@pytest.mark.parametrize("gender", ["w", "m"])
def test_swap_only_one(offline, gender):
    own = stylist.Owned(PHOTO[0], "tee")
    looks = recommend(gender, PHOTO, "спорт", owned=own)
    old = next(i for i in looks[0].items if i.slot == "bottom")
    updated = recommend(gender, PHOTO, "спорт", looks, 0, owned=own, swap=old)
    assert looks[1:] == updated[1:]
    assert set(looks[0].items) - set(updated[0].items) == {old}
    assert [i.slot for i in looks[0].items] == [i.slot for i in updated[0].items]
    assert own in updated[0].items


def test_palette_uses_pixels():
    white = next(i for i in CATALOG if i.color == "белый")
    near = Piece("Верх", "белый", "#fafafa")
    off = Piece("Верх", "белый", "#dedede")
    assert stylist.palette_score(white, [near], 0) > stylist.palette_score(white, [off], 0)


@pytest.mark.parametrize("gender", ["w", "m"])
def test_capsule(offline, gender):
    normal = recommend(gender, PHOTO, "спорт")
    capsule = recommend(gender, PHOTO, "спорт", filters=Filters(capsule=True))
    assert len({i for look in capsule for i in look.items}) < len(
        {i for look in normal for i in look.items}
    )
    assert len({look.items for look in capsule}) == 3
