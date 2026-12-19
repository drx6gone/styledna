"""Fetch Yandex Market drafts for editorial review outside the Streamlit process."""

import argparse
import json
import os
from dataclasses import asdict, replace
from http.client import HTTPException
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .stylist import CATALOG, ROOT, Filters, yandex_card

MARKET = "Яндекс Маркет"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # Do not forward the API token.


def request_data(method, payload):
    token = os.environ.get("BHAPI_TOKEN")
    if not token:
        raise ValueError("Для импорта нужен BHAPI_TOKEN с доступом к Яндекс Маркету.")
    request = Request(
        "https://bhapi.ru/yamarket/api/v1/" + method,
        data=json.dumps(payload).encode(),
        headers={"X-API-Token": token, "Content-Type": "application/json"},
    )
    with build_opener(NoRedirect).open(request, timeout=180) as response:
        result = json.loads(response.read(4_000_001))
    if result.get("status") != "ok" or not isinstance(result.get("data"), dict):
        raise ValueError("Не удалось получить данные BHAPI.")
    return result["data"]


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
        reviews = detail.get("review_info") or {}
        rating, count = reviews.get("rating_star"), reviews.get("review_count")
        images = detail.get("main_imgs") or []
        if detail.get("item_id") != sku or not images or not detail.get("title"):
            continue
        if type(rating) not in (int, float) or type(count) is not int:
            continue
        try:
            item = replace(
                template,
                market=MARKET,
                sku=sku,
                source="",
                name=detail["title"],
                url=detail["product_url"],
                photo=images[0],
                rating=rating,
                count=count,
            )
        except (ValueError, TypeError, KeyError):
            continue
        if Filters().accepts(item):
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
