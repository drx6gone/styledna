"""StyleDNA · Streamlit entry point."""

import os
from base64 import b64encode
from dataclasses import replace
from functools import partial
from html import escape
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode

import streamlit as st

from src import market
from src.analysis import COLORS, LABELS, Piece, read_image, segment
from src.report import shopping_report
from src.stylist import (
    CATALOG_DATE,
    KINDS,
    MARKETS,
    PIECE_SHAPES,
    ROOT,
    STYLES,
    Filters,
    Owned,
    compatibility,
    matches,
    observations,
    preferences,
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
        <div class="intro">Оставьте любимую вещь с фото. Соберём вокруг неё три образа и покажем, что можно докупить.</div>""")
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
            "SegFormer выделяет одежду на фотографии. RuBERT сравнивает пожелания с описаниями вещей. Сохраните свою вещь, подберите к ней комплект и скачайте PDF со ссылками."
        )
        st.caption(
            "Примеры созданы с помощью ИИ. Фото пользователя остаётся в сеансе StyleDNA. Фотографии товаров загружаются с сайтов площадок."
        )
        st.markdown(
            "[Исходный код](https://github.com/drx6gone/styledna) · "
            "[Тесты и публикация](https://github.com/drx6gone/styledna/actions)"
        )


def generate(pieces, prompts, previous=None, focus=None, swap=None):
    select = partial(
        recommend, state.gender, pieces, filters=state.filters, owned=state.get("owned"), swap=swap
    )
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
                piece = Piece(
                    name, color, p.shade if color == p.color else COLORS[color], p.height, p.cutout
                )
                pieces.append(piece)
                with swatch:
                    html(f'<span class="swatch" style="background:{piece.shade}"></span>')
        if pieces:
            html(f'<div class="note">{observations(pieces)}</div>')
        else:
            st.warning("Оставьте хотя бы одну вещь для подбора.")
        available = {
            f"{p.name} · {p.color} · №{n + 1}": p
            for n, p in enumerate(pieces)
            if p.name in PIECE_SHAPES
        }
        keep = st.selectbox(
            "Что оставить с фото?", ["Подобрать всё заново", *available], key="keep"
        )
        owned = None
        if keep in available:
            piece = available[keep]
            options = {KINDS[s]: s for s in PIECE_SHAPES[piece.name].split()}
            chosen = st.selectbox("Уточните фасон своей вещи", list(options), key="own_kind")
            owned = Owned(piece, options[chosen])
            st.caption(
                "Сохраним эту вещь во всех образах и подберём к ней остальные. Тип можно уточнить вручную."
            )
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
        capsule = st.checkbox(
            "Меньше покупок для трёх образов",
            value=saved.capsule,
            key="capsule",
            help="По возможности используем одну пару обуви, верхний слой и аксессуары в нескольких комплектах.",
        )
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
            state.filters = Filters(market, rating, count, capsule)
            state.owned = owned
            looks = generate(pieces, prompts)
            if looks:
                state.confirmed = [
                    (state[f"item{i}"], state[f"color{i}"]) for i in range(len(state.detected))
                ]
                state.inputs = (request, goals, style, keep)
                state.update(pieces=pieces, history=[(prompt, prompts, looks)], step=3)
                st.rerun()


def back():
    state.step = 2
    state["request"] = state.inputs[0]
    state["goals"] = state.inputs[1]
    state["style_choice"] = state.inputs[2] or "По фото"
    state["keep"] = state.inputs[3]
    if state.owned:
        state["own_kind"] = state.owned.name


SLOTS = {
    "top": "Верх",
    "bottom": "Низ",
    "dress": "Основа",
    "shoe": "Обувь",
    "layer": "Второй слой",
    "extra": "Аксессуар",
}


def product_card(item):
    if isinstance(item, Owned):
        tile = b64encode(item.piece.cutout).decode()
        return (
            '<div class="product yours"><span class="slot">С вашего фото</span>'
            f'<img alt="{item.name}" src="data:image/jpeg;base64,{tile}">'
            f'<span class="product-info"><strong>{item.name}</strong>'
            f'<span class="shade"><span class="swatch" style="background:{item.piece.shade}"></span>{item.color}</span>'
            '<span class="store">Уже есть ✓</span></span></div>'
        )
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
            st.text(f"{item.name} · {item.notes}.")
            if not isinstance(item, Owned):
                st.caption(f"{item.market} · артикул {item.sku}")


def update_one(index, message, looks):
    state.history.append((message, state.history[-1][1], looks))
    state.show_next = index
    st.rerun()


def shopping_list(looks):
    purchases = {}
    for n, look in enumerate(looks, 1):
        for item in look.items:
            if isinstance(item, Owned):
                continue
            purchases.setdefault((item.market, item.sku), (item, []))[1].append(str(n))
    with st.expander(f"Список покупок на три образа · {len(purchases)} товаров"):
        st.caption(
            "Начните с вещей, которые можно носить в нескольких комплектах. Вещи с фото покупать не нужно."
        )
        for item, numbers in sorted(purchases.values(), key=lambda row: -len(row[1])):
            labels = "Образы" if len(numbers) > 1 else "Образ"
            html(
                f'<div class="purchase"><a href="{escape(item.url)}" rel="noopener noreferrer" target="_blank">{escape(item.name)} · {item.color} ↗</a>'
                f"<span>{labels} {', '.join(numbers)}</span></div>"
            )


def search_market(item, index, look, prompt):
    phrase = market.search_phrase(item)
    url = "https://market.yandex.ru/search?" + urlencode({"text": phrase})
    st.link_button("Открыть поиск на Яндекс Маркете ↗", url)
    st.caption(f"Запрос «{phrase}». На сайте магазина проверьте рейтинги и наличие самостоятельно.")
    if state.filters.market != Filters().market:
        st.caption("Чтобы заменить товар на вещь с Маркета, выберите «Все площадки» в разборе.")
        return
    if not st.toggle("Искать внутри StyleDNA через BHAPI", key="use_market"):
        return
    st.caption(
        "Только по кнопке. Поиск и проверка отзывов расходуют по одному запросу. Фото и ваши пожелания остаются в StyleDNA."
    )
    # Never make the owner's personal quota available to public visitors.
    token = (
        os.environ.get("BHAPI_TOKEN") if st.get_option("server.address") == "127.0.0.1" else None
    )
    if not token:
        token = st.text_input(
            "Личный ключ BHAPI для Яндекс Маркета",
            type="password",
            help="Сервер StyleDNA использует ключ для запросов к BHAPI. Чтобы убрать ключ из формы, выключите поиск.",
            key="market_key",
        ).strip()
    if not token:
        st.caption(
            "Нужен токен с доступом к Яндекс Маркету. Поиск по ссылке выше доступен без токена."
        )
        return
    searches = state.setdefault("searches", {})
    details = state.setdefault("details", {})
    try:
        if phrase not in searches:
            if not st.button("Найти предложения · 1 запрос", key="find_market"):
                return
            with st.spinner("Загружаем предложения Маркета…"):
                searches[phrase] = market.search(phrase, token)
            st.rerun()
        rows = searches[phrase]
        offers = market.rank_offers(rows, item, prompt, state.filters)
        if not offers:
            st.info("В этой выдаче нет подходящих названий с нужным рейтингом. Образ сохранён.")
            return
        st.caption(
            f"Подходящих предложений по рейтингу и типу вещи — {len(offers)}. RuBERT упорядочил их по вашему запросу. Для проверки отзывов выберите товар."
        )
        options = {
            f"{n + 1}. {o.title[:70]} · {o.rating} ★ · {o.price or 'цена в магазине'}": o
            for n, o in enumerate(offers)
        }
        offer = options[st.selectbox("Предложения Маркета", list(options))]
        a, b = st.columns([1, 3])
        if offer.photo:
            a.image(offer.photo, width=155)
        with b:
            st.text(offer.title)
            st.link_button("Посмотреть карточку ↗", offer.url)
            if offer.url not in details:
                if not st.button("Проверить отзывы · 1 запрос", key="check_market"):
                    return
                with st.spinner("Проверяем артикул и отзывы…"):
                    data = market.request_data(
                        "item/detail-by-url", {"url": offer.url}, token=token
                    )
                    details[offer.url] = {
                        k: data.get(k)
                        for k in ("item_id", "title", "main_imgs", "product_url", "review_info")
                    }
            detail = details[offer.url]
            candidate = market.verified(detail, offer.sku, item, state.filters)
            stats = detail.get("review_info")
            if isinstance(stats, dict):
                rating = stats.get("rating_star")
                count = stats.get("review_count")
                if isinstance(rating, (int, float)) and isinstance(count, int):
                    st.text(f"Рейтинг {rating:.2f} из 5 · отзывов {count}")
            if not candidate or not market.relevant_title(candidate.name, item):
                st.info(
                    "Карточка не прошла проверку данных или пороги рейтинга и отзывов. Товар в образе сохранён."
                )
                return
            new_items = tuple(candidate if i == item else i for i in look.items)
            banned = preferences(prompt)[0]
            if any(matches(candidate, k) for k in banned) or compatibility(new_items) is None:
                st.info("Товар не подходит к остальным вещам или нарушает исключения.")
                return
            confirmed = st.checkbox(
                f"Проверил цвет «{item.color}» и фасон по карточке",
                key=f"confirm_{offer.sku}_{item.sku}",
            )
            if st.button("Добавить в образ вместо исходного товара", disabled=not confirmed):
                looks = list(state.history[-1][2])
                looks[index] = replace(look, items=new_items)
                update_one(index, f"Образ {index + 1} · замена с Яндекс Маркета", tuple(looks))
    except HTTPError as exc:
        st.warning(
            {
                401: "Проверьте ключ BHAPI.",
                403: "Проверьте доступ токена к Яндекс Маркету.",
                429: "Проверьте остаток запросов и лимит в BHAPI.",
            }.get(exc.code, "Маркет временно недоступен. Проверьте расход квоты перед повтором.")
        )
    except (HTTPException, OSError, ValueError, TypeError, KeyError, RuntimeError):
        st.warning(
            "Не удалось обработать ответ Маркета. Образ сохранён. Перед повтором проверьте расход квоты."
        )


def change_item(index, looks, prompts):
    look = looks[index]
    items = {f"{SLOTS[i.slot]} · {i.name}": i for i in look.items if not isinstance(i, Owned)}
    if not items:
        return
    with st.expander("Заменить одну вещь или найти её на Яндекс Маркете"):
        label = st.selectbox("Остальной комплект останется прежним", list(items))
        item = items[label]
        if st.button("Заменить из каталога", key="swap"):
            updated = generate(state.pieces, prompts, looks, index, swap=item)
            if updated:
                update_one(index, f"Образ {index + 1} · замена одной вещи", updated)
        search_market(item, index, look, prompts[index])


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
    change_item(labels.index(active), looks, prompts)
    shopping_list(looks)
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
