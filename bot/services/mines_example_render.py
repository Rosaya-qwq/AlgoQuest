"""Shared mines reference images, independent of all group games."""

import threading

from PIL import Image, ImageDraw

from bot.services.mines_examples import ANNOTATED, CATALOG, CLUES, FIELDS, Panel, indices
from bot.services.mines_render import (
    BLUE, CHECKER, CYAN, RULES, WHITE, _font, draw_clue, draw_flag, labels, png_bytes, read_cached,
)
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
        bounds = (x0, y0, x0 + STEP - 1, y0 + STEP - 1)
        d.rectangle(bounds, fill=CHECKER[i % 2])
        if i in focus:
            if field and panel.invalid:
                d.rectangle(bounds, fill=(165, 52, 65, 128))
            elif not colored:
                d.rectangle(bounds, fill=BLUE)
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
    d = ImageDraw.Draw(image, "RGBA")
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


# U is available only as +UW. Keep combinations and per-cell modes as
# examples so the reference stays readable on a phone.
CLUE_MODES = tuple(CLUES)
FIELD_MODES = tuple(label for label in FIELDS if label != "U")
MODE_EXAMPLES = ("+QE", "+LM", "+UW", "#", "#'", "&Q", "&'Q")


def _mode_sections():
    def rows(codes):
        return tuple(
            (code, tuple((key, TITLES[key], RULES[key]) for key in labels(code)))
            for code in codes
        )

    return (
        ("线索规则", "八格包含斜角，四向指上下左右", CYAN, rows(CLUE_MODES)),
        ("场地规则", "单独选用时，数字按 V 计算", "#90edb1", rows(FIELD_MODES)),
        ("组合与逐格示例", "+QE 可写成 QE 或 EQ，U 只在 +UW 中出现", "#ffda79", rows(MODE_EXAMPLES)),
    )


def draw_modes() -> Image.Image:
    header, band, line, gap = 186, 78, 48, 25
    sections = _mode_sections()

    def row_height(parts):
        return 12 + line * len(parts)

    height = header + sum(
        band + sum(row_height(parts) for _, parts in rows) + gap for _, _, _, rows in sections
    )
    image = Image.new("RGB", (WIDTH, height), "#080c10")
    d = ImageDraw.Draw(image)
    left, right = 42, WIDTH - 42
    _text(d, left, 57, "扫雷模式一览", 54, bold=True, anchor="lm")
    _text(d, left, 133, "开局", 30, MUTED, anchor="lm")
    _text(d, 127, 133, "/mines Q 5x5", 32, bold=True, anchor="lm")
    _text(d, 420, 133, "看示例", 30, MUTED, anchor="lm")
    _text(d, 535, 133, "/mines example Q", 32, bold=True, anchor="lm")
    # A miniature valid board uses the same flag, checker and digits as play.
    step = 44
    for i, cell in enumerate(("1", "f", "2", "1", "2", "f", "0", "1", "1")):
        r, c = divmod(i, 3)
        x, y = right - (3 - c) * step, 26 + r * step
        d.rectangle((x, y, x + step, y + step), fill=CHECKER[i % 2], outline="#acb6bf", width=1)
        if cell == "f":
            draw_flag(d, x + step // 2, y + step // 2, step)
        else:
            draw_clue(d, x + step // 2, y + step // 2, step, cell, WHITE)
    y = header
    for title, guide, accent, rows in sections:
        d.rectangle((left, y, right, y + band - 1), fill="#16222d")
        d.rectangle((left, y, left + 6, y + band - 1), fill=accent)
        _text(d, left + 26, y + band // 2, title, 36, accent, anchor="lm", bold=True)
        _text(d, right - 22, y + band // 2, guide, 28, "#d5dfe8", anchor="rm", limit=680)
        y += band
        for code, parts in rows:
            _text(d, 97, y + row_height(parts) // 2, code, 37, accent, bold=True, limit=104)
            for i, (key, name, description) in enumerate(parts):
                cy = y + 6 + i * line + line // 2
                title = f"[{key}]  {name}" if len(parts) > 1 else name
                _text(d, 176, cy, title, 30, bold=True, anchor="lm", limit=192)
                _text(d, 388, cy, description, 30, "#e1e9f1", anchor="lm", limit=right - 388)
            y += row_height(parts)
            d.line((left, y, right, y), fill="#24303a", width=1)
        y += gap
    return image


def mode_png() -> bytes:
    path = runtime_data_dir() / "mines/mode.png"
    state = ("mode-v1", _mode_sections())
    with _lock:
        if cached := read_cached(path, state):
            return cached
        with draw_modes() as image:
            return png_bytes(image, path, state)


def example_png(label: str) -> bytes:
    # Validate before forming any path. Only fixed single-rule labels are allowed.
    if label not in CATALOG:
        raise ValueError("Unknown example")
    path = runtime_data_dir() / "mines/examples" / (label + ".png")
    state = ("example-v3", label, RULES[label], TITLES[label], CATALOG[label])
    with _lock:
        if cached := read_cached(path, state):
            return cached
        with draw_example(label) as image:
            return png_bytes(image, path, state)
