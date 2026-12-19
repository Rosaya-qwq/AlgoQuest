"""Permanent rule examples. These images never share a path with a group game."""

import threading

from PIL import Image, ImageDraw

from bot.services.mines_examples import CATALOG, FIELDS, ANNOTATED, Panel, indices
from bot.services.mines_render import RULES, CYAN, WHITE, _font, draw_clue, draw_flag, png_bytes, read_cached
from bot.services.paths import runtime_data_dir


TITLES = {
    "V": "普通计数",
    "Q": "方块",
    "M": "加权",
    "N": "黑灰差",
    "L": "偏差 1",
    "K": "马步",
    "X": "十字",
    "X'": "小十字",
    "W": "连续雷段",
    "W'": "最长雷段",
    "P": "雷段数",
    "E": "视野",
    "E'": "横竖视距差",
    "C": "连通",
    "T": "禁止三连",
    "T'": "必须三连",
    "D": "成对",
    "D'": "战舰",
    "S": "蛇形",
    "O": "边界",
    "B": "平衡",
    "A": "禁止马步",
    "H": "禁止横邻",
    "U": "禁止共边",
    "#": "逐格规则",
    "#'": "扩展逐格规则",
}

WIDTH = 1080
STEP = 76
HEADER = 202
ROW = 536
RED = "#ff8983"
MUTED = "#bbcad5"
LINE = "#30404b"
_lock = threading.Lock()


def _text(d, x, y, value, size, color=WHITE, *, anchor="mm", bold=False, limit=500):
    font = _font(size, bold, False)
    while font.getlength(value) > limit:
        size -= 1
        font = _font(size, bold, False)
    d.text((x, y), value, font=font, fill=color, anchor=anchor)


def _panel(d, label: str, panel: Panel, center: int, y: int):
    accent = RED if panel.invalid else CYAN
    left, top = center - 5 * STEP // 2, y + 80
    mines, focus = indices(panel.mines), indices(panel.focus)
    field = label in FIELDS
    colored = label in ("M", "N", "#", "#'")
    status = "不合法" if panel.invalid else "合法"
    _text(d, center, y + 39, f"{status}   {panel.title}", 30, accent, bold=True)
    for i in range(25):
        x0, y0 = left + (i % 5) * STEP, top + (i // 5) * STEP
        shade = colored and i % 2
        fill = "#4c4c4c" if shade else "#000000"
        if i in focus:
            if field and panel.invalid:
                fill = "#501f25"
            elif not colored:
                fill = "#114352"
        d.rectangle((x0, y0, x0 + STEP, y0 + STEP), fill=fill)
        if i in mines:
            draw_flag(d, x0 + STEP // 2, y0 + STEP // 2, STEP)
    for k in range(6):
        x0, y0 = left + k * STEP, top + k * STEP
        d.line((x0, top, x0, top + 5 * STEP), fill="#dbe4ea", width=2)
        d.line((left, y0, left + 5 * STEP, y0), fill="#dbe4ea", width=2)
    if field or colored:
        # Keep black/gray cells intact and outline the region instead.
        for i in focus:
            x0, y0 = left + (i % 5) * STEP, top + (i // 5) * STEP
            x1, y1 = x0 + STEP, y0 + STEP
            for adjacent, edge in (
                (i - 5, (x0, y0, x1, y0)),
                (i + 5, (x0, y1, x1, y1)),
                (i - 1 if i % 5 else -1, (x0, y0, x0, y1)),
                (i + 1 if i % 5 != 4 else -1, (x1, y0, x1, y1)),
            ):
                if adjacent not in focus:
                    d.line(edge, fill=accent if field else CYAN, width=5)
    for j, (coord, tag, value) in enumerate(panel.clues):
        (i,) = indices(coord)
        x0, y0 = left + (i % 5) * STEP, top + (i // 5) * STEP
        color = accent if not j else MUTED
        if not j:
            d.rectangle((x0 + 2, y0 + 2, x0 + STEP - 2, y0 + STEP - 2), outline=color, width=4)
        if tag:
            _text(d, x0 + STEP - 7, y0 + STEP - 7, tag, 19, color, bold=True, anchor="rb")
        draw_clue(
            d,
            x0 + STEP // 2 - (3 if tag else 0),
            y0 + STEP // 2 - (7 if tag else 0),
            STEP - 14 if tag else STEP,
            value,
            color,
            wall=(tag or label) == "W",
        )
    _text(d, center, y + 499, panel.note, 28, RED if panel.invalid else WHITE)


def draw_example(label: str) -> Image.Image:
    cases = CATALOG[label]
    rows = (len(cases) + 1) // 2
    height = HEADER + rows * ROW + 8
    image = Image.new("RGB", (WIDTH, height), "#080c10")
    d = ImageDraw.Draw(image)
    _text(d, 42, 52, f"[{label}]  {TITLES[label]}", 46, WHITE, anchor="lm", bold=True)
    _text(d, WIDTH - 42, 55, f"/mines example {label}", 27, MUTED, anchor="rm")
    _text(d, 42, 111, RULES[label], 32, WHITE, anchor="lm", limit=WIDTH - 84)
    draw_flag(d, 55, 163, 43)
    if label in FIELDS:
        guide = "红框标出违规处" + ("    ·    只在 UW 中出现" if label == "U" else "")
    elif label in ANNOTATED:
        guide = "看中间格的右下角标记，按该格规则读数"
    elif label in ("M", "N"):
        guide = "蓝线圈出计数范围"
    elif label in ("E", "E'"):
        guide = "蓝底为四向可见的其他安全格"
    else:
        guide = "蓝底为计数范围"
    _text(d, 84, 163, "黄旗为雷，其余安全    ·    " + guide, 25, MUTED, anchor="lm", limit=WIDTH - 110)
    for row in range(rows):
        y = HEADER + ROW * row
        d.line((40, y, WIDTH - 40, y), LINE, width=2)
        d.line((WIDTH // 2, y + 22, WIDTH // 2, y + ROW - 22), LINE, width=2)
        for col, panel in enumerate(cases[row * 2 : row * 2 + 2]):
            _panel(d, label, panel, WIDTH // 4 + col * WIDTH // 2, y)
    return image


def example_png(label: str) -> bytes:
    # Validate before forming any path. Only fixed single-rule labels are allowed.
    if label not in CATALOG:
        raise ValueError("Unknown example")
    path = runtime_data_dir() / "mines/examples" / (label + ".png")
    state = ("example-v2", label, RULES[label], TITLES[label], CATALOG[label])
    with _lock:
        if cached := read_cached(path, state):
            return cached
        with draw_example(label) as image:
            return png_bytes(image, path, state)
