"""Rank compatible outfits from confirmed photo labels and cumulative Russian requests."""

import json
import math
import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from .analysis import embed

ROOT = Path(__file__).resolve().parents[1]
TITLES = ("Мягкое обновление", "Новый силуэт", "Смелый акцент")
LIGHT = {"молочный", "бежевый", "белый", "голубой", "розовый", "сиреневый"}
ACCENTS = {"бордовый", "красный", "зелёный", "терракотовый", "розовый", "сиреневый"}


@dataclass(frozen=True)
class Item:
    gender: str
    slot: str
    shape: str
    name: str
    color: str
    formality: int
    warmth: int
    fit: str
    notes: str
    market: str
    sku: str
    rating: float
    count: int
    url: str
    photo: str
    source: str = ""

    def __post_init__(self):
        if not re.fullmatch(r"[0-9]{6,12}", self.sku):
            raise ValueError(f"Некорректный артикул {self.sku}")
        if self.market == "Ozon":
            valid_url = re.fullmatch(
                rf"https://www\.ozon\.ru/product/(?:[a-z0-9-]+-)?{self.sku}/", self.url
            )
            valid_photo = re.fullmatch(r"https://ir(?:-\d+)?\.ozone\.ru/[^\s]+", self.photo)
        elif self.market == "Wildberries":
            valid_url = self.url == f"https://www.wildberries.ru/catalog/{self.sku}/detail.aspx"
            valid_photo = re.fullmatch(
                rf"https://basket-\d+\.wbbasket\.ru/vol\d+/part\d+/{self.sku}/images/[^\s]+",
                self.photo,
            )
        else:
            raise ValueError(f"Неизвестная площадка {self.market}")
        if not valid_url or not valid_photo:
            raise ValueError(f"Проверьте ссылку и фото для {self.sku}")
        if not 0 < self.rating <= 5 or type(self.count) is not int or self.count < 0:
            raise ValueError(f"Проверьте рейтинг и количество для {self.sku}")

    @property
    def feedback(self):
        forms = (
            ("отзыв", "отзыва", "отзывов")
            if self.market == "Ozon"
            else ("оценка", "оценки", "оценок")
        )
        last = self.count % 10
        idx = (
            2 if 11 <= self.count % 100 <= 14 else 0 if last == 1 else 1 if last in (2, 3, 4) else 2
        )
        return f"{self.count:,} {forms[idx]}".replace(",", " ")

    @property
    def quality(self):
        # Bound popularity so relevance still takes priority over very large review counts.
        return 2.5 * (self.rating - 4.8) + min(0.75, 0.3 * math.log10(max(1, self.count / 500)))

    @property
    def text(self):
        return f"{self.name}, {self.color}, {self.fit}. {self.notes}"


@dataclass(frozen=True)
class Filters:
    market: str = "Обе площадки"
    rating: float = 4.8
    count: int = 500

    def accepts(self, item):
        return (
            (self.market == "Обе площадки" or self.market == item.market)
            and item.rating >= max(4.8, self.rating)
            and item.count >= max(500, self.count)
        )


def load_catalog():
    data = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
    items = tuple(Item(**row) for row in data["products"])
    if len({(i.market, i.sku) for i in items}) != len(items):
        raise ValueError("Повторяющиеся артикулы в каталоге")
    return date.fromisoformat(data["compiled"]).strftime("%d.%m.%Y"), items


CATALOG_DATE, CATALOG = load_catalog()


@dataclass(frozen=True)
class Look:
    items: tuple[Item, ...]
    reason: str
    tips: tuple[str, ...]


@lru_cache(maxsize=1)
def vectors():
    return embed([i.text for i in CATALOG])


def normalize(s):
    return s.lower().replace("ё", "е")


def target(text):
    match = re.search(
        r"\b(перв(?:ый|ом|ого|ую)|втор(?:ой|ом|ого|ую)|трет(?:ий|ьем|ьего|ью)|[123])\b",
        normalize(text),
    )
    if not match:
        return None
    word = match[1]
    return int(word) - 1 if word.isdigit() else ["пер", "вто", "тре"].index(word[:3])


# Stems cover case endings in common wardrobe requests.
STEMS = [
    "каблу",
    "юбк",
    "плать",
    "брюк",
    "джинс",
    "кожан",
    "кож",
    "замш",
    "кед",
    "лофер",
    "ботин",
    "туфл",
    "рубаш",
    "пиджак",
    "жакет",
    "блуз",
    "футболк",
    "джемпер",
    "поло",
    "худи",
    "чинос",
    "карго",
    "шорт",
    "сумк",
    "шарф",
    "ремн",
    "ремен",
    "пальто",
    "куртк",
    "тренч",
    "облега",
    "обтяг",
    "черн",
    "бел",
    "молочн",
    "бежев",
    "розов",
    "графит",
    "син",
    "голуб",
    "сер",
    "бордов",
    "зелен",
    "красн",
    "шоколадн",
    "оливков",
    "карамельн",
    "сиренев",
    "терракот",
    "свободн",
    "широк",
    "притален",
    "сарафан",
    "бомбер",
    "портфел",
    "челси",
    "дерби",
    "шелк",
    "шерст",
    "льнян",
    "топ",
    "сатин",
]
MISSING = {
    "кроссов": "кроссовки",
    "сапог": "сапоги",
    "панам": "панама",
    "берет": "берет",
    "косух": "косуха",
    "корсет": "корсет",
    "сандал": "сандалии",
    "пуховик": "пуховик",
    "босонож": "босоножки",
    "кепк": "кепка",
    "вельвет": "вельвет",
    "фиолет": "фиолетовый цвет",
    "желт": "жёлтый цвет",
    "леопард": "леопардовый принт",
    "кюлот": "кюлоты",
    "жилет": "жилет",
    "кардиган": "кардиган",
    "пончо": "пончо",
    "водолаз": "водолазка",
    "балетк": "балетки",
    "костюм": "костюм",
    "ботфорт": "ботфорты",
    "бейсбол": "бейсболка",
    "туник": "туника",
    "клатч": "клатч",
    "плащ": "плащ",
    "зонт": "зонт",
    "пиджак": "пиджак",
    "жакет": "жакет",
    "юбк": "юбка",
    "плать": "платье",
    "шорт": "шорты",
    "каблу": "туфли на каблуке",
    "худи": "худи",
    "замш": "вещь из замши",
    "блуз": "блуза",
}
ALTERNATIVES = {
    "кроссов": "sneaker",
    "сапог": "boot",
    "ботфорт": "boot",
    "балетк": "loafer",
    "босонож": "loafer",
    "сандал": "loafer",
    "кюлот": "wide",
    "плащ": "trench",
    "пуховик": "coat",
    "косух": "jacket",
    "кардиган": "knit",
    "водолаз": "knit",
    "клатч": "bag",
    "пиджак": "blazer",
    "жакет": "blazer",
    "костюм": "blazer",
    "жилет": "blazer",
    "туник": "shirt",
}
NEG = r"\b(?:без|исключ\w*|убер\w*|убрать|никак\w*|не(?:\s+(?:люблю|хочу|ношу|нрав\w*|использ\w*|нуж\w*|добав\w*))?)\s+"
PLURAL_STEMS = {"юбок": "юбк", "сумок": "сумк", "курток": "куртк", "туфель": "туфл"}


def preferences(prompt):
    banned = set()
    wanted = set()
    positive = []
    for part in re.split(r"[,.;!\n]|\b(?:но|вместо этого|зато)\b", normalize(prompt)):
        split = re.split(NEG, part)
        positive.append(split[0])
        for index, s in enumerate(split):
            for word in re.findall("[а-я]+", s):
                word = PLURAL_STEMS.get(word, word)
                stem = next((x for x in (*STEMS, *MISSING) if word.startswith(x)), None)
                if stem:
                    stem = {"обтяг": "облега", "кожан": "кож", "ремен": "рем", "ремн": "рем"}.get(
                        stem, stem
                    )
                    (banned if index else wanted).add(stem)
    return banned, wanted - banned, " ".join(positive).strip()


def matches(item, key):
    if key == "ботин":
        return item.shape == "boot"
    if key == "пиджак" or key == "жакет":
        return item.shape == "blazer"
    if key == "брюк":
        return item.shape in {"pants", "jeans", "wide", "cargo"}
    if key == "плать":
        return item.slot == "dress"
    if key == "сумк":
        return item.shape in {"bag", "tote"}
    return bool(re.search(r"\b" + key, normalize(f"{item.name} {item.color} {item.fit}")))


def observations(pieces):
    by_name = {p.name: p for p in pieces}
    top = by_name.get("Верх")
    low = by_name.get("Брюки") or by_name.get("Юбка")
    if top and low and top.height and low.height:
        ratio = round(100 * top.height / (low.height + top.height))
        note = (
            "Повторите цвет низа в обуви, чтобы продлить вертикаль."
            if ratio >= 45
            else "Сохраните эту границу с помощью заправленного верха или короткой куртки."
        )
        return f"По высоте видимых участков соотношение верха и низа примерно {ratio} / {100 - ratio}. {note}"
    if "Платье" in by_name:
        return "Платье создаёт единую вертикаль. Попробуйте добавить пояс, если хочется выделить талию."
    return "Повторите один из оттенков одежды в аксессуарах, чтобы связать детали."


def recommend(gender, pieces, prompt="", previous=None, focus=None, filters=Filters()):
    banned, wanted, positive = preferences(prompt)
    pool = [
        i
        for i in CATALOG
        if i.gender == gender and filters.accepts(i) and not any(matches(i, k) for k in banned)
    ]
    if not (
        any(i.slot == "dress" for i in pool)
        or all(any(i.slot == s for i in pool) for s in ("top", "bottom"))
    ):
        raise ValueError(
            "После исключений и фильтров не осталось основы комплекта. Измените условия или выберите обе площадки."
        )
    query = positive or " ".join(f"{p.name} {p.color}" for p in pieces)
    similarities = vectors() @ embed([query])[0]
    semantic = dict(zip(CATALOG, similarities))

    def has(pattern):
        return bool(re.search(pattern, positive))

    relax = has("свобод|расслаб|простор|оверсайз|удоб")
    smart = has("офис|делов|собесед|торжеств|дорог|дороже|театр|элегант|строг|делов|представит")
    casual = has("отпуск|прогул|спорт|повседнев|неформальн")
    cold = has("прохлад|холод|зим|осен|теплее|ветер|дожд")
    hot = has("жар|летн|лето|мор[ея]|пляж")
    light = has("светл|пастел")
    waist = has("тал[иь]")
    legs = has("удлин|вытян|длинн.+ног")
    shoulders = has("плеч|объем.+верх")
    palette = {p.color for p in pieces}
    slots = {
        "Верх": "top",
        "Брюки": "bottom",
        "Юбка": "bottom",
        "Платье": "dress",
        "Обувь": "shoe",
        "Сумка": "extra",
        "Ремень": "extra",
        "Шарф": "extra",
    }
    worn = {slots.get(p.name): p.color for p in pieces}
    missing = [k for k in sorted(wanted) if not any(matches(i, k) for i in pool)]
    alternatives = {ALTERNATIVES[k] for k in missing if k in ALTERNATIVES}
    tips = []
    if missing:
        tips.append(
            "Поищите отдельно по запросу «"
            + " · ".join(
                MISSING.get(k, next((i.name.lower() for i in CATALOG if matches(i, k)), k))
                for k in missing
            )
            + "». Показываем доступное сочетание из каталога."
        )
    if not any(i.slot == "shoe" for i in pool):
        tips.append(
            "Обуви под выбранные условия нет. Попробуйте другую площадку или измените фильтры."
        )
    if not any(i.slot == "extra" for i in pool):
        tips.append("Подходящих аксессуаров в выборке нет.")
    if cold and not any(i.slot == "layer" for i in pool):
        tips.append("Для прохлады подберите тёплый верхний слой отдельно.")
    results = []
    used = set()
    for n in range(3):
        if focus is not None and previous and n != focus:
            results.append(previous[n])
            used.update(previous[n].items)
            continue
        selected = []

        def score(item, n=n, selected=selected):
            value = 7 * float(semantic[item]) + item.quality
            value += sum(7 for k in wanted if matches(item, k))
            value += 6 * (item.shape in alternatives)
            value += (2.3, 0.3, 0)[n] * (item.color in palette)
            value += (3, 0, 0)[n] * (worn.get(item.slot) == item.color)
            if n == 0 and item.slot == "bottom":
                value += 2.5 * any(
                    (p.name == "Юбка" and item.shape == "skirt")
                    or (p.name == "Брюки" and item.shape != "skirt")
                    for p in pieces
                )
            if n == 0 and item.slot == "extra":
                value += 3 * any(
                    (p.name == "Сумка" and item.shape in {"bag", "tote"})
                    or (p.name == "Ремень" and item.shape == "belt")
                    or (p.name == "Шарф" and item.shape == "scarf")
                    for p in pieces
                )
            value += (0, 0.5, 2.4)[n] * (item.color in ACCENTS)
            value += 2.8 * light * (item.color in LIGHT)
            value += 1.8 * relax * (item.fit == "свободная")
            value += 2 * (cold - hot) * item.warmth if item.shape != "belt" else 0
            value += 3 * waist * (item.shape in {"belt", "dress", "trench", "wide"})
            value += 3 * legs * (item.shape in {"pants", "wide", "jacket", "heel"})
            value += 3 * shoulders * (item.shape in {"blazer", "knit", "jacket"})
            value += (
                2.5
                * ("объем" in positive and "бедр" in positive)
                * (item.shape in {"wide", "cargo", "skirt"})
            )
            goal = 2 if smart else 0 if casual else (1, 2, 0)[n]
            value -= abs(item.formality - goal) * 1.1
            if selected:
                value -= 0.8 * abs(item.formality - selected[0].formality)
                accents = {x.color for x in selected if x.color in ACCENTS}
                if accents and item.color in ACCENTS and item.color not in accents:
                    value -= 3
                if item.slot == "shoe" and any(
                    x.slot in ("bottom", "dress") and x.color == item.color for x in selected
                ):
                    value += 3 if legs else 0.6
                if item.slot == "extra" and item.color in {x.color for x in selected}:
                    value += 1
            if previous and focus is not None and item in previous[n].items:
                value += 1.2
            return value - 3.4 * (item in used) - 1.0 * any(i.shape == item.shape for i in used)

        def best(slot):
            return max((i for i in pool if i.slot == slot), key=score, default=None)

        dress = best("dress")
        top, bottom = best("top"), best("bottom")
        want_separates = any(
            matches(i, k)
            for k in wanted
            for i in pool
            if i.slot in ("bottom", "top")
            and k in ("брюк", "юбк", "джинс", "рубаш", "футболк", "блуз", "джемпер", "поло")
        )
        if dress and (
            not top
            or not bottom
            or (
                not want_separates
                and (
                    "плать" in wanted
                    or score(dress) + (2 if (n == 1 or (not n and "dress" in worn)) else -2)
                    > (score(top) + score(bottom)) / 2
                )
            )
        ):
            selected.append(dress)
        else:
            selected.append(top)
            selected.append(best("bottom"))
        for slot in ("layer", "shoe", "extra"):
            item = best(slot)
            if not item:
                continue
            if (
                slot == "layer"
                and (hot or n == 0)
                and not cold
                and not shoulders
                and item.shape not in alternatives
                and not any(matches(item, k) for k in wanted)
            ):
                continue
            selected.append(item)
        used.update(selected)
        kept = next((i.color for i in selected if i.color in palette), None)
        accent = next((i for i in selected if i.color in ACCENTS), None)
        reason = (
            (
                "Повторяем оттенок с фото — " + kept + "."
                if kept
                else "Меняем палитру и сохраняем чёткую линию силуэта."
            )
            if n == 0
            else (
                "Начните с другой основы и сравните, как меняется силуэт."
                if n == 1
                else (
                    f"Цветовой акцент — {accent.name.lower()} ({accent.color})."
                    if accent
                    else "Попробуйте контраст фактур вместо яркого цвета."
                )
            )
        )
        key = next(
            (
                i
                for i in selected
                if (waist and "тал" in i.notes)
                or (legs and "удлин" in i.notes)
                or (shoulders and "плеч" in i.notes)
            ),
            selected[0],
        )
        detail = key.notes.split(". ")[-1]
        reason += f" {key.name}. {detail}."
        results.append(Look(tuple(selected), reason, tuple(tips)))
    return tuple(results)
