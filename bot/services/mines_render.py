"""Draw only public clues, plus a separate optional proof by counterexample."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache, partial
import hashlib
from io import BytesIO
from pathlib import Path
import re
import tempfile

from PIL import Image, ImageDraw, ImageFont, PngImagePlugin

from bot.services import image_cache
from bot.services.paths import runtime_data_dir

RULES = {
    "V": "周围八格的雷数",
    "M": "周围八格中，灰格的雷算两颗",
    "N": "周围八格中，黑格与灰格雷数之差的绝对值",
    "L": "显示值比实际值大 1 或小 1",
    "W": "周围八格围成一圈，分别列出各段连续雷的长度",
    "W'": "周围八格围成一圈，取最长连续雷段的长度",
    "P": "周围八格围成一圈，统计连续雷段数",
    "X": "统计上下左右各两格内的雷",
    "X'": "只统计上下左右紧邻的四格",
    "E": "四向可见的安全格总数，含自身，遇雷停止",
    "E'": "横竖视距之差，箭头指示较长的轴，遇雷停止",
    "K": "统计走一步国际象棋马能到达的格子里的雷",
    "MX": "上下左右各两格内，灰格的雷算两颗",
    "NX": "上下左右各两格内，黑格与灰格雷数之差的绝对值",
    "MN": "周围八格中，黑格雷数与灰格雷数两倍之差的绝对值",
    "LM": "周围八格中灰雷算两颗，显示值比总数大 1 或小 1",
    "Q": "每个 2×2 区域至少有一颗雷",
    "C": "所有雷沿八个方向连成一片",
    "T": "横、竖、斜方向都不能有连续三颗雷",
    "T'": "每颗雷都属于至少一段横、竖或斜向的三连雷",
    "O": "安全格四向连通，所有雷都能沿雷四向走到边界",
    "D": "每颗雷与且仅与一颗雷共边",
    "D'": "雷组成长 1–4 的直船，船间不能接触，含斜角",
    "S": "所有雷组成一条四向相连、无分叉的蛇",
    "B": "所有行和列的雷数相等",
    "A": "两颗雷之间不能相距一个马步",
    "H": "雷不能左右相邻",
    "U": "雷不能上下左右相邻",
    "#": "每格右下角的字母指定这格的提示规则",
    "#'": "每格按右下角的规则读数，两个字母表示组合",
}


def rules_text() -> str:
    return (
        "用 /mines [规则] [尺寸] [题号]，例如 /mines QM 5x5。\n"
        "场地规则默认搭配 V。QM 同时使用 Q 和 M，&Q 叠加 Q 和 #，&'D' 叠加 D' 和 #'。"
        "U 只出现在 +UW 中。? 为无数字的安全格。\n"
        + "\n".join(f"[{key}] {desc}" for key, desc in RULES.items())
    )


def labels(rule: str) -> list[str]:
    if rule.startswith("+"):
        return re.findall(r"[A-Z]'?", rule)
    if rule.startswith("&"):
        return [rule[2:], "#'"] if rule.startswith("&'") else [rule[1:], "#"]
    return [rule]


def record_label(rule: str, n: int, mines: int, pid: int, colored: bool) -> str:
    tags = "".join(f"[{key}]" for key in labels(rule)) + ("[@c]" if colored else "")
    return f"{tags}{n}x{n}-{mines}-{pid}"


def visible_rules(board: Board) -> list[str]:
    rules = labels(board.rule)
    pair = "".join(rules)
    if pair in RULES and len(rules) > 1:
        return [pair]
    if any(key.startswith("#") for key in rules):
        for token in board.cells:
            tag = token.partition(":")[2]
            if tag and tag not in rules:
                rules.append(tag)
    elif all(key in {"Q", "C", "T", "T'", "O", "D", "D'", "S", "B", "A", "H", "U"} for key in rules):
        rules.append("V")
    return rules


def coordinate(i: int, n: int) -> str:
    return f"{chr(65+i%n)}{i//n+1}"


@dataclass(frozen=True)
class Board:
    rule: str
    n: int
    pid: int
    mines: int
    colored: bool
    cells: tuple[str, ...]

    @property
    def opened(self) -> int:
        return len(self.cells) - self.cells.count(".") - self.cells.count("f")

    @property
    def complete(self) -> bool:
        return self.opened + self.mines == self.n**2


@lru_cache(maxsize=64)
def _font(size: int, bold: bool, digits: bool):
    if digits:
        name = "Lato-Semibold.ttf" if bold else "Lato-Regular.ttf"
        path = Path("/usr/share/fonts/truetype/lato") / name
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    from bot.services.ranklist import _load_font

    return _load_font(size, bold=bold)


WHITE = "#ffffff"
YELLOW = "#ffff00"
CYAN = "#62edff"


def _text(d, x, y, value, height, color=WHITE, *, anchor="mm", bold=False, digits=False):
    font = _font(int(height), bold, digits)
    d.text((x, y), str(value), fill=color, font=font, anchor=anchor)


def draw_flag(d, x, y, s):
    line = max(3, round(s / 22))
    x0, y0 = x - round(s * 0.17), y - round(s * 0.29)
    pole = round(s * 0.07)
    d.rectangle((x0, y0, x0 + pole, y + round(s * 0.29)), outline=YELLOW, width=line)
    a = x0 + pole
    d.line(
        [(a, y0 + 1), (x + round(s * 0.25), y - round(s * 0.13)), (a, y + round(s * 0.03))],
        fill=YELLOW,
        width=line,
        joint="curve",
    )


def draw_clue(d, cx, cy, step, clue, color, *, wall=False):
    text = partial(_text, d)
    if clue.startswith(("V", "H")):
        vertical = clue[0] == "V"
        stroke = 5 if step >= 84 else 3
        ax, ay = (cx - step * 0.2, cy) if vertical else (cx, cy - step * 0.2)
        for sign in (-1, 1):
            end = sign * step * 0.20

            def point(a, b):
                return (ax + b, ay + a) if vertical else (ax + a, ay + b)

            tip = point(end, 0)
            d.line([point(0, 0), tip], fill=color, width=stroke)
            d.line(
                [point(0.57 * end, -step * 0.09), tip, point(0.57 * end, step * 0.09)],
                fill=color,
                width=stroke,
            )
        text(
            cx + step * 0.12 * vertical,
            cy + step * 0.13 * (not vertical),
            clue[1:],
            step * 0.47,
            color,
            digits=True,
            bold=True,
        )
    elif len(clue) > 1 and wall:
        for j, ch in enumerate(clue):
            dx = (j % 2 - 0.5) * step * 0.36 if j != 2 or len(clue) == 4 else 0
            dy = (j // 2 - 0.5) * step * 0.36 if len(clue) > 2 else 0
            text(cx + dx, cy + dy, ch, step * 0.38, color, digits=True, bold=True)
    else:
        text(cx, cy, clue, step * (0.55 if len(clue) > 1 else 0.65), color, digits=True, bold=True)


def draw_board(board: Board, witness: str = "", target: int = -1, *, hint: str = "") -> Image.Image:
    n = board.n
    step = (700 // n) // 2 * 2
    width = 864
    size = step * n
    left = (width - size) // 2
    rules = labels(board.rule)
    shown = visible_rules(board)
    top = 178 + 38 * (len(shown) - 1)
    bottom = top + size
    image = Image.new("RGB", (width, bottom + 118), "black")
    d = ImageDraw.Draw(image)

    text = partial(_text, d)
    flag = partial(draw_flag, d)

    if hint:
        text(36, 44, f"提示    {coordinate(target,n)} {hint}", 37, YELLOW, anchor="lm", bold=True)
        text(width - 36, 44, f"共 {board.mines} 颗雷", 29, anchor="rm", bold=True)
    elif witness:
        label = "是雷" if witness[target] == "*" else "安全"
        text(36, 44, f"反例    {coordinate(target,n)} {label}", 37, CYAN, anchor="lm", bold=True)
        text(width - 36, 44, f"共 {board.mines} 颗雷", 29, anchor="rm", bold=True)
    else:
        text(36, 44, f"雷数   {board.mines}", 34, anchor="lm", bold=True)
        flags = board.mines if board.complete else board.cells.count("f")
        flag(width - 376, 44, 52)
        text(
            width - 36,
            44,
            f"剩余雷 / 未知格    {board.mines-flags} / {n*n-board.opened-flags}",
            25,
            anchor="rm",
            bold=True,
        )
    for j, key in enumerate(shown):
        text(36, 93 + 38 * j, f"[{key}]  {RULES[key]}", 26, anchor="lm", bold=True)
    for k in range(n):
        pos = step * k + step // 2
        text(left + pos, top - 34, chr(65 + k), 34, digits=True)
        text(left - 36, top + pos, k + 1, 34, digits=True)
    for i, token in enumerate(board.cells):
        row, col = divmod(i, n)
        x, y = left + step * col, top + step * row
        shade = board.colored and (row + col) % 2
        if shade:
            d.rectangle((x, y, x + step, y + step), fill="#4c4c4c")
        cx, cy = x + step // 2, y + step // 2
        if token == "f" or (token == "." and (board.complete or (witness and witness[i] == "*"))):
            flag(cx, cy, step)
        elif token == ".":
            if witness:
                radius = step // 10
                d.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=CYAN)
        elif token == "?":
            text(cx, cy, "?", 0.63 * step, "#a6a6a6" if shade else "#808080", digits=True)
        else:
            clue, _, tag = token.partition(":")
            color = ("#a6a6a6" if shade else "#808080") if board.complete else WHITE
            if tag:
                text(x + step - 6, y + step - 6, tag, 0.227 * step, color, anchor="rb", digits=True)
                cy -= int(step * 0.05)
            draw_clue(d, cx, cy, step, clue, color, wall=tag == "W" or "W" in rules)
        if i == target:
            if hint:
                color = "#706725" if shade else "#383300"
                d.rectangle((x + 3, y + 3, x + step - 3, y + step - 3), fill=color)
                text(cx, cy, "*" if hint == "是雷" else "·", step * 0.7, YELLOW, bold=True)
            d.rectangle((x + 5, y + 5, x + step - 5, y + step - 5), outline=YELLOW if hint else CYAN, width=6)
    for k in range(n + 1):
        a = step * k
        d.line((left + a, top, left + a, bottom), fill=WHITE, width=3)
        d.line((left, top + a, left + size, top + a), fill=WHITE, width=3)
    label = record_label(board.rule, n, board.mines, board.pid, board.colored)
    text(36, bottom + 62, f"★  {label}", 27, anchor="lm", bold=True)
    if hint:
        text(width - 36, bottom + 62, "黄框为提示，尚未落子", 24, YELLOW, anchor="rm", bold=True)
    elif witness:
        text(width - 36, bottom + 62, "黄旗为雷   蓝点安全", 26, CYAN, anchor="rm", bold=True)
    else:
        text(
            width - 36,
            bottom + 62,
            "Perfect clear!" if board.complete else f"已开   {board.opened} / {n*n-board.mines}",
            27,
            YELLOW,
            anchor="rm",
            bold=True,
        )
    return image


def _state_id(state: tuple) -> str:
    return hashlib.sha256(repr(("mines-v4", state)).encode()).hexdigest()


def read_cached(path: Path, state: tuple) -> bytes | None:
    if path.is_symlink() or not path.is_file():
        return None
    try:
        data = path.read_bytes()
        with Image.open(BytesIO(data)) as im:
            if im.info.get("state") != _state_id(state):
                return None
            im.verify()
        image_cache.touch(path)
        return data
    except (OSError, ValueError, SyntaxError):
        return None


def render(
    board: Board,
    witness: str = "",
    target: int = -1,
    *,
    hint: str = "",
    cache: Path | None = None,
    state: tuple | None = None,
) -> bytes:
    # A group's current board owns one stable filename. Overlays and finished
    # games only travel as bytes, so a later move cannot replace a pending reply.
    if cache is not None and (state is None or witness or hint or board.complete):
        raise ValueError("Only active positions may be cached")
    with draw_board(board, witness, target, hint=hint) as image:
        return png_bytes(image, cache, state)


def png_bytes(image: Image.Image, cache: Path | None, state: tuple | None) -> bytes:
    info = PngImagePlugin.PngInfo()
    if cache is not None:
        if cache.is_symlink() or state is None:
            raise OSError("Invalid cache link or state")
        info.add_text("state", _state_id(state))
    buf = BytesIO()
    image.save(buf, format="PNG", pnginfo=info)
    content = buf.getvalue()
    if cache is not None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=cache.parent, suffix=".tmp", delete=False) as tmp:
            pending = Path(tmp.name)
            try:
                tmp.write(content)
            except OSError:
                pending.unlink(missing_ok=True)
                raise
        try:
            pending.replace(cache)
        finally:
            pending.unlink(missing_ok=True)
    return content


def rank_image(
    title: str,
    rows: list[tuple[int, str, int]],
    names: dict[str, str],
    avatars: dict[str, Image.Image],
    page: int,
    pages: int,
) -> bytes:
    """One bounded page, with the same typography and avatars as the AQ board."""
    from bot.services import ranklist as ui

    width = 930
    height = 216 + max(len(rows), 1) * 88
    image = Image.new("RGB", (width, height), ui.BG)
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((20, 20, width - 20, height - 20), radius=22, fill=ui.CARD)
    d.rectangle((20, 20, width - 20, 26), fill=ui.BLUE)
    d.rectangle((20, 27, width - 20, 32), fill=ui.AMBER)
    title_font = ui._load_font(34, bold=True)
    label = ui._load_font(20)
    value = ui._load_font(27, bold=True)
    name_font = ui._load_font(24, bold=True)
    ui._draw_text(d, (49, 45), title, title_font, ui.TEXT)
    d.text((width - 52, 70), f"{page} / {pages}", font=label, fill=ui.MUTED, anchor="rm")
    for x, heading, anchor in [(98, "名次", "mm"), (251, "玩家", "lm"), (width - 72, "完成题数", "rm")]:
        d.text((x, 122), heading, font=label, fill=ui.MUTED, anchor=anchor)
    if not rows:
        d.text((width // 2, 190), "暂无参与记录", font=name_font, fill=ui.MUTED, anchor="mm")
    for i, (rank, uid, count) in enumerate(rows):
        y = 189 + i * 88
        d.rounded_rectangle(
            (42, y - 39, width - 42, y + 39), radius=13, fill=(248, 250, 252), outline=ui.BORDER
        )
        color = {1: ui.AMBER, 2: (92, 116, 146), 3: (180, 83, 9)}.get(rank, ui.TEXT)
        d.text((98, y), str(rank), font=value, fill=color, anchor="mm")
        avatar = avatars.get(uid)
        if avatar is not None:
            image.paste(avatar, (158, y - 30), avatar)
        else:
            d.ellipse((158, y - 30, 218, y + 30), fill=ui.GREEN_BG, outline=ui.BORDER)
            d.text((188, y), "U", font=value, fill=ui.TEAL, anchor="mm")
        name = names.get(uid) or "未知昵称"
        if name == f"用户 {uid}":
            name = "未知昵称"
        suffix = f"（{uid}）"
        name = ui._fit_text(d, name, name_font, int(485 - d.textlength(suffix, font=name_font)))
        ui._draw_text(d, (251, y - 20), name + suffix, name_font, ui.TEXT)
        d.text((width - 72, y), str(count), font=value, fill=ui.BLUE, anchor="rm")
    ui._draw_text(d, (51, height - 63), "通关时，每位成功报过格的玩家各记一题。", label, ui.MUTED)
    return ui.png_bytes(image)
