"""StyleDNA · Streamlit entry point."""

from base64 import b64encode
from functools import partial
from html import escape

import streamlit as st

from src.analysis import COLORS, LABELS, Piece, read_image, segment
from src.report import shopping_report
from src.stylist import (
    CATALOG_DATE,
    MARKETS,
    ROOT,
    STYLES,
    Filters,
    observations,
    recommend,
    target,
)

st.set_page_config(page_title="StyleDNA · Персональный стилист", page_icon="✳", layout="wide")
state = st.session_state
ASSETS = ROOT / "assets"


@st.cache_data
def stylesheet():
    css = (ASSETS / "style.css").read_text(encoding="utf-8")
    return css.replace("FONTDATA", b64encode((ASSETS / "PTSans.ttf").read_bytes()).decode())


def html(content):
    st.markdown(content, unsafe_allow_html=True)


def header(step):
    html("<style>" + stylesheet() + "</style>")
    steps = "".join(
        f'<span class="{"active" if step == i else ""}">0{i} &nbsp; {title}</span>'
        for i, title in enumerate(["Фото", "Разбор", "Образы"], 1)
    )
    html(
        f'<div class="mast"><div class="brand">Style<i>DNA</i></div><div class="steps">{steps}</div></div>'
    )


def reset():
    state.clear()


def analyze(raw, gender):
    try:
        with st.spinner("Разбираем образ. При первом запуске загрузим модель…"):
            pieces, preview = segment(read_image(raw))
    except ValueError as exc:
        st.error(str(exc))
        return
    except (OSError, RuntimeError, ImportError):
        st.error(
            "Модель анализа фото недоступна. Проверьте подключение к Hugging Face и попробуйте снова."
        )
        return
    state.update(preview=preview, detected=pieces, gender=gender, step=2)
    st.rerun()


def landing():
    left, right = st.columns([0.97, 1.22], gap="large")
    with left, st.container(key="start"):
        html("""<div class="kicker">Персональный стилист</div>
        <div class="headline">Ваш стиль,<br><i>ваши правила</i></div>
        <div class="intro">Загрузите фото в полный рост. Соберём три образа из товаров Ozon и Wildberries с высоким рейтингом.</div>""")
        gender = st.radio("Гардероб", ["Женский", "Мужской"], horizontal=True)
        photo = st.file_uploader(
            "Фото в полный рост", type=["jpg", "jpeg", "png", "webp"], label_visibility="collapsed"
        )
        html(
            '<div class="muted">JPG, PNG или WebP &nbsp;·&nbsp; до 10 МБ<br>Фото обрабатывается в памяти сервера в рамках сеанса.</div>'
        )
        if photo and st.button("Разобрать мой образ  →", type="primary", width="stretch"):
            analyze(photo.getvalue(), "w" if gender == "Женский" else "m")
    with right, st.container(key="examples"):
        html('<div class="fine">Попробуйте на примере</div>')
        for col, (name, code, title) in zip(
            st.columns(2), [("woman", "w", "Женский образ"), ("man", "m", "Мужской образ")]
        ):
            with col:
                file = ASSETS / f"{name}.png"
                st.image(str(file), width="stretch")
                if st.button(title + "  ↗", width="stretch"):
                    analyze(file.read_bytes(), code)
    with st.expander("Как работает StyleDNA"):
        st.write(
            "SegFormer выделяет одежду на фотографии. RuBERT сравнивает пожелания с описаниями вещей из подборки Ozon и Wildberries. Уточните результат и скачайте PDF со ссылками на товары."
        )
        st.caption(
            "Примеры созданы с помощью ИИ. Фото пользователя остаётся в сеансе StyleDNA. Фотографии товаров загружаются с сайтов площадок."
        )
        st.markdown(
            "[Исходный код](https://github.com/drx6gone/styledna) · "
            "[Тесты и публикация](https://github.com/drx6gone/styledna/actions)"
        )


def generate(pieces, prompts, previous=None, focus=None):
    select = partial(recommend, state.gender, pieces, filters=state.filters)
    try:
        with st.spinner("Сравниваем пожелания с вещами в каталоге…"):
            if focus is not None:
                return select(prompts[focus], previous, focus)
            if len(set(prompts)) == 1:
                return select(prompts[0])
            return tuple(select(prompts[n])[n] for n in range(3))
    except ValueError as exc:
        st.warning(str(exc))
    except (RuntimeError, OSError, ImportError):
        st.error("Не удалось загрузить модель RuBERT. Проверьте соединение и повторите попытку.")
    return None


def review():
    left, right = st.columns([0.78, 1.22], gap="large")
    with left:
        st.image(state.preview, width="stretch")
        st.caption("Контуры отмечают распознанные области. Тени и освещение могут менять оттенки.")
        st.button("Выбрать другое фото", on_click=reset)
    with right:
        html(
            '<div class="kicker">Разбор фотографии</div><div class="sub">Детали <i>образа</i></div>'
        )
        st.caption("Уточните тип вещи и цвет, если модель ошиблась. Лишнее можно пропустить.")
        pieces = []
        for i, p in enumerate(state.detected):
            saved_name, saved_color = (
                state.confirmed[i] if "confirmed" in state else (p.name, p.color)
            )
            col, swatch, shade = st.columns([0.48, 0.06, 0.46], vertical_alignment="center")
            names = list(LABELS.values()) + ["Пропустить"]
            name = col.selectbox(
                "Вещь " + str(i + 1),
                names,
                index=names.index(saved_name),
                key=f"item{i}",
                label_visibility="collapsed",
            )
            color = shade.selectbox(
                "Цвет " + str(i + 1),
                list(COLORS),
                index=list(COLORS).index(saved_color),
                key=f"color{i}",
                label_visibility="collapsed",
            )
            if name != "Пропустить":
                piece = Piece(name, color, p.shade if color == p.color else COLORS[color], p.height)
                pieces.append(piece)
                with swatch:
                    html(f'<span class="swatch" style="background:{piece.shade}"></span>')
        if pieces:
            html(f'<div class="note">{observations(pieces)}</div>')
        else:
            st.warning("Оставьте хотя бы одну вещь для подбора.")
        gender = st.radio(
            "Гардероб",
            ["Женский", "Мужской"],
            index=0 if state.gender == "w" else 1,
            horizontal=True,
            key="review_gender",
        )
        state.gender = "w" if gender == "Женский" else "m"
        style = st.radio("Стиль", ["По фото", *STYLES], horizontal=True, key="style_choice")
        st.caption(
            STYLES[style].hint + "."
            if style in STYLES
            else "Можно выбрать направление или описать свой стиль в пожеланиях."
        )
        goals = st.multiselect(
            "Что хотите подчеркнуть?",
            [
                "Талию",
                "Линию плеч",
                "Визуально удлинить ноги",
                "Добавить объём в бёдрах",
                "Свободная посадка",
            ],
            placeholder="Необязательно",
            key="goals",
        )
        request = st.text_area(
            "Пожелания",
            placeholder="Например, для ужина на прохладной террасе, светлые тона, без каблуков",
            max_chars=400,
            height=90,
            key="request",
        )
        saved = state.get("filters", Filters())
        with st.expander("Где искать вещи и как отбирать товары"):
            markets = [Filters().market, *MARKETS]
            market = st.radio(
                "Магазин", markets, index=markets.index(saved.market), horizontal=True, key="market"
            )
            a, b = st.columns(2)
            ratings = [4.8, 4.9]
            counts = [500, 1000, 3000]
            rating = a.selectbox("Рейтинг от", ratings, index=ratings.index(saved.rating))
            count = b.selectbox("Отзывов или оценок от", counts, index=counts.index(saved.count))
            st.caption(
                "Для Wildberries учитываем число оценок, для остальных магазинов — отзывов. Они могут объединять разные варианты товара."
            )
        if st.button(
            "Подобрать три образа  →", type="primary", width="stretch", disabled=not pieces
        ):
            prompt = ", ".join(
                ([style] if style in STYLES else []) + goals + ([request] if request else [])
            )
            prompts = [prompt] * 3
            state.filters = Filters(market, rating, count)
            looks = generate(pieces, prompts)
            if looks:
                state.confirmed = [
                    (state[f"item{i}"], state[f"color{i}"]) for i in range(len(state.detected))
                ]
                state.inputs = (request, goals, style)
                state.update(pieces=pieces, history=[(prompt, prompts, looks)], step=3)
                st.rerun()


def back():
    state.step = 2
    state["request"] = state.inputs[0]
    state["goals"] = state.inputs[1]
    state["style_choice"] = state.inputs[2] or "По фото"


SLOTS = {
    "top": "Верх",
    "bottom": "Низ",
    "dress": "Основа",
    "shoe": "Обувь",
    "layer": "Второй слой",
    "extra": "Аксессуар",
}


def product_card(item):
    name = escape(item.name)
    return (
        f'<a class="product" href="{escape(item.url)}" target="_blank" rel="noopener noreferrer">'
        f'<span class="slot">{SLOTS[item.slot]}</span>'
        f'<img src="{escape(item.photo)}" referrerpolicy="no-referrer" alt="{name}">'
        '<span class="product-info">'
        f"<strong>{name}</strong>"
        f'<span class="shade"><span class="swatch" style="background:{COLORS[item.color]}"></span>{escape(item.color)}</span>'
        f'<span class="rating"><b>★ {item.rating:.1f}</b> {item.feedback}</span>'
        f'<span class="store">На {item.market} <span>↗</span></span>'
        "</span></a>"
    )


def show_look(look):
    colors = dict.fromkeys(i.color for i in look.items)
    swatches = "".join(f'<span title="{c}" style="background:{COLORS[c]}"></span>' for c in colors)
    title = look.style or "По фото"
    html(
        f'<div class="look-title">{title}<div class="palette">{swatches}</div></div>'
        f'<div class="rationale">{escape(look.reason)}</div>'
    )
    for tip in look.tips:
        st.info(tip)
    html('<div class="products">' + "".join(product_card(i) for i in look.items) + "</div>")
    with st.expander("Посадка и артикулы"):
        for item in look.items:
            st.write(f"**{item.name}** · {item.notes}.")
            st.caption(f"{item.market} · артикул {item.sku}")


def results():
    history = state.history
    _, prompts, looks = history[-1]
    filters = state.filters
    html(
        '<div class="kicker">'
        + ("Женский" if state.gender == "w" else "Мужской")
        + ' гардероб</div><div class="sub">Ваши <i>образы</i></div>'
    )
    labels = ["Образ 01", "Образ 02", "Образ 03"]
    if "show_next" in state:
        state["look_tab"] = labels[state.pop("show_next")]
    active = st.radio(
        "Посмотреть образ", labels, horizontal=True, key="look_tab", label_visibility="collapsed"
    )
    show_look(looks[labels.index(active)])
    st.caption(
        f"{filters.market} · от {filters.rating:.1f} ★ · от {filters.count} отзывов или оценок · подборка от {CATALOG_DATE}. "
        "Проверьте цену, размер, рейтинг и наличие в магазине."
    )
    with st.expander("Фото и история пожеланий"):
        a, b = st.columns([1, 3])
        a.image(state.preview, width="stretch")
        b.write(observations(state.pieces))
        for msg, _, _ in history:
            b.text(msg or "Автоматический подбор по фото")
    st.divider()
    a, b = st.columns([2, 1], gap="large")
    with a:
        html('<div class="outfit">Что хочется изменить?</div>')
        with st.form("refine", clear_on_submit=True):
            change = st.text_input(
                "Уточнение",
                label_visibility="collapsed",
                placeholder="Второй образ светлее, без юбки и каблуков",
                max_chars=300,
            )
            if st.form_submit_button("Обновить подборку", type="primary") and change.strip():
                focus = target(change)
                edits = [
                    (p + "\n" + change).strip() if focus in (None, n) else p
                    for n, p in enumerate(prompts)
                ]
                updated = generate(state.pieces, edits, looks, focus)
                if updated:
                    history.append((change, edits, updated))
                    if focus is not None:
                        state.show_next = focus
                    st.rerun()
        if len(history) > 1 and st.button("↶  Отменить изменение"):
            history.pop()
            st.rerun()
    with b:
        st.download_button(
            "Скачать отчёт PDF",
            partial(shopping_report, tuple(state.pieces), looks),
            file_name="StyleDNA.pdf",
            mime="application/pdf",
            width="stretch",
            on_click="ignore",
        )
        st.button("Вернуться к разбору", on_click=back, width="stretch")
        st.button("Начать заново", on_click=reset, width="stretch")
    st.caption(
        "Рекомендации основаны на каталоге. Уточнения лучше давать короткими фразами. Для замены старых ограничений вернитесь к разбору."
    )


step = state.get("step", 1)
header(step)
{1: landing, 2: review, 3: results}[step]()
