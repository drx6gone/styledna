from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from src.analysis import describe, dominant, embed, read_image, segment
from src.stylist import ROOT


def test_invalid_image():
    with pytest.raises(ValueError):
        read_image(b"invalid")
    with pytest.raises(ValueError, match="10"):
        read_image(bytes(10 * 1024**2 + 1))


def test_small_image():
    f = BytesIO()
    Image.new("RGB", (32, 32)).save(f, "PNG")
    with pytest.raises(ValueError, match="64"):
        read_image(f.getvalue())


def test_no_clothes():
    with pytest.raises(ValueError, match="одежду"):
        describe(Image.new("RGB", (100, 100)), np.zeros((100, 100)))


def test_dominant_and_segmentation():
    assert dominant(np.array([[255, 255, 255]] * 50 + [[0, 0, 0]])) == ("белый", "#ffffff")
    mask = np.full((100, 100), 6)
    mask[:40] = 4
    pieces, preview = describe(Image.new("RGB", (100, 100), "black"), mask)
    assert [i.name for i in pieces] == ["Верх", "Брюки"]
    assert preview.size == (100, 100)


@pytest.mark.integration
@pytest.mark.parametrize("filename", ["woman.png", "man.png"])
def test_real_segmenter(filename):
    pieces, _ = segment(read_image((ROOT / "assets" / filename).read_bytes()))
    assert {"Верх", "Брюки", "Обувь"} <= {p.name for p in pieces}


@pytest.mark.integration
def test_language_model():
    a, b, c = embed(["рубашка из белого хлопка", "белая хлопковая рубашка", "зимние сапоги"])
    assert a.shape == (312,)
    assert np.isclose(np.linalg.norm(a), 1)
    assert a @ b > a @ c
