"""Yandex Market search and separate, quota-aware product verification."""

import argparse
import json
import os
import re
from dataclasses import asdict, dataclass, replace
from http.client import HTTPException
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .analysis import embed
from .stylist import CATALOG, ROOT, Filters, kind, normalize, yandex_card, yandex_photo

MARKET = "Яндекс Маркет"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # Do not forward the API token.


def request_data(method, payload, token=None):
    token = token or os.environ.get("BHAPI_TOKEN")
    if not token or not token.isascii() or not token.isprintable():
        raise ValueError("Для импорта нужен BHAPI_TOKEN с доступом к Яндекс Маркету.")
    request = Request(
        "https://bhapi.ru/yamarket/api/v1/" + method,
        data=json.dumps(payload).encode(),
        headers={"X-API-Token": token, "Content-Type": "application/json"},
    )
    with build_opener(NoRedirect).open(request, timeout=180) as response:
        result = json.loads(response.read(4_000_001))
    if (
        not isinstance(result, dict)
        or result.get("status") != "ok"
        or not isinstance(result.get("data"), dict)
    ):
        raise ValueError("Не удалось получить данные BHAPI.")
    return result["data"]


@dataclass(frozen=True)
class Listing:
    sku: str
    url: str
    title: str
    photo: str
    rating: float | None
    price: str


def search_phrase(template):
    # Only controlled catalog attributes leave the app.
    name = kind(template)
    if name.endswith(("ы", "и")):
        ending, gender = "ые", "ие"
    elif name.endswith("а"):
        ending, gender = "ая", "ая"
    elif name.endswith("е") or name == "Пальто":
        ending, gender = "ое", "ое"
    else:
        ending, gender = "ый", "ой"
    color = template.color
    if color == "синий":
        color = "син" + {"ые": "ие", "ая": "яя", "ое": "ее", "ый": "ий"}[ending]
    else:
        color = color[:-2] + ending if ending != "ый" else color
    return f"{name} {('мужск' if template.gender == 'm' else 'женск') + gender} {color}"


def search(query, token=None):
    rows = request_data("search", {"query": query, "sort": "popular", "page": 1}, token=token)[
        "items"
    ]
    if not isinstance(rows, list):
        raise TypeError("Нет списка товаров.")
    offers = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        sku, url = row.get("item_id"), row.get("product_url")
        if not isinstance(sku, str) or not isinstance(url, str) or not yandex_card(url, sku):
            continue
        title = row.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        rating = row.get("rating")
        if type(rating) not in (int, float) or not 0 < rating <= 5:
            continue
        price = row.get("price")
        label = ""
        if row.get("currency") == "RUB" and type(price) in (float, int) and 0 < price < 10**9:
            label = f"{price:,.0f} ₽".replace(",", " ")
            if row.get("price_type") == "yandex_pay":
                label += " с Яндекс Пэй"
        photo = row.get("image_url")
        offers.setdefault(
            sku,
            Listing(
                sku, url, title.strip()[:160], photo if yandex_photo(photo) else "", rating, label
            ),
        )
    return tuple(offers.values())


def relevant_title(title, template):
    text = normalize(title)
    wrong = "женск" if template.gender == "m" else "мужск"
    if re.search(r"\b(детск|мальчик|девочк|подростк|кукол)", text):
        return False
    if wrong in text and "унисекс" not in text:
        return False
    roots = {
        "wide": "брюк|палаццо",
        "cargo": "карго",
        "boot": "ботин|челси",
        "tote": "шоппер|шопер",
        "leggings": "легин|лосин",
        "blazer": "пиджак|жакет",
        "knit": "джемпер|свитер",
        "belt": "ремн|ремен",
        "heel": "туфл",
        "sundress": "сарафан|платье",
    }
    root = roots.get(template.shape, normalize(kind(template)).rstrip("аиы"))
    return bool(re.search(r"\b(?:" + root + r")", text))


def rank_offers(offers, template, prompt, filters):
    eligible = [
        o
        for o in offers
        if o.rating >= max(4.8, filters.rating) and relevant_title(o.title, template)
    ]
    if not eligible:
        return []
    query = search_phrase(template) + ". " + prompt
    vectors = embed([query] + [o.title for o in eligible])
    similarity = vectors[1:] @ vectors[0]
    stem = normalize(template.color)[:-2]

    def score(pair):
        offer, semantic = pair
        return (
            float(semantic) + 0.25 * (stem in normalize(offer.title)) + 0.2 * (offer.rating - 4.8)
        )

    return [o for o, _ in sorted(zip(eligible, similarity), key=score, reverse=True)]


def verified(detail, sku, template, filters):
    if not isinstance(detail, dict) or detail.get("item_id") != sku:
        return None
    images = detail.get("main_imgs")
    reviews = detail.get("review_info")
    title = detail.get("title")
    if (
        not isinstance(images, list)
        or not images
        or not isinstance(reviews, dict)
        or not isinstance(title, str)
        or not title.strip()
    ):
        return None
    rating, count = reviews.get("rating_star"), reviews.get("review_count")
    if type(rating) not in (int, float) or type(count) is not int:
        return None
    try:
        item = replace(
            template,
            market=MARKET,
            sku=sku,
            source="",
            name=" ".join(title.split())[:100],
            url=detail["product_url"],
            photo=images[0],
            rating=rating,
            count=count,
            notes="Проверьте размер и посадку по таблице продавца",
        )
    except (ValueError, TypeError, KeyError):
        return None
    return item if filters.accepts(item) else None


def candidates(query, template, limit):
    rows = request_data("search", {"query": query, "sort": "popular", "page": 1})["items"]
    seen = {i.sku for i in CATALOG if i.market == MARKET}
    for row in rows:
        sku, url = row.get("item_id"), row.get("product_url")
        if (
            not isinstance(sku, str)
            or not isinstance(url, str)
            or sku in seen
            or not yandex_card(url, sku)
        ):
            continue
        if row.get("rating") is not None and row["rating"] < 4.8:
            continue
        if not limit:
            break
        seen.add(sku)
        limit -= 1
        detail = request_data("item/detail-by-url", {"url": url})
        item = verified(detail, sku, template, Filters())
        if item:
            yield item


def main():
    parser = argparse.ArgumentParser(description="Скачать кандидатов для ручной проверки.")
    parser.add_argument("query", help="Поисковый запрос")
    parser.add_argument(
        "--like", required=True, help="Артикул образца для заполнения признаков одежды"
    )
    parser.add_argument(
        "--limit", type=int, choices=range(1, 11), default=3, help="Максимум запросов карточек"
    )
    args = parser.parse_args()
    matches = [i for i in CATALOG if i.sku == args.like]
    if len(matches) != 1:
        parser.error("Нужен артикул одного товара из каталога.")
    try:
        drafts = [asdict(i) for i in candidates(args.query, matches[0], args.limit)]
    except (HTTPException, OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    path = ROOT / ".local" / "market-drafts.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(drafts, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Загружено {len(drafts)}. Проверьте фото, название и все признаки образца в {path}.")


if __name__ == "__main__":
    main()
