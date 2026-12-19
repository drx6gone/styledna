import pytest
from streamlit.testing.v1 import AppTest

from src.stylist import ROOT


def start():
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()


def press(app, label):
    next(b for b in app.button if label in b.label).click().run()
    assert not app.exception


def test_start():
    app = start()
    assert not app.exception
    assert app.radio[0].options == ["Женский", "Мужской"]


def test_project_links():
    about = start().expander[0]
    links = " ".join(block.value for block in about.markdown)
    assert "(https://github.com/drx6gone/styledna)" in links
    assert "(https://github.com/drx6gone/styledna/actions)" in links


@pytest.mark.integration
def test_demo_and_undo():
    app = start()
    press(app, "Мужской образ")
    assert app.radio[0].value == "Мужской"
    app.selectbox(key="color0").select("голубой").run()
    app.radio(key="market").set_value("Ozon").run()
    app.text_area[0].input("без чёрного").run()
    press(app, "Подобрать три")
    initial = app.session_state["history"][-1][2]
    assert len(initial) == 3
    for n, look in enumerate(initial):
        app.radio(key="look_tab").set_value(f"Образ 0{n + 1}").run()
        cards = "".join(block.value for block in app.markdown if 'class="products"' in block.value)
        for item in look.items:
            assert item.market == "Ozon"
            assert item.url in cards and item.photo in cards and item.feedback in cards
    app.text_input[0].input("второй вариант с джинсами")
    press(app, "Обновить подборку")
    updated = app.session_state["history"][-1][2]
    assert app.radio(key="look_tab").value == "Образ 02"
    assert initial[0] == updated[0] and initial[2] == updated[2]
    assert all(i.color != "чёрный" for look in updated for i in look.items)
    press(app, "Отменить изменение")
    assert app.session_state["history"][-1][2] == initial
    press(app, "Вернуться к разбору")
    assert app.selectbox(key="color0").value == "голубой"
    assert app.radio(key="market").value == "Ozon"
    assert app.text_area[0].value == "без чёрного"
    assert not app.warning
    press(app, "Выбрать другое фото")
    assert "history" not in app.session_state


@pytest.mark.integration
def test_market_is_opt_in(monkeypatch):
    from src import market

    monkeypatch.delenv("BHAPI_TOKEN", raising=False)
    calls = []
    url = "https://market.yandex.ru/card/example/1234567890"
    photo = "https://avatars.mds.yandex.net/get-mpic/123/example/orig"

    def fetch(method, payload, token):
        assert token == "demo"
        calls.append(method)
        row = {"item_id": "1234567890", "product_url": url, "title": "Футболка базовая"}
        if method == "search":
            assert payload["query"].startswith("Футболка мужская")
            assert "прогулка" not in payload["query"]
            return {"items": [{**row, "image_url": photo, "rating": 4.9}]}
        assert payload == {"url": url}
        return {
            **row,
            "main_imgs": [photo],
            "review_info": {"rating_star": 4.91, "review_count": 691},
        }

    monkeypatch.setattr(market, "request_data", fetch)
    app = start()
    press(app, "Мужской образ")
    app.radio(key="style_choice").set_value("Спортивный").run()
    app.text_area[0].input("прогулка в футболке").run()
    press(app, "Подобрать три")
    app.toggle(key="use_market").set_value(True).run()
    app.text_input(key="market_key").input("demo").run()
    assert not calls
    press(app, "Найти предложения")
    assert calls == ["search"]
    press(app, "Проверить отзывы")
    assert calls == ["search", "item/detail-by-url"]
    assert next(b for b in app.button if "Добавить в образ" in b.label).disabled
    app.checkbox[0].check().run()
    press(app, "Добавить в образ")
    assert app.session_state["history"][-1][2][0].items[0].url == url
    press(app, "Отменить изменение")
    assert calls == ["search", "item/detail-by-url"]
    assert app.session_state["history"][-1][2][0].items[0].url != url
