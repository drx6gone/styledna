import pytest

from src import market
from src.stylist import CATALOG, Filters

SKU = "1234567890"
URL = f"https://market.yandex.ru/card/example/{SKU}?do-waremd5=offer"
PHOTO = "https://avatars.mds.yandex.net/get-mpic/123/example/orig"


def test_requires_token(monkeypatch):
    monkeypatch.delenv("BHAPI_TOKEN", raising=False)
    with pytest.raises(ValueError, match="BHAPI_TOKEN"):
        list(market.candidates("рубашка", CATALOG[0], 1))


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"review_info": {"rating_star": 4.9, "rating_count": 5000, "review_count": 499}},
        {"review_info": {"rating_star": 4.7, "review_count": 501}},
        {"review_info": {"rating_star": 4.9, "review_count": None}},
        {"main_imgs": ["https://example.org/bad.jpg"]},
        {"product_url": "https://market.yandex.ru.example.org/card/example/1234567890"},
        {"item_id": "4567890123"},
    ],
)
def test_review_drafts(monkeypatch, changes):
    requests = []

    def fake(method, payload):
        requests.append((method, payload))
        if method == "search":
            row = {"item_id": SKU, "product_url": URL, "rating": 4.9}
            return {
                "items": [
                    dict(row, product_url="https://example.org"),
                    row,
                    row,
                    {"item_id": "9876543210", "product_url": URL.replace(SKU, "9876543210")},
                ]
            }
        return {
            "item_id": SKU,
            "product_url": URL,
            "main_imgs": [PHOTO],
            "title": "Рубашка",
            "review_info": {"rating_star": 4.9, "review_count": 501},
            **changes,
        }

    monkeypatch.setattr(market, "request_data", fake)
    items = list(market.candidates("рубашка", CATALOG[0], 1))
    assert requests == [
        ("search", {"query": "рубашка", "sort": "popular", "page": 1}),
        ("item/detail-by-url", {"url": URL}),
    ]
    if changes:
        assert items == []
    else:
        (item,) = items
        assert item.market == "Яндекс Маркет" and item.shape == CATALOG[0].shape
        assert item.feedback == "501 отзыв" and Filters().accepts(item)
        assert not Filters("Ozon").accepts(item)


def test_market_search(monkeypatch):
    item = next(i for i in CATALOG if i.gender == "m" and i.shape == "tee" and i.color == "чёрный")
    phrase = market.search_phrase(item)
    assert phrase == "Футболка мужская чёрная"
    row = {
        "item_id": SKU,
        "product_url": URL,
        "image_url": PHOTO,
        "title": "Футболка чёрная",
        "price": 850.0,
        "currency": "RUB",
        "price_type": "yandex_pay",
        "rating": 4.8,
    }

    def fetch(method, payload, token):
        assert method == "search" and payload["query"] == phrase and token == "demo"
        return {"items": [row, row, None, dict(row, product_url="https://invalid.invalid/")]}

    monkeypatch.setattr(market, "request_data", fetch)
    (offer,) = market.search(phrase, "demo")
    assert offer.price == "850 ₽ с Яндекс Пэй"
    assert market.rank_offers([offer], item, "спорт", Filters(rating=4.9)) == []
    assert not market.relevant_title("Футболка детская", item)
    assert not market.relevant_title("Футболка женская", item)
    assert not market.relevant_title("Ремень", item)
    assert market.relevant_title("Футболка для мужчин", item)
