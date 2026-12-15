from io import BytesIO

import numpy as np
import pytest
from pypdf import PdfReader

from src import stylist
from src.analysis import COLORS, Piece
from src.art import SHAPES
from src.report import report
from src.stylist import CATALOG, recommend, target

PHOTO = [Piece("Верх", "синий", "#232e50", 0.3), Piece("Брюки", "бежевый", "#aa8866", 0.5)]


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr(stylist, "embed", lambda texts: np.zeros((len(texts), 2)))
    monkeypatch.setattr(stylist, "vectors", lambda: np.zeros((len(CATALOG), 2)))


def test_catalog():
    assert len(set(CATALOG)) == 120
    for g in "wm":
        assert sum(i.gender == g for i in CATALOG) == 60
    assert all(i.shape in SHAPES and i.color in COLORS for i in CATALOG)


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
    results = recommend("w", PHOTO, "прогулка в кроссовках")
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
    document = PdfReader(BytesIO(report(PHOTO, recommend("w", PHOTO))))
    assert len(document.pages) == 3
    for page, title in zip(document.pages, stylist.TITLES):
        assert title in page.extract_text()
        assert len(page.images) == 1
