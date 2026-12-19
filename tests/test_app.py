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
