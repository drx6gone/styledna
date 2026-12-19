"""Original vector wardrobe. Shapes use a shared 160 × 180 view box."""

from functools import lru_cache

import resvg_py

from .analysis import COLORS

JUMPER = "M61 15 Q80 24 99 15 L126 28 151 128 131 136 111 71 116 156 Q80 163 44 156 L49 71 29 136 9 128 34 28Z"
SHIRT = (
    "M63 14 L97 14 127 28 151 142 133 148 111 66 117 154 Q80 169 43 154 L49 66 27 148 9 142 33 28Z"
)
TEE = "M61 18 Q80 27 99 18 L125 29 154 71 127 86 115 67 117 151 Q80 157 43 151 L45 67 33 86 6 71 35 29Z"
PANTS = "M46 9 H114 L123 52 116 170 89 170 80 61 71 170 44 170 37 52Z"
COLLAR = "M62 15 L80 35 66 46 56 24 62 15 M98 15 L80 35 94 46 104 24 98 15 M80 35V156"
POCKET = "M45 18H115 M61 18Q57 37 39 40 M99 18 Q103 37 121 40 M80 19V50 M80 50Q89 50 89 43V18"
SHOE = "M25 67 Q39 83 63 58 Q83 84 127 91 Q151 95 150 113 L13 113 Q10 88 16 67Z"
SUIT = "M64 13 L80 61 96 13 130 23 149 146 129 148 113 69 120 155 85 155 80 139 75 155 40 155 47 69 31 148 11 146 30 23Z"
LAPEL = "M64 13L50 35 63 36 53 44 82 90 104 45 97 36 108 34 96 13 M82 90L80 139 M49 106H69V112H49Z M91 106H111V112H91Z"
SHAPES = {
    "joggers": (
        "M46 9H114L123 52 110 169H90L80 61 70 169H50L37 52Z",
        POCKET + " M50 161H70 M90 161H111 M80 18L75 35 M81 18L86 35",
    ),
    "leggings": ("M48 9H112L119 52 109 170H92L80 59 68 170H51L41 52Z", "M44 30H116"),
    "backpack": (
        "M26 69Q26 26 80 26Q134 26 134 69V149Q134 160 121 160H39Q26 160 26 149Z",
        "M64 26Q64 1 96 14V26 M40 99H120V143H40Z M40 110H120 M38 72Q38 38 80 38Q122 38 122 72",
    ),
    "shirt": (SHIRT, COLLAR + " M91 56h17v18l-9 5-8-5Z M12 132L31 138M129 138L148 132"),
    "blouse": (JUMPER, "M61 15Q80 82 99 15 M60 25L81 84 102 24 M84 77L70 150M82 84L94 156"),
    "tee": (TEE, "M59 19Q80 51 101 19 M44 145Q80 150 116 145 M13 63L38 78 M147 63L122 78"),
    "polo": (TEE, COLLAR.split(" M80")[0] + "M80 35V74 M14 62L38 77M146 62L122 77"),
    "knit": (
        JUMPER,
        "M43 143Q80 152 116 143M59 17Q80 51 101 17M8 116L33 123M152 116L127 123 M44 147L116 147",
    ),
    "tank": (
        "M53 15H65Q80 85 95 15H107Q106 68 123 67L111 148H49L37 67Q54 68 53 15Z",
        "M66 74V142M74 74V142M82 74V142M90 74V142",
    ),
    "hoodie": (
        JUMPER + "M43 26Q47 -2 79 4Q113 -2 117 27L80 44Z",
        "M49 19L80 44 111 19 M70 39V80 M90 39V80 M50 123L63 97H97L110 123V138H50Z",
    ),
    "pants": (PANTS, POCKET + "M60 52L57 170 M100 52L103 170"),
    "jeans": (PANTS, POCKET + " M46 163H71 M89 163H116 M60 9V21M100 9V21"),
    "wide": (
        "M47 10H113L138 169H88L80 65 72 169H22Z",
        "M46 22H114 M65 23L46 168 M95 23L114 168 M71 23L66 74M89 23L94 74",
    ),
    "cargo": (PANTS, POCKET + " M37 75H65V101H38Z M123 75H95V101H122Z M37 81H65 M123 81H95"),
    "shorts": (
        "M47 30H113L130 133H85L80 85 75 133H30Z",
        "M46 40H114 M80 40V76 M30 126H76 M84 126H130",
    ),
    "skirt": (
        "M50 24H110 Q110 84 142 147 Q80 171 18 147 Q50 84 50 24Z",
        "M50 34H110 M65 34Q66 95 41 152 M96 35Q94 94 118 155",
    ),
    "dress": (
        "M62 9L80 39 98 9 121 21 137 70 117 75 105 45 99 66 140 161 Q80 180 20 161L61 66 55 45 43 75 23 70 39 21Z",
        "M98 9L62 66H99 M61 71H100 M66 72L84 170 M74 72L55 161",
    ),
    "sundress": (
        "M54 9H62V33Q80 48 98 33V9H106V45L99 70 135 166H25L61 70 54 45Z",
        "M61 70H99 M69 74L51 166 M91 74L109 166",
    ),
    "blazer": (SUIT, LAPEL),
    "coat": (SUIT.replace("155", "174").replace("139", "168"), LAPEL + " M74 94V161"),
    "trench": (
        SUIT.replace("155", "174"),
        LAPEL + " M45 83H115V92H45Z M80 92L103 132M81 91L69 139",
    ),
    "jacket": (
        SHIRT.replace("154", "125").replace("169", "129"),
        COLLAR.replace("156", "126") + " M45 54H115 M52 54H72V76H52Z M88 54H108V76H88Z M45 117H115",
    ),
    "sneaker": (
        SHOE,
        "M14 105H148 M51 77L65 67M61 80L75 71M70 84L84 75 M34 79L43 106M90 106L116 90",
    ),
    "loafer": (SHOE, "M14 108H148 M54 103Q63 80 79 76 M74 88L103 94 M70 91L99 97"),
    "boot": (
        "M20 31H82L85 78Q92 91 135 98Q151 101 149 120H70L62 114V120H17Z",
        "M16 111H146 M35 35H70L65 79Q54 88 40 80Z",
    ),
    "heel": ("M12 61L32 62Q78 116 111 93L152 112H87Q64 109 33 82L25 127H20Z", "M16 65L32 80"),
    "belt": ("M7 68H153V107H7Z", "M8 73H152 M8 102H152 M61 65H102V110H61Z M61 88H88 M47 68V107"),
    "bag": (
        "M20 56H140L149 145H11Z M49 56Q48 1 80 12Q112 1 111 56H102Q102 18 80 21Q58 18 58 56Z",
        "M20 60L36 91H124L140 60 M73 85H87V98H73Z M15 137H145",
    ),
    "tote": (
        "M21 56H139L130 158H30Z M49 56Q47 5 80 5Q113 5 111 56H102Q102 14 80 14Q58 14 58 56Z",
        "M51 56V133 M109 56V133 M28 147H132",
    ),
    "scarf": (
        "M27 29Q80 -4 131 30L113 69 132 140 92 155 77 91 65 166 26 156 47 63Z",
        "M27 29L113 69 M131 30L78 47 M47 63L88 76 M28 145L66 155M91 145L129 131",
    ),
}


@lru_cache(maxsize=256)
def garment(shape, color):
    path, details = SHAPES[shape]
    return f"""<g stroke-linejoin="round" stroke-linecap="round">
    <path d="{path}" fill="{COLORS[color]}" stroke="#30231e" stroke-opacity=".28"/>
    <path d="{path}" fill="url(#fold)"/>
    <path d="{details}" stroke="#271d19" stroke-opacity=".42" stroke-width="1.45" fill="none"/>
    <path d="{details}" transform="translate(0 1.4)" stroke="white" stroke-opacity=".26" fill="none"/></g>"""


def collage(look):
    coords = {
        "top": (12, 9, 1.08),
        "bottom": (35, 170, 1.16),
        "dress": (0, 57, 1.38),
        "layer": (195, 4, 1.03),
        "shoe": (197, 258, 0.98),
        "extra": (226, 187, 0.55),
    }
    if not any(i.slot == "layer" for i in look.items):
        coords["extra"] = (205, 63, 0.9)
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="740" height="780" viewBox="0 0 370 390"><defs><linearGradient id="fold"><stop stop-opacity=".14"/><stop offset=".23" stop-color="white" stop-opacity=".22"/><stop offset=".38" stop-opacity=".08"/><stop offset=".65" stop-color="white" stop-opacity=".16"/><stop offset=".85" stop-opacity=".12"/><stop offset="1" stop-opacity=".03"/></linearGradient></defs><rect width="370" height="390" fill="#f1eee7"/>'
    ]
    for item in look.items:
        x, y, s = coords[item.slot]
        svg.append(
            f'<g transform="translate({x} {y}) scale({s})">{garment(item.shape, item.color)}</g>'
        )
    return resvg_py.svg_to_bytes(svg_string="".join(svg) + "</svg>", skip_system_fonts=True)
