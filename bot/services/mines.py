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

from bot.services.paths import PROJECT_ROOT, runtime_data_dir
from bot.services.mines_render import Board, coordinate, read_cached, record_label, render, rules_text

ASSETS = PROJECT_ROOT / "build/mines"
_slots = threading.BoundedSemaphore(2)
_locks = [threading.Lock() for _ in range(64)]
HELP = """群扫雷 · /mines 简写 /min
/mines  查看本群当前局。空闲时随机抽规则、边长、题目
/mines V 或 /mines QM  限定规则，组合可省略 +
/mines 9314  从同号题中抽一题
/mines 5x5 或 /mines V 5x5  限定尺寸
/mines QM 8x8 9314  指定规则、尺寸和题号
/mines D 3 .  报安全格，也可写 3 D .
/mines 4 C *  报雷，也可写 C 4 *
列 A–H，行 1–8，坐标可连写。? 表示无数字的安全格。
/mines hint（hin）高亮一格，/mines rules（rul）规则表
/mines reset（res）重置本题，/mines giveup（giv）结束本局
/mines rank（ran）本群完成榜，超管看跨群总榜
通关时成功报过格的每人加一题。只看提示、重复报格不算参与。
/mines help（hel）查看帮助。开新题前请先通关或放弃。"""
RANK_COMMANDS = {"rank", "ran", "ranklist", "排行榜"}
SUBCOMMANDS = {
    "hint": "hint",
    "hin": "hint",
    "提示": "hint",
    "rules": "rules",
    "rul": "rules",
    "规则": "rules",
    "reset": "reset",
    "res": "reset",
    "重置": "reset",
    "giveup": "giveup",
    "giv": "giveup",
    "放弃": "giveup",
    "help": "help",
    "hel": "help",
    "帮助": "help",
}


class InvalidMove(ValueError):
    """Input errors safe to display in chat."""

    def __init__(self, detail: str):
        super().__init__(detail + "\n\n" + HELP)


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


def select_puzzle(rule: str | None = None, size: int | None = None, pid: int | None = None) -> Puzzle:
    """Choose rule, size, then record uniformly. For a numbered request sample only its matches."""
    rule = _rule(rule) if rule else None
    with _bank() as db:
        if pid is None:
            # The installer verifies that each label has all four sizes.
            if rule is None:
                rule = db.execute("SELECT rule FROM policies ORDER BY random() LIMIT 1").fetchone()[0]
            if size is None:
                size = random.randint(5, 8)
        filters = {"rule": rule, "size": size, "pid": pid}
        params = {name: value for name, value in filters.items() if value is not None}
        where = " AND ".join(f"{key}=:{key}" for key in params)
        row = db.execute(f"SELECT * FROM puzzles WHERE {where} ORDER BY random() LIMIT 1", params).fetchone()
        if row:
            return Puzzle(*row)
    raise InvalidMove("题库中没有匹配的题，请检查规则、边长和题号。")


def judge(p: Puzzle, progress: str, action: str, indices: tuple[int, ...] = ()) -> Result:
    request = " ".join(map(str, (p.rule, p.size, p.mines, p.tokens, progress, action, *indices)))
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
    outcomes = {"show": {"board"}, "hint": {"safe", "mine", "none"}}
    if status not in outcomes.get(action, {"accepted", "counterexample"}):
        raise RuntimeError("Unexpected mines verdict")
    if status == "accepted":
        for i in indices:
            expected[i] = "f" if action == "mine" else "o"
    if len(cells) != p.size**2 or state != "".join(expected):
        raise RuntimeError("Invalid mines progress")
    if status == "counterexample":
        if (
            target not in indices
            or len(layout) != p.size**2
            or set(layout) - set(".*")
            or layout.count("*") != p.mines
            or (layout[target] == "*") != (action == "safe")
            or any(k != "." and (k == "f") != (v == "*") for k, v in zip(state, layout))
        ):
            raise RuntimeError("Invalid counterexample")
    elif layout != "-":
        raise RuntimeError("Unexpected layout")
    board = Board(p.rule, p.size, p.pid, p.mines, bool(p.colored), tuple(cells))
    return Result(status, board, state, target, layout if layout != "-" else "")


def _indices(parts: list[str], n: int, progress: str) -> tuple[int, ...]:
    if not parts:
        raise InvalidMove("缺少坐标。")
    indices = []
    for token in parts:
        if not re.fullmatch("[A-Ha-h][1-8]", token):
            raise InvalidMove("用列字母和行号表示坐标，多个坐标用空格隔开。")
        x, y = ord(token[0].upper()) - 65, int(token[1]) - 1
        i = y * n + x
        if max(x, y) >= n:
            raise InvalidMove(f"{token} 超出了 {n}×{n} 棋盘。")
        if progress[i] != "." or i in indices:
            raise InvalidMove(f"{token} 已翻开、已插旗或在这次提交中重复。")
        indices.append(i)
    return tuple(indices)


def _parse(text: str) -> tuple[str, list[str]]:
    if len(text) > 320:
        raise InvalidMove("指令过长。")
    text = unicodedata.normalize("NFKC", text).strip().lower()
    if not text:
        return "board", []
    if text in SUBCOMMANDS:
        return SUBCOMMANDS[text], []
    if text[-1] in ".*":
        coords = text[:-1].replace(",", " ").upper().split()
        joined = "".join(coords)
        if not re.fullmatch(r"(?:[A-H][1-8]|[1-8][A-H])+", joined):
            raise InvalidMove("坐标需要一个列字母和一个行号。")
        cells = [joined[i : i + 2] for i in range(0, len(joined), 2)]
        return ("mine" if text[-1] == "*" else "safe"), [s if s[0].isalpha() else s[::-1] for s in cells]
    return "board", text.split()


def _selector(args: list[str]) -> tuple[str | None, int | None, int | None]:
    fields = list(args)
    rule = _rule(fields.pop(0)) if fields and not fields[0][0].isdecimal() else None
    size = None
    if fields and re.fullmatch(r"([5-8])(?:[xX×]\1)?", fields[0]):
        size = int(fields.pop(0)[0])
    pid = int(fields.pop(0)) if fields and re.fullmatch("[0-9]{4,5}", fields[0]) else None
    if fields:
        raise InvalidMove("无法识别参数。指定题目时按规则、边长、题号的顺序填写。")
    return rule, size, pid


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
        selector = _selector(args) if action == "board" else None
        if not saved:
            if selector is None:
                return Reply("本群还没有进行中的题目。发送 /mines 开局。")
            puzzle = select_puzzle(*selector)
            progress = puzzle.initial
        else:
            rule, size, pid, progress = saved
            if selector is not None:
                cached = read_cached(path, saved)
                if cached is not None:
                    return Reply(_resume_text(bool(args)), cached)
            puzzle = select_puzzle(rule, size, pid)
            if action == "reset":
                progress = puzzle.initial
        n = puzzle.size
        claims = _indices(args, n, progress) if action in {"safe", "mine"} else ()
        result = judge(puzzle, progress, "show" if action in {"board", "reset"} else action, claims)
        if result.status == "counterexample":
            cell = coordinate(result.target, n)
            claim, opposite = ("安全", "是雷") if action == "safe" else ("是雷", "安全")
            message = (
                f"无法推出 {cell} {claim}。图中 {cell} {opposite}，仍符合全部已知线索和规则。"
                "这是一个反例，原棋盘未变。用 /mines 查看原局。"
            )
            return Reply(message, render(result.board, result.witness, result.target), "扫雷反例")
        if action == "hint":
            if result.status == "none":
                return Reply("当前没有找到可确定的下一步。")
            kind = "是雷" if result.status == "mine" else "安全"
            return Reply(
                f"{coordinate(result.target,n)} 一定{kind}。",
                render(result.board, target=result.target, hint=kind),
                "扫雷提示",
            )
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
                f"全部安全格已揭开，通关！{count} 人各完成一题。发送 /mines 可以再来一局。",
                image,
                accepted=True,
            )
        state = (puzzle.rule, n, puzzle.pid, result.progress)
        image = render(result.board, cache=path, state=state)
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
            message = f"推理正确，已{'标记' if action == 'mine' else '翻开'} {len(claims)} 格。"
        elif saved and selector is not None:
            message = _resume_text(bool(args))
        else:
            message = "用 /mines D 3 . 报安全格，/mines C 4 * 报雷。发送 /mines help 查看玩法。"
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
    if action == "rules":
        return Reply(rules_text())
    key = f"{bot}:group:{group}"
    if not _slots.acquire(blocking=False):
        return Reply("扫雷正在处理其他棋盘，请稍后重试。")
    try:
        with _locks[hash(key) % len(_locks)]:
            return _play(key, uid, action, args)
    finally:
        _slots.release()
