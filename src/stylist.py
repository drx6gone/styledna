"""Rank compatible outfits from confirmed photo labels and cumulative Russian requests."""

import json
import math
import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from heapq import nlargest
from pathlib import Path

from .analysis import COLORS, Piece, embed

ROOT = Path(__file__).resolve().parents[1]
TITLES = ("Мягкое обновление", "Новый силуэт", "Смелый акцент")
LIGHT = {"молочный", "бежевый", "белый", "голубой", "розовый", "сиреневый"}
ACCENTS = {"бордовый", "красный", "зелёный", "терракотовый", "розовый", "сиреневый"}


@dataclass(frozen=True)
class Style:
    pattern: str
    shapes: str
    formality: int
    hint: str


SPORT = "Спортивный"
OLD = "Олд мани"
STREET = "Стритвир"
MINIMAL = "Минимализм"
STYLES = {
    SPORT: Style(
        r"спорт\w*|атлежер|athleisure|sport\w*|на тренировку|для бега|в зал",
        "tee tank hoodie joggers shorts leggings cargo jacket sneaker backpack tote",
        0,
        "Мягкий верх, свободное движение и спортивная обувь",
    ),
    OLD: Style(
        r"олд[ -]?мани|old[ -]?money|тихая роскошь",
        "shirt knit polo blouse pants wide skirt blazer trench coat loafer boot belt bag scarf",
        2,
        "Трикотаж, классический крой и спокойные оттенки",
    ),
    "Кэжуал": Style(
        r"к[еэ]жуал\w*|casual|повседнев\w*",
        "tee shirt polo knit jeans pants wide shorts skirt jacket trench coat sneaker boot loafer tote bag belt scarf",
        1,
        "Простые вещи на каждый день с удобной обувью",
    ),
    STREET: Style(
        r"стрит[ -]?(?:вир|стайл)\w*|street[ -]?(?:wear|style)|уличн\w*",
        "tee tank hoodie jeans wide cargo joggers jacket sneaker backpack tote",
        0,
        "Свободный силуэт, объёмный низ и кеды",
    ),
    MINIMAL: Style(
        r"минимал\w*|minimal\w*",
        "tee tank shirt knit pants wide skirt dress blazer trench coat loafer boot sneaker belt bag tote",
        1,
        "Лаконичный крой и сдержанная палитра",
    ),
    "Деловой": Style(
        r"делов\w*|офис\w*|бизнес[ -]?стил\w*|business|собеседован\w*",
        "shirt blouse knit pants wide skirt dress blazer coat trench heel loafer boot belt bag scarf",
        2,
        "Структурированный верх и строгие линии",
    ),
}


def detect_style(text):
    hits = [
        (match.start(), name)
        for name, spec in STYLES.items()
        for match in re.finditer(r"\b(?:" + spec.pattern + r")\b", text)
    ]
    return max(hits)[1] if hits else None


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
        elif self.market == "Яндекс Маркет":
            valid_url = yandex_card(self.url, self.sku)
            valid_photo = yandex_photo(self.photo)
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
            if self.market != "Wildberries"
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
    market: str = "Все площадки"
    rating: float = 4.8
    count: int = 500
    capsule: bool = False

    def accepts(self, item):
        return (
            (self.market == "Все площадки" or self.market == item.market)
            and item.rating >= max(4.8, self.rating)
            and item.count >= max(500, self.count)
        )


def yandex_photo(url):
    return isinstance(url, str) and re.fullmatch(
        r"https://avatars\.mds\.yandex\.(?:net|ru)/get-(?:marketpic|mpic|market)[^\s]*", url
    )


def yandex_card(url, sku):
    return re.fullmatch(r"[0-9]{6,12}", sku) and re.fullmatch(
        rf"https://market\.yandex\.ru/card/[\w%-]+/{sku}/?(?:\?[^\s#]*)?", url
    )


def load_catalog():
    data = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
    items = tuple(Item(**row) for row in data["products"])
    if len({(i.market, i.sku) for i in items}) != len(items):
        raise ValueError("Повторяющиеся артикулы в каталоге")
    return date.fromisoformat(data["compiled"]).strftime("%d.%m.%Y"), items


CATALOG_DATE, CATALOG = load_catalog()
# Stores with only a few items can contribute to mixed looks.
MARKETS = sorted(
    name
    for name in {i.market for i in CATALOG}
    if all(
        {"top", "bottom", "shoe"} <= {i.slot for i in CATALOG if i.market == name and i.gender == g}
        for g in ("m", "w")
    )
)

KINDS = {
    "tee": "Футболка",
    "shirt": "Рубашка",
    "blouse": "Блузка",
    "knit": "Джемпер",
    "polo": "Поло",
    "hoodie": "Худи",
    "tank": "Топ",
    "blazer": "Пиджак",
    "jacket": "Куртка",
    "trench": "Тренч",
    "coat": "Пальто",
    "jeans": "Джинсы",
    "pants": "Брюки",
    "wide": "Широкие брюки",
    "joggers": "Джоггеры",
    "cargo": "Брюки карго",
    "leggings": "Легинсы",
    "shorts": "Шорты",
    "skirt": "Юбка",
    "dress": "Платье",
    "sundress": "Сарафан",
    "sneaker": "Кроссовки",
    "loafer": "Лоферы",
    "boot": "Ботинки",
    "heel": "Туфли",
    "bag": "Сумка",
    "backpack": "Рюкзак",
    "tote": "Шоппер",
    "belt": "Ремень",
    "scarf": "Шарф",
}
PIECE_SHAPES = {
    "Верх": "tee shirt knit polo hoodie tank blouse blazer jacket coat trench",
    "Брюки": "pants jeans wide joggers cargo leggings shorts",
    "Юбка": "skirt",
    "Платье": "dress sundress",
    "Обувь": "sneaker loafer boot heel",
    "Сумка": "bag tote backpack",
    "Ремень": "belt",
    "Шарф": "scarf",
}


def kind(item):
    if item.shape == "sneaker" and item.name.startswith("Кеды"):
        return "Кеды"
    return KINDS[item.shape]


@dataclass(frozen=True)
class Owned:
    piece: Piece
    shape: str

    def __post_init__(self):
        if self.shape not in PIECE_SHAPES[self.piece.name].split():
            raise ValueError("Уточните тип вещи на фото.")

    @property
    def name(self):
        return KINDS[self.shape]

    @property
    def slot(self):
        return next(i.slot for i in CATALOG if i.shape == self.shape)

    @property
    def color(self):
        return self.piece.color

    @property
    def formality(self):
        return next(i.formality for i in CATALOG if i.shape == self.shape)

    fit = ""
    notes = "Уже в вашем гардеробе"


@dataclass(frozen=True)
class Look:
    items: tuple[Item | Owned, ...]
    reason: str
    tips: tuple[str, ...]
    style: str | None = None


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
    "джоггер",
    "легин",
    "рюкзак",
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
    if key == "каблу":
        return item.shape == "heel"
    if key == "ботин":
        return item.shape == "boot"
    if key == "пиджак" or key == "жакет":
        return item.shape == "blazer"
    if key == "брюк":
        return item.shape in {"pants", "jeans", "wide", "cargo", "joggers", "leggings"}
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


def compatibility(items):
    """Score the whole outfit. Reject clashing dress codes before ranking."""
    shapes = {i.shape for i in items}
    if "shorts" in shapes and shapes & {"coat", "scarf", "boot", "hoodie", "blazer"}:
        return None
    if shapes & {"joggers", "leggings", "cargo", "hoodie", "backpack"} and shapes & {
        "heel",
        "blazer",
        "loafer",
        "blouse",
        "belt",
        "bag",
        "dress",
        "skirt",
        "trench",
    }:
        return None
    if shapes & {"joggers", "leggings"} and shapes & {"shirt", "knit", "boot", "coat"}:
        return None
    if "dress" in shapes and "jacket" in shapes:
        return None
    if any(i.name.startswith("Кроссовки") for i in items) and shapes & {
        "dress",
        "skirt",
        "blazer",
        "blouse",
        "bag",
        "pants",
    }:
        return None
    colors = {i.color for i in items}
    spread = max(i.formality for i in items) - min(i.formality for i in items)
    score = -3 * (spread == 2) - 3 * max(0, len(colors) - 3)
    score -= 5 * max(0, len(colors & ACCENTS) - 1)
    shoe = next((i for i in items if i.slot == "shoe"), None)
    if shoe:
        score += 1.6 * any(i != shoe and i.color == shoe.color for i in items)
    return score


def styling_tip(style, shapes, default):
    if style == SPORT:
        if "shorts" in shapes:
            return "Шорты оставляют пространство для движения. Верх можно заправить спереди, чтобы обозначить талию."
        if "leggings" in shapes:
            return "Облегающие легинсы уравновешивает свободный верх. Оставьте его навыпуск."
        if {"joggers", "sneaker"} <= shapes:
            detail = (
                "Объёмное худи поддерживает свободную посадку брюк."
                if "hoodie" in shapes
                else "Для более чёткой линии талии заправьте верх спереди."
            )
            return "Манжеты джоггеров открывают обувь. " + detail
    if style == OLD and "loafer" in shapes:
        if "polo" in shapes:
            return "Воротник поло и лоферы задают классический тон. Заправьте поло, чтобы подчеркнуть линию талии."
        return "Лоферы поддерживают классический силуэт. Оставьте линию обуви открытой, чтобы низ выглядел аккуратно."
    return default


def assemble(pool, score, include_layer, prefer_dress, used_looks, required):
    """Keep promising combinations at each slot, including dress-only bases."""
    groups = {
        slot: [i for i in pool if i.slot == slot]
        for slot in ("top", "bottom", "dress", "layer", "shoe", "extra")
    }
    values = {i: score(i) for i in pool}

    def rank(entry):
        items, value = entry
        return value + compatibility(items)

    bases = [
        ((a, b), (values[a] + values[b]) / 2)
        for a in groups["top"]
        for b in groups["bottom"]
        if compatibility((a, b)) is not None
    ]
    bases.extend(((d,), values[d] + prefer_dress) for d in groups["dress"])
    choices = nlargest(40, bases, key=rank)
    for slot in ("layer", "shoe", "extra"):
        if slot == "layer" and not include_layer:
            continue
        options = []
        for items, value in choices:
            for i in groups[slot]:
                if compatibility((*items, i)) is not None:
                    options.append(((*items, i), value + values[i]))
            # An optional layer or bag must never displace compatible shoes.
            if slot not in required and (slot != "shoe" or not groups[slot]):
                options.append((items, value - 10 if groups[slot] else value))
        if options or slot in required:
            choices = nlargest(40, options, key=rank)
    if not choices:
        raise ValueError("Нет совместимых вещей. Попробуйте изменить стиль или фильтры.")
    fresh = [x for x in choices if x[0] not in used_looks]
    return max(fresh or choices, key=rank)[0]


def palette_score(item, pieces, variant):
    """Compare actual mask colours with the catalog, including within a colour family."""
    rgb = bytes.fromhex(COLORS[item.color][1:])
    distances = [math.dist(rgb, bytes.fromhex(p.shade[1:])) for p in pieces]
    distance = min(distances, default=200)
    if variant == 2 and item.slot in {"top", "layer", "extra"}:
        return min(1.6, distance / 120)
    return (2.4 if variant == 0 else 1.4) * max(0, 1 - distance / 120)


def relevance(pool, query):
    # Compare each piece with alternatives in its own category. Raw cosine
    # values are close together for short descriptions in the same language.
    scores = dict(zip(CATALOG, vectors() @ embed([query])[0]))
    result = {}
    for slot in {i.slot for i in pool}:
        group = [i for i in pool if i.slot == slot and i in scores]
        if not group:
            continue
        mean = sum(float(scores[i]) for i in group) / len(group)
        for item in group:
            result[item] = max(-3, min(3, 18 * (float(scores[item]) - mean)))
    return result


def recommend(
    gender, pieces, prompt="", previous=None, focus=None, filters=Filters(), owned=None, swap=None
):
    banned, wanted, positive = preferences(prompt)
    style = detect_style(positive)
    profile = STYLES.get(style)
    allowed = set(profile.shapes.split()) if profile else None
    cold = bool(re.search("прохлад|холод|зим|осен|теплее|ветер|дожд", positive))
    hot = not cold and bool(re.search("жар|летн|лето|мор[ея]|пляж", positive))
    workout = bool(re.search("трениров|для бега|в зал", positive))
    if owned and (
        any(matches(owned, k) for k in banned) or (allowed and owned.shape not in allowed)
    ):
        raise ValueError(
            f"Вещь с фото «{owned.name}» не подходит под эти условия. Измените стиль или снимите выбор вещи."
        )
    pool = [
        i
        for i in CATALOG
        if i.gender == gender
        and filters.accepts(i)
        and not any(matches(i, k) for k in banned)
        and (not allowed or i.shape in allowed)
        and not (workout and i.shape in {"cargo", "jeans", "tote"})
        and not (
            style is None
            and "вечер" in positive
            and matches(i, "кроссов")
            and "кроссов" not in wanted
        )
        and not (style in (MINIMAL, OLD) and i.color in ACCENTS)
        and not (hot and (i.warmth >= 2 or i.shape in {"coat", "scarf", "hoodie", "boot"}))
        and not (cold and i.shape in {"shorts", "sundress"})
        and not (i.shape == "scarf" and not cold and "шарф" not in wanted)
    ]
    # A casual fallback is only appropriate for a walk, never for a workout.
    if style == SPORT and not any(i.slot == "bottom" for i in pool) and not workout:
        pool.extend(
            i
            for i in CATALOG
            if i.gender == gender
            and i.shape == "jeans"
            and filters.accepts(i)
            and not any(matches(i, k) for k in banned)
        )
    fixed = {owned.slot: owned} if owned else {}
    if swap is not None:
        current = previous[focus].items
        if swap not in current or isinstance(swap, Owned):
            raise ValueError("Можно заменить только товар в выбранном образе.")
        fixed.update({i.slot: i for i in current if i != swap})
        pool = [i for i in pool if i.slot == swap.slot and i != swap]
    for slot, fixed_item in fixed.items():
        excluded = (
            {"dress", "top", "bottom"}
            if slot == "dress"
            else {slot, "dress"}
            if slot in ("top", "bottom")
            else {slot}
        )
        pool = [i for i in pool if i.slot not in excluded]
        pool.append(fixed_item)
    if not (
        any(i.slot == "dress" for i in pool)
        or all(any(i.slot == s for i in pool) for s in ("top", "bottom"))
    ):
        raise ValueError(
            "После исключений и фильтров не осталось основы комплекта. Измените стиль, пожелания или фильтры."
        )
    query = positive or " ".join(f"{p.name} {p.color}" for p in pieces)
    if profile:
        query += ". " + profile.hint
    if owned:
        query += f". С чем носить {owned.name}, цвет {owned.color}"
    semantic = relevance(pool, query)

    def has(pattern):
        return bool(re.search(pattern, positive))

    relax = has("свобод|расслаб|простор|оверсайз|удоб")
    smart = has("офис|делов|собесед|торжеств|дорог|дороже|театр|элегант|строг|делов|представит")
    casual = has("отпуск|прогул|спорт|повседнев|неформальн")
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
    if style == SPORT and any(i.shape == "jeans" for i in pool):
        tips.append(
            "Спортивных брюк по этим условиям нет. Для городской прогулки предложены джинсы."
        )
    if (
        style == SPORT
        and not any(matches(i, "кроссов") for i in pool)
        and "кроссов" not in banned | wanted
    ):
        tips.append("Кроссовок по этим условиям нет. Кеды подойдут для прогулки.")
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
    used_looks = {
        l.items for idx, l in enumerate(previous or ()) if focus is not None and idx != focus
    }
    used = {i for outfit in used_looks for i in outfit}
    for n in range(3):
        if focus is not None and previous and n != focus:
            results.append(previous[n])
            used.update(previous[n].items)
            continue

        def score(item, n=n):
            if item.slot in fixed:
                return 0
            value = semantic[item] + item.quality
            value += palette_score(item, [owned.piece] if owned else pieces, n)
            if (
                legs
                and item.slot == "shoe"
                and "bottom" in fixed
                and fixed["bottom"].color == item.color
            ):
                value += 4
            value += sum(22 for k in wanted if matches(item, k))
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
            goal = profile.formality if profile else 2 if smart else 0 if casual else (1, 2, 0)[n]
            value -= abs(item.formality - goal) * 1.1
            if style == SPORT:
                value += 5 * (n == 0 and not hot and item.shape == "joggers")
                value += 3 * (item.shape in {"joggers", "leggings", "backpack"})
                value += (10 if n == 0 or workout else 4) * matches(item, "кроссов")
                value += 4 * (
                    item.shape == ("shorts" if hot else "hoodie" if cold or n == 1 else "tee")
                )
                value -= 4 * (item.shape == "shorts" and not hot and n != 2)
            if style == OLD:
                value += 3 * (item.shape in {"polo", "knit", "loafer", "pants", "blazer"})
                value += 1.5 * (item.color in LIGHT | {"синий", "шоколадный"})
            if style == STREET:
                value += 3 * (item.shape in {"hoodie", "jeans", "cargo", "wide", "backpack"})
            if style == MINIMAL:
                value += 2 * (item.color in {"белый", "молочный", "чёрный", "серый", "графитовый"})
            if previous and focus is not None and item in previous[n].items:
                value += 1.2
            if filters.capsule and item.slot in {"shoe", "extra", "layer"}:
                # Reuse an accessory only if it survives the same outfit constraints.
                return value + 11 * (item in used)
            repeat = 4 if item.slot in {"top", "bottom"} else 1.5
            return value - 3.4 * (item in used) - repeat * any(i.shape == item.shape for i in used)

        want_separates = any(
            matches(i, k)
            for i in pool
            if i.slot in ("bottom", "top")
            for k in wanted
            if k
            in {
                "брюк",
                "юбк",
                "джинс",
                "рубаш",
                "футболк",
                "блуз",
                "джемпер",
                "поло",
                "худи",
                "шорт",
                "топ",
            }
        )
        dress_bonus = (
            -12
            if want_separates
            else 12
            if "плать" in wanted
            else 2
            if (n == 1 or (not n and "dress" in worn))
            else -2
        )
        layer = (
            cold
            or shoulders
            or any(
                i.slot == "layer"
                and (i.shape in alternatives or any(matches(i, k) for k in wanted))
                for i in pool
            )
            or (not hot and n != 0 and style != SPORT)
        )
        required = set(fixed)
        if swap:
            required.add(swap.slot)
        selected = assemble(
            pool, score, layer or "layer" in required, dress_bonus, used_looks, required
        )
        if not required.issubset({i.slot for i in selected}):
            raise ValueError(
                "Не нашлось совместимой замены. Остальные вещи оставлены без изменений."
            )
        used.update(selected)
        used_looks.add(selected)
        kept = next((i.color for i in selected if i.color in palette), None)
        repeated = next(
            (i.color for i in selected if sum(j.color == i.color for j in selected) > 1), None
        )
        if repeated:
            reason = f"Оттенок «{repeated}» связывает детали комплекта."
        elif kept:
            reason = f"Сохранили оттенок с фото — {kept}."
        else:
            reason = "Палитра строится на контрасте оттенков."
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
        reason += f" {detail}."
        notes = tips.copy()
        reason = styling_tip(style, {i.shape for i in selected}, reason)
        if owned:
            paired = next((i for i in selected if i != owned and i.color == owned.color), None)
            link = (
                f"Тот же оттенок в комплекте — {kind(paired).lower()}."
                if paired
                else "Остальные вещи добавляют цветовой контраст."
            )
            reason = f"С фото — {owned.name.lower()} ({owned.color}). {link} " + styling_tip(
                style, {i.shape for i in selected}, "" if key == owned else detail + "."
            )
        if not any(i.slot == "shoe" for i in selected) and any(i.slot == "shoe" for i in pool):
            notes.append("В выбранном магазине нет совместимой обуви к этой основе.")
        results.append(Look(selected, reason, tuple(notes), style))
    return tuple(results)
