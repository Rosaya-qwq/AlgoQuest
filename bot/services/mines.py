"""One cooperative mines game per bot and group. Chat supplies claims, never state."""

from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass
import hashlib
from pathlib import Path
import random
import re
import sqlite3
import subprocess
import threading
import unicodedata

from bot.services.mines_examples import CATALOG
from bot.services.mines_example_render import example_png, mode_png
from bot.services.paths import PROJECT_ROOT, runtime_data_dir
from bot.services.mines_render import RULES, Board, coordinate, read_cached, record_label, render, rules_text

ASSETS = PROJECT_ROOT / "build/mines"
BOARD_STYLE = ("checkerboard-v2", tuple(RULES.items()))
_slots = threading.BoundedSemaphore(2)
_locks = [threading.Lock() for _ in range(64)]
HELP = """群扫雷 · /mines 简写 /min
/mines  查看本群当前局。空闲时随机抽规则、边长、题目
/mines mode（mod）查看模式一览图
/mines V 或 /mines QM  限定规则，组合可省略 +
/mines 5x5 或 /mines V 5x5  限定尺寸
/min 8H 7D  多选看范围，坐标连写，不和报格混用
蓝色标出所选线索自身和范围，绿色标出影响所选空格的线索，重叠处为蓝绿色。
已完成的线索和问号显示为灰色。选中已标雷或问号格无效果。
E 和 E' 只高亮自身和四向连续的已知安全格。
/mines D 3 .  报安全格，也可写 3 D .
/mines 4 C *  报雷，也可写 C 4 *
/mines 2B. C4*  混报安全格和雷，也可写 D3 E3 . C4 *
开局、重置和提交通过后，单条线索能确定的格子会自动揭晓或标雷，直到需要你继续推理。
剩余雷数为 0 或等于未知格数时自动完成全盘。
列 A–H，行 1–8，坐标可连写。重复格子会跳过，同一格只看第一次。? 表示无数字的安全格。
/mines hint（hin）高亮一格，/mines rules（rul）规则表
/mines example E'（/min exa E'）查看单条规则的正反例，可用 V/Q/E' 分开看
/mines reset（res）重置本题，/mines giveup（giv）结束本局
/mines rank（ran）本群完成榜，超管看跨群总榜
通关时成功报过格的每人加一题。只看提示、重复报格不算参与。
/mines help（hel）查看帮助。开新题前请先通关或放弃。"""
RANK_COMMANDS = {"rank", "ran", "ranklist", "排行榜"}
SUBCOMMANDS = {
    "hint": "hint",
    "hin": "hint",
    "提示": "hint",
    "mode": "mode",
    "mod": "mode",
    "模式": "mode",
    "rules": "rules",
    "rul": "rules",
    "规则": "rules",
    "reset": "reset",
    "res": "reset",
    "重置": "reset",
    "giveup": "giveup",
    "giv": "giveup",
    "放弃": "giveup",
    "example": "example",
    "exa": "example",
    "示例": "example",
    "help": "help",
    "hel": "help",
    "帮助": "help",
}


class InvalidMove(ValueError):
    """Input errors safe to display in chat."""


@dataclass(frozen=True)
class Puzzle:
    rule: str
    size: int
    pid: int
    mines: int
    tokens: str
    colored: bool

    @property
    def initial(self) -> str:
        return "".join("o" if ch.isupper() else "." for ch in self.tokens)


@dataclass(frozen=True)
class Result:
    status: str
    board: Board
    progress: str
    target: int
    witness: str


@dataclass(frozen=True)
class Reply:
    message: str
    image: bytes | None = None
    summary: str = "扫雷棋盘"
    accepted: bool = False
    extra_images: tuple[tuple[str, bytes], ...] = ()


def _bank():
    return closing(sqlite3.connect((ASSETS / "bank.sqlite3").as_uri() + "?mode=ro", uri=True))


def _rule(label: str) -> str:
    label = label.upper().replace("’", "'").replace("′", "'")
    choices = [label]
    pair = re.fullmatch(r"\+?([A-Z]'?)([A-Z]'?)", label)
    if pair:
        a, b = pair.groups()
        choices = ["+" + a + b, "+" + b + a]
    with _bank() as db:
        for candidate in choices:
            if db.execute("SELECT 1 FROM policies WHERE rule=?", (candidate,)).fetchone():
                return candidate
    raise InvalidMove("题库中没有这个规则。")


def select_puzzle(rule: str | None = None, size: int | None = None) -> Puzzle:
    """Choose rule, size, then record uniformly from the permitted choices."""
    with _bank() as db:
        if rule is None:
            rule = db.execute("SELECT rule FROM policies ORDER BY random() LIMIT 1").fetchone()[0]
        if size is None:
            size = random.randint(5, 8)
        row = db.execute(
            "SELECT * FROM puzzles WHERE rule=? AND size=? ORDER BY random() LIMIT 1", (rule, size)
        ).fetchone()
        if row:
            return Puzzle(*row)
    raise InvalidMove("题库中没有匹配的题，请检查规则和边长。")


def load_puzzle(rule: str, size: int, pid: int) -> Puzzle:
    """Restore a saved record. A chat command never supplies this key."""
    with _bank() as db:
        row = db.execute(
            "SELECT * FROM puzzles WHERE rule=? AND size=? AND pid=?", (rule, size, pid)
        ).fetchone()
    if not row:
        raise InvalidMove("题库中找不到当前局，请先放弃后再开局。")
    return Puzzle(*row)


def judge(
    p: Puzzle,
    progress: str,
    action: str,
    indices: tuple[int, ...] = (),
    *,
    claims: dict[int, str] | None = None,
) -> Result:
    if action == "batch":
        if not claims or indices or any(v not in {"o", "f"} for v in claims.values()):
            raise ValueError("Invalid mines batch")
        args = tuple(f"{value}{i}" for i, value in claims.items())
    else:
        if claims is not None:
            raise ValueError("Unexpected claims")
        claims = {i: "f" if action == "mine" else "o" for i in indices}
        args = indices
    request = " ".join(map(str, (p.rule, p.size, p.mines, p.tokens, progress, action, *args)))
    # Only the hint path needs scores. Claims are checked by pure feasibility.
    if action == "hint":
        with _bank() as db:
            row = db.execute("SELECT weights FROM policies WHERE rule=?", (p.rule,)).fetchone()
            if not row:
                raise RuntimeError("Missing hint model")
            request += " " + row[0]
    response = subprocess.run(
        [ASSETS / "minevar_judge"],
        input=request + "\n",
        capture_output=True,
        text=True,
        timeout=8,
        check=True,
    ).stdout.split()
    status, at, layout, state, *cells = response
    target = int(at)
    expected = list(progress)
    outcomes = {
        "open": {"board"},
        "show": {"board"},
        "hint": {"safe", "mine", "none"},
        "batch": {"accepted", "rejected"},
    }
    if status not in outcomes.get(action, {"accepted", "counterexample"}):
        raise RuntimeError("Unexpected mines verdict")
    if status == "accepted":
        for i, kind in claims.items():
            expected[i] = kind
    if len(cells) != p.size**2 or len(state) != len(expected) or set(state) - set("of."):
        raise RuntimeError("Invalid mines progress")
    automatic = action == "open" or (action == "batch" and status == "accepted")
    for i, (wanted, actual, cell) in enumerate(zip(expected, state, cells)):
        if actual != wanted and not (automatic and wanted == "."):
            raise RuntimeError("Unexpected change to mines progress")
        if (cell if cell in {".", "f"} else "o") != actual:
            raise RuntimeError("Mismatched clue state")
        if actual != "." and (actual == "f") != (p.tokens[i] == "f"):
            raise RuntimeError("Mines progress disagrees with verified layout")
    if status == "rejected" and target not in claims:
        raise RuntimeError("Unknown rejected claim")
    if status == "counterexample":
        if (
            target not in claims
            or len(layout) != p.size**2
            or set(layout) - set(".*")
            or layout.count("*") != p.mines
            or (layout[target] == "*") != (claims[target] == "o")
            or any(k != "." and (k == "f") != (v == "*") for k, v in zip(state, layout))
        ):
            raise RuntimeError("Invalid counterexample")
    elif layout != "-":
        raise RuntimeError("Unexpected layout")
    board = Board(p.rule, p.size, p.pid, p.mines, bool(p.colored), tuple(cells))
    return Result(status, board, state, target, layout if layout != "-" else "")


def _opening(puzzle: Puzzle) -> tuple[Puzzle, Result]:
    """Stop at the first playable position, before rendering, saving or scoring."""
    result = judge(puzzle, puzzle.initial, "open")
    if not result.board.complete:
        return puzzle, result

    # Keep the selected rule and size and sample without replacement.
    with _bank() as bank:
        rows = bank.execute(
            "SELECT * FROM puzzles WHERE rule=? AND size=? AND pid<>? ORDER BY random()",
            (puzzle.rule, puzzle.size, puzzle.pid),
        )
        for row in rows:
            candidate = Puzzle(*row)
            result = judge(candidate, candidate.initial, "open")
            if not result.board.complete:
                return candidate, result
    raise InvalidMove("这个规则和尺寸的题都会自动解完，请换个规则或尺寸。")


def _index(token: str, n: int) -> int:
    x, y = ord(token[0]) - 65, int(token[1]) - 1
    if max(x, y) >= n:
        raise InvalidMove(f"{token} 超出了 {n}×{n} 棋盘。")
    return y * n + x


def _claims(parts: list[str], n: int, progress: str) -> dict[int, str]:
    claims = {}
    for part in parts:
        i = _index(part[:2], n)
        if progress[i] != "." or i in claims:
            continue
        claims[i] = "f" if part[2] == "*" else "o"
    return claims


def _parse(text: str) -> tuple[str, list[str]]:
    if len(text) > 320:
        raise InvalidMove("指令过长。")
    text = unicodedata.normalize("NFKC", text).strip().lower()
    if not text:
        return "board", []
    command, *args = text.split(maxsplit=1)
    if SUBCOMMANDS.get(command) == "example":
        if not args:
            return "example", []
        raw = args[0].upper().replace("’", "'").replace("′", "'")
        names = list(dict.fromkeys(part.strip() for part in raw.split("/")))
        if len(names) == 1 and (pair := re.fullmatch(r"\+?([A-Z]'?)([A-Z]'?)", names[0])):
            a, b = pair.groups()
            if a in CATALOG and b in CATALOG:
                raise InvalidMove(f"示例只支持单条规则。用 /mines example {a}/{b} 分开看。")
        if len(names) > 3 or any(name not in CATALOG for name in names):
            raise InvalidMove("示例只支持单条规则。用 /mines example V/Q/E' 分开看，一次最多 3 条。")
        return "example", names
    if text in SUBCOMMANDS:
        return SUBCOMMANDS[text], []
    raw = text.upper().replace(",", " ")
    parts = raw.split()
    if parts and all(re.fullmatch(r"[A-H][1-8]|[1-8][A-H]", part) for part in parts):
        names = [part if part[0].isalpha() else part[::-1] for part in parts]
        return "select", list(dict.fromkeys(names))
    if "." in text or "*" in text:
        # A marker applies to the preceding run. Preserve order and duplicates
        # until the board size and already-open squares can be checked.
        # A separate marker still applies to the whole group ("A1 B2 .").
        # An attached marker after a bare selection ("A1 B2.") is ambiguous.
        marked = []
        start = 0
        for match in re.finditer(r"[.*]", raw):
            group = raw[start : match.start()]
            words = group.split()
            coords = "".join(words)
            if len(coords) > 2 and len(words) > 1 and not group[-1].isspace():
                raise InvalidMove("选中和报格不能混用。批量报格可写 A1. B2. 或 A1 B2 .")
            if not re.fullmatch(r"(?:[A-H][1-8]|[1-8][A-H])+", coords):
                raise InvalidMove("每组需要一个或多个坐标，末尾用 . 报安全或 * 报雷。")
            for i in range(0, len(coords), 2):
                pair = coords[i : i + 2]
                marked.append((pair if pair[0].isalpha() else pair[::-1]) + match.group())
            start = match.end()
        if raw[start:].strip():
            raise InvalidMove("选中和报格不能混用。报格请在末尾加 . 或 *。")
        return "batch", marked
    return "board", text.split()


def _selector(args: list[str]) -> tuple[str | None, int | None]:
    fields = list(args)
    rule = _rule(fields.pop(0)) if fields and not fields[0][0].isdecimal() else None
    size = None
    if fields and re.fullmatch(r"([5-8])(?:[xX×]\1)?", fields[0]):
        size = int(fields.pop(0)[0])
    if fields:
        raise InvalidMove("开局只能指定规则和边长，例如 /min QM 5x5。")
    return rule, size


@contextmanager
def _games():
    folder = runtime_data_dir() / "mines"
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "games.sqlite3")) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS games (
                scope TEXT PRIMARY KEY, rule TEXT, size INTEGER, pid INTEGER,
                progress TEXT, image TEXT, active INTEGER);
            CREATE TABLE IF NOT EXISTS contributors (
                scope TEXT REFERENCES games(scope) ON DELETE CASCADE,
                uid TEXT NOT NULL, PRIMARY KEY(scope,uid)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS scores (
                scope TEXT NOT NULL, uid TEXT NOT NULL, solved INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(scope,uid)) WITHOUT ROWID;
        """
        )
        yield db


def ranking(bot: str, group: str | None) -> list[tuple[int, str, int]]:
    """One counter per group and player. Only the plugin may select the global scope."""
    if not bot.isdecimal() or (group is not None and not group.isdecimal()):
        raise ValueError("Invalid rank scope")
    scope = f"{bot}:group:" + (group if group is not None else "*")
    with _games() as db:
        return db.execute(
            """
            SELECT RANK() OVER (ORDER BY SUM(solved) DESC), uid, SUM(solved)
            FROM scores WHERE scope GLOB ? GROUP BY uid
            ORDER BY SUM(solved) DESC, CAST(uid AS INTEGER)
        """,
            (scope,),
        ).fetchall()


def active_records(bot: str) -> dict[str, str]:
    if not bot.isdecimal():
        raise ValueError("Invalid bot")
    with _games() as db:
        rows = db.execute(
            "SELECT scope,rule,size,pid FROM games WHERE active=1 AND scope GLOB ?", (f"{bot}:group:*",)
        ).fetchall()
    if not rows:
        return {}
    records = {}
    with _bank() as bank:
        for scope, rule, n, pid in rows:
            mines, colored = bank.execute(
                "SELECT mines,colored FROM puzzles WHERE rule=? AND size=? AND pid=?", (rule, n, pid)
            ).fetchone()
            records[scope.split(":")[-1]] = record_label(rule, n, mines, pid, colored)
    return records


def _credit_move(db: sqlite3.Connection, key: str, uid: str) -> None:
    db.execute("INSERT OR IGNORE INTO contributors VALUES (?,?)", (key, uid))
    db.execute("INSERT OR IGNORE INTO scores(scope,uid) VALUES (?,?)", (key, uid))


def _play(key: str, uid: str, action: str, args: list[str]) -> Reply:
    path = runtime_data_dir() / "mines/rendered" / (hashlib.sha256(key.encode()).hexdigest() + ".png")
    with _games() as db:
        saved = db.execute(
            "SELECT rule,size,pid,progress FROM games WHERE scope=? AND active=1", (key,)
        ).fetchone()
        if action == "giveup":
            if not saved:
                return Reply("本群没有进行中的扫雷。")
            with db:
                db.execute("DELETE FROM games WHERE scope=?", (key,))
            path.unlink(missing_ok=True)
            return Reply(f"本群已放弃 {saved[0]} {saved[1]}×{saved[1]} 第 {saved[2]} 题。")
        claims = None
        selector = _selector(args) if action == "board" else None
        if not saved:
            if selector is None:
                return Reply("本群还没有进行中的题目。发送 /mines 开局。")
            puzzle = select_puzzle(*selector)
        else:
            rule, size, pid, progress = saved
            if action == "batch":
                claims = _claims(args, size, progress)
                if not claims:
                    return Reply("提交的格子全部重复。")
            if action == "select":
                selected = tuple(_index(token, size) for token in args)
            if selector is not None:
                cached = read_cached(path, (BOARD_STYLE, *saved))
                if cached is not None:
                    return Reply(_resume_text(bool(args)), cached)
            puzzle = load_puzzle(rule, size, pid)
            if action == "select":
                board = judge(puzzle, progress, "show").board
                active = tuple(i for i in selected if board.cells[i] not in {"f", "?"})
                if not active:
                    image = read_cached(path, (BOARD_STYLE, *saved)) or render(board)
                    return Reply("已标雷和问号格没有可选范围。", image)
                names = "、".join(coordinate(i, size) for i in active)
                return Reply(f"已选中 {names}", render(board, selected=active), "扫雷范围")
        if not saved or action == "reset":
            puzzle, result = _opening(puzzle)
        else:
            result = judge(puzzle, progress, "show" if action == "board" else action, claims=claims)
        n = puzzle.size
        if result.status == "rejected":
            cell = coordinate(result.target, n)
            position = next(i for i, part in enumerate(args, 1) if part[:2] == cell)
            return Reply(f"第 {position} 格 {cell} 有误。")
        if action == "hint":
            if result.status == "none":
                return Reply("当前没有找到可确定的下一步。")
            kind = "是雷" if result.status == "mine" else "安全"
            return Reply(
                f"{coordinate(result.target,n)} 一定{kind}。",
                render(result.board, target=result.target, hint=kind),
                "扫雷提示",
            )
        report = ""
        if result.status == "accepted":
            assert saved and claims
            flags = sum(kind == "f" for kind in claims.values())
            opened = len(claims) - flags
            extra_safe = result.progress.count("o") - progress.count("o") - opened
            extra_mines = result.progress.count("f") - progress.count("f") - flags
            report = f"推理正确，翻开 {opened} 格，标雷 {flags} 格。"
            if extra_safe or extra_mines:
                report += f"自动翻开 {extra_safe} 格，自动标雷 {extra_mines} 格。"
        if result.board.complete:
            image = render(result.board)
            with db:
                if result.status == "accepted":
                    _credit_move(db, key, uid)
                # The last move, credit for every contributor and dismissal of
                # this game commit together. No finished puzzles are retained.
                count = db.execute(
                    """UPDATE scores SET solved=solved+1 WHERE scope=?
                    AND uid IN (SELECT uid FROM contributors WHERE scope=?)""",
                    (key, key),
                ).rowcount
                db.execute("DELETE FROM games WHERE scope=?", (key,))
            path.unlink(missing_ok=True)
            return Reply(
                f"{report}全部安全格已揭开，通关！{count} 人各完成一题。发送 /mines 可以再来一局。",
                image,
                accepted=True,
            )
        state = (puzzle.rule, n, puzzle.pid, result.progress)
        image = render(result.board, cache=path, state=(BOARD_STYLE, *state))
        with db:
            db.execute(
                """INSERT INTO games VALUES(?,?,?,?,?,?,1)
                ON CONFLICT(scope) DO UPDATE SET rule=excluded.rule,size=excluded.size,pid=excluded.pid,
                progress=excluded.progress,image=excluded.image,active=1""",
                (key, *state, path.name),
            )
            if action == "reset" or not saved:
                db.execute("DELETE FROM contributors WHERE scope=?", (key,))
            if result.status == "accepted":
                _credit_move(db, key, uid)
        if result.status == "accepted":
            message = report
        elif saved and selector is not None:
            message = _resume_text(bool(args))
        else:
            message = "用 . 报安全，* 报雷。可混报，如 /mines 2B. C4* 。发送 /mines help 查看玩法。"
        return Reply(message, image, accepted=result.status == "accepted")


def _resume_text(requested: bool) -> str:
    if requested:
        return "本群已有进行中的题目，已保留原局。换题前请先通关或发送 /mines giveup。"
    return "本群当前棋盘。用 /mines hint 获取提示。"


def play(bot: str, group: str, text: str, uid: str) -> Reply:
    if not bot.isdecimal() or not group.isdecimal() or not uid.isdecimal() or bot == uid:
        raise InvalidMove("扫雷仅限群聊。")
    action, args = _parse(text)
    if action == "help":
        return Reply(HELP)
    if action == "mode":
        return Reply("", mode_png(), "扫雷模式一览")
    if action == "rules":
        return Reply(rules_text())
    if action == "example":
        if not args:
            return Reply("用 /mines example E' 或 /min exa V/Q/E' 查看规则示例。\n" + "  ".join(CATALOG))
        summary = "扫雷示例 · " + " / ".join(args)
        extra = tuple((f"扫雷示例 · {label}", example_png(label)) for label in args[1:])
        return Reply(summary, example_png(args[0]), f"扫雷示例 · {args[0]}", extra_images=extra)
    key = f"{bot}:group:{group}"
    if not _slots.acquire(blocking=False):
        return Reply("扫雷正在处理其他棋盘，请稍后重试。")
    try:
        with _locks[hash(key) % len(_locks)]:
            return _play(key, uid, action, args)
    finally:
        _slots.release()
