import asyncio
import base64
from io import BytesIO
import importlib
import os
import subprocess
from types import SimpleNamespace
from unittest.mock import AsyncMock

import nonebot
from nonebot.adapters.onebot.v11 import Message
from nonebot.exception import FinishedException
from PIL import Image
import pytest

from bot.services import commands, group_config as cfg, image_cache, mines, mines_render
from bot.services.config_commands import update_config_reply
from bot.services.help_text import group_help_text


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOQUEST_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "GROUP_CONFIG_PATH", tmp_path / "groups.json")
    monkeypatch.setattr(cfg, "PRIVATE_CONFIG_PATH", tmp_path / "private.json")


@pytest.fixture
def local():
    if not all((mines.ASSETS / name).is_file() for name in ("minevar_judge", "bank.sqlite3")):
        pytest.skip("Build local assets with scripts/build_mines.py to run native integration tests")


@pytest.fixture
def fixed(local, monkeypatch):
    """Pin only the bank draw, without exposing puzzle IDs in chat."""

    def pin(pid):
        monkeypatch.setattr(mines, "select_puzzle", lambda rule, size: mines.load_puzzle(rule, size, pid))

    return pin


def test_switches_are_independent_and_copyable():
    group = SimpleNamespace(group_id=10, user_id=20)
    private = SimpleNamespace(message_type="private", user_id=20)
    assert commands.matches_command("/min", "mines") and commands.matches_command("/mines", "mines")
    assert not cfg.mines_enabled_for_event(group)
    assert "/mines" not in group_help_text(cfg.GroupConfig(emoji_enabled=True, algo_enabled=True))
    reply = update_config_reply(group, "min:enable")
    assert "mines:enable" in reply and cfg.group_bot_enabled(10)
    assert cfg.bot_enabled_for_event(group) and not cfg.emoji_enabled_for_event(group)
    assert not cfg.algo_enabled_for_event(group) and not cfg.mines_enabled_for_event(private)
    assert "/mines" in group_help_text(cfg.config_for_event(group))
    update_config_reply(group, "emoji:enable")
    assert cfg.mines_enabled_for_event(group)
    assert "仅限群聊" in update_config_reply(private, "mines:enable")
    update_config_reply(group, "mines:disable")
    assert not cfg.mines_enabled_for_event(group) and cfg.emoji_enabled_for_event(group)
    assert not cfg.mines_enabled_for_event(private)
    assert "/mines" not in group_help_text(cfg.GroupConfig(mines_enabled=True), private=True)
    assert cfg.parse_init_config_args("min:enable mines:disable") is None
    assert cfg.parse_init_config_args("min:on") is None
    assert cfg.parse_init_config_args("emoji:disable rank:self giveup:1 min:enable algo:enable")


def test_plugin_authorization_and_image_segment(monkeypatch, tmp_path):
    try:
        nonebot.get_driver()
    except ValueError:
        nonebot.init(driver="~fastapi", log_level="WARNING")
    plugin = importlib.import_module("bot.plugins.mines")
    monkeypatch.setattr(plugin, "is_superuser", lambda event: False)
    event = SimpleNamespace(group_id=1, user_id=2)
    bot = SimpleNamespace(self_id="42")
    calls = []

    def mock_play(*params):
        calls.append(params)
        return mines.Reply("已选中 A1", b"board", "扫雷范围")

    real_play = mines.play
    monkeypatch.setattr(mines, "play", mock_play)
    sent = AsyncMock()
    monkeypatch.setattr(plugin.mines_cmd, "send", sent)
    monkeypatch.setattr(plugin.mines_cmd, "finish", AsyncMock(side_effect=FinishedException))
    for enabled in (False, True):
        cfg.set_group_config(1, cfg.GroupConfig(mines_enabled=enabled))
        with pytest.raises(FinishedException):
            asyncio.run(plugin.handle_mines(bot, event, Message("A1")))
        assert sent.await_count == len(calls) == int(enabled)
    assert calls == [("42", "1", "A1", "2")]
    segment = sent.call_args.args[0][-1]
    assert (
        segment.type == "image" and segment.data["file"] == "base64://" + base64.b64encode(b"board").decode()
    )
    assert segment.data["summary"] == "扫雷范围"
    monkeypatch.setattr(mines, "play", real_play)
    with pytest.raises(FinishedException):
        asyncio.run(plugin.handle_mines(bot, event, Message("mode")))
    (mode_segment,) = sent.call_args.args[0]
    assert mode_segment.type == "image" and mode_segment.data["summary"] == "扫雷模式一览"
    with pytest.raises(FinishedException):
        asyncio.run(plugin.handle_mines(bot, event, Message("example V/Q/E'")))
    assert [s.data["summary"] for s in sent.call_args.args[0] if s.type == "image"] == [
        "扫雷示例 · V",
        "扫雷示例 · Q",
        "扫雷示例 · E'",
    ]
    monkeypatch.setattr(plugin, "is_superuser", lambda event: True)
    with pytest.raises(FinishedException):
        asyncio.run(
            plugin.handle_mines(bot, SimpleNamespace(user_id=2, message_type="private"), Message("V"))
        )
    assert sent.await_count == 3


@pytest.mark.parametrize("action,index", [("safe", 0), ("mine", 0), ("safe", 1), ("mine", 1)])
def test_ambiguous_even_if_the_bank_agrees(local, action, index):
    puzzle = mines.load_puzzle("V", 5, 9262)
    result = mines.judge(puzzle, puzzle.initial, action, (index,))
    assert result.status == "counterexample" and result.progress == puzzle.initial
    layout = result.witness
    assert (layout[index] == "*") == (action == "safe")
    assert layout.count("*") == 10 and len(layout) == 25
    # Independently check every visible clue against the returned example.
    for i, clue in enumerate(result.board.cells):
        if clue == ".":
            continue
        assert layout[i] == "."
        if clue != "?":
            neighbors = (k for k in range(25) if abs(k // 5 - i // 5) <= 1 and abs(k % 5 - i % 5) <= 1)
            assert sum(layout[k] == "*" for k in neighbors) == int(clue)


def test_chat_batch_only_returns_rejected_index(local):
    p = mines.load_puzzle("V", 5, 9262)
    for claim in ("o", "f"):
        result = mines.judge(p, p.initial, "batch", claims={13: "o", 0: claim})
        assert result.status == "rejected" and result.target == 0
        assert result.progress == p.initial and not result.witness


def test_atomic_moves_flags_and_no_leak_on_failure(local):
    p = mines.load_puzzle("V", 5, 9262)
    batch = mines.judge(p, p.initial, "safe", (13, 0))
    assert batch.target == 0 and batch.board.cells[13] == "." and batch.progress == p.initial
    flagged = mines.judge(p, p.initial, "mine", (17, 22))
    assert flagged.status == "accepted" and flagged.board.cells[17] == "f"
    refuted = mines.judge(p, flagged.progress, "safe", (0,))
    assert refuted.witness[17] == refuted.witness[22] == "*"
    opened = mines.judge(p, flagged.progress, "safe", (13, 14))
    assert opened.status == "accepted" and opened.board.cells[13:15] == ("2", "1")
    assert mines.judge(p, p.initial, "mine", (13,)).witness[13] == "."


def test_annotated_coloring_walls_arrows_and_both_tag_orders(local):
    def board(rule, n, pid):
        p = mines.load_puzzle(mines._rule(rule), n, pid)
        return mines.judge(p, p.initial, "show").board

    assert board("+MQ", 5, 8683).rule == "+QM"
    assert "3:MX" in board("#'", 5, 11179).cells
    assert "0:MN" in board("&'D'", 5, 11462).cells
    assert "11" in board("W", 5, 7820).cells
    assert {"H1", "V2"} <= set(board("E'", 5, 12502).cells)
    b = board("M", 6, 12991)
    assert b.colored and b.opened == 2
    content = mines_render.render(b)
    with Image.open(BytesIO(content)) as image:
        assert image.format == "PNG"
        assert image.getpixel((110, 200)) == (0, 0, 0) and image.getpixel((220, 200)) == (76, 76, 76)


def test_two_real_records_play_to_completion(local):
    for rule, pid, expected in [("#'", 11179, 11), ("&'D'", 11462, 16)]:
        puzzle = mines.load_puzzle(rule, 5, pid)
        state = puzzle.initial
        for _ in range(expected):
            hint = mines.judge(puzzle, state, "hint")
            assert hint.status == "safe"
            accepted = mines.judge(puzzle, state, "safe", (hint.target,))
            assert accepted.status == "accepted"
            state = accepted.progress
        assert accepted.board.complete


def test_one_live_board_per_group(fixed, monkeypatch, tmp_path):
    fixed(9262)

    def play(command):
        return mines.play("7", "8", command, "99").image

    folder = tmp_path / "mines/rendered"
    original = play("V 5x5")
    (path,) = folder.glob("*.png")
    assert path.read_bytes() == original
    with monkeypatch.context() as patch:
        patch.setattr(mines_render, "draw_board", lambda *a, **kw: pytest.fail("rendered a cache hit"))
        patch.setattr(mines, "judge", lambda *a, **kw: pytest.fail("re-read the record on a cache hit"))
        assert play("") == play("QM 8x8") == original
    rejected = play("D3 A1 .")
    reverse = play("1 A *")
    hint = play("hint")
    assert rejected is None and reverse is None
    assert hint and hint != original and play("") == original
    assert play("hin") == hint
    with Image.open(BytesIO(hint)) as image:
        targets = [
            i
            for i in range(25)
            if image.getpixel((87 + 140 * (i % 5), 183 + 140 * (i // 5))) == (255, 255, 0)
        ]
        assert targets == [13]  # D3
    assert list(folder.iterdir()) == [path] and path.read_bytes() == original
    os.utime(path, (1, 1))
    assert image_cache.cleanup() == 0 and path.is_file()
    path.unlink()
    assert play("") == original and path.read_bytes() == original
    path.write_bytes(b"damaged cache")
    assert play("") == original
    changed = play("d 3，3 e .")
    assert changed != original and list(folder.iterdir()) == [path] and path.read_bytes() == changed
    assert play("V 5") == changed
    assert play("res") == original
    assert play("giveup") is None
    assert not list(folder.iterdir()) and play("hint") is None
    assert play("giv") is None and not list(folder.iterdir())
    fixed(9314)
    assert play("QM 8x8") != original


@pytest.mark.parametrize("command", ["D 3 .", "3 D .", "D3.", "3d .", "ｄ３．"])
def test_swap_axes_and_case(fixed, command):
    fixed(9262)
    mines.play("7", "8", "V 5", "99")
    assert "正确" in mines.play("7", "8", command, "99").message
    assert "正确" in mines.play("7", "8", "4 c *", "99").message


@pytest.mark.parametrize(
    "text,expected",
    [
        ("V", ("V", None)),
        ("QM", ("+QM", None)),
        ("mq", ("+QM", None)),
        ("5x5", (None, 5)),
        ("5×5", (None, 5)),
        ("v 5X5", ("V", 5)),
        ("h 8", ("H", 8)),
        ("&'D' 5", ("&'D'", 5)),
        ("D'X'", ("+D'X'", None)),
    ],
)
def test_selectors(local, text, expected):
    action, args = mines._parse(text)
    assert action == "board" and mines._selector(args) == expected
    puzzle = mines.select_puzzle(*expected)
    assert all(want is None or want == got for want, got in zip(expected, (puzzle.rule, puzzle.size)))


def test_giveup_no_roll_random_and_bad_commands(local, monkeypatch, tmp_path):
    def play(cmd):
        return mines.play("4", "1", cmd, "99")

    assert "没有" in play("giveup").message
    assert "没有" in play("hint").message
    assert play("help").message == play("hel").message == mines.HELP
    for cmd in ["current", "bad", "new V", "v 5x6", "9x9", "93140", "A B *", "1 2 .", "V 4x4", "2 D ?"]:
        with pytest.raises(mines.InvalidMove) as err:
            play(cmd)
        assert len(str(err.value).splitlines()) == 1 and mines.HELP not in str(err.value)
    with monkeypatch.context() as patch:
        patch.setattr(mines.random, "randint", lambda a, b: 8)
        rolled = play("")
        assert rolled.image and rolled.image == play("5x5").image
        import sqlite3

        with sqlite3.connect(tmp_path / "mines/games.sqlite3") as db:
            assert db.execute("select size from games").fetchall() == [(8,)]
    with monkeypatch.context() as patch:
        patch.setattr(mines, "select_puzzle", lambda *a: pytest.fail("giveup rolled a puzzle"))
        assert "放弃" in play("giveup").message
    assert play("5x5").image
    assert mines.play("4", "2", "V 5x5", "99").image == mines.play("4", "2", "", "99").image
    assert len(list((tmp_path / "mines/rendered").glob("*.png"))) == 2


def test_isolated_games_invalid_input_and_timeout(fixed, monkeypatch):
    fixed(9262)

    def play(msg, group="1", bot="4"):
        return mines.play(bot, group, msg, "99").image

    first = play("V 5")
    for args in ({"group": "2"}, {"bot": "5"}):
        assert play("D 3 .", **args) is None
    for command in ["H1 .", "A0 .", "A1; *", "C 9 *"]:
        with pytest.raises(mines.InvalidMove):
            play(command)
    with monkeypatch.context() as patch:

        def slow(*args, **kw):
            raise subprocess.TimeoutExpired("judge", 8)

        patch.setattr(mines.subprocess, "run", slow)
        with pytest.raises(subprocess.TimeoutExpired):
            play("C4 *")
    assert play("") == first and play("C4 *") != first
    assert play("C4 .") is None


def test_cooperative_score_once_per_contributor_per_clear(fixed, tmp_path):
    fixed(9262)

    def play(text, uid="12", group="7"):
        return mines.play("42", group, text, uid)

    def finish(group):
        for _ in range(25):
            hint = play("hint", "64", group)
            result = play(hint.message[:2] + (" *" if "是雷" in hint.message else " ."), "12", group)
            assert result.accepted
            if "通关" in result.message:
                return result
        pytest.fail("The puzzle did not finish")

    assert not mines.ranking("42", None)
    play("V 5x5", "61")
    play("C4 *", "11")
    play("reset", "61")
    play("D3 .", "14")
    play("giveup", "61")
    play("V 5x5", "61")
    assert mines.active_records("42") == {"7": "[V]5x5-10-9262"}
    assert not mines.active_records("51")
    play("hint", "64")
    assert not play("A1 .", "65").accepted
    assert play("C4 *", "10").accepted
    assert play("4 C *", "66") == mines.Reply("提交的格子全部重复。")
    assert play("D3 .", "12").accepted
    assert "2 人" in finish("7").message
    assert not play("D3 .", "11").accepted
    assert not mines.active_records("42")
    assert not list((tmp_path / "mines/rendered").iterdir())
    assert mines.ranking("42", "7") == [(1, "10", 1), (1, "12", 1), (3, "11", 0), (3, "14", 0)]
    play("V 5x5", "62", "8")
    assert "1 人" in finish("8").message
    assert mines.ranking("42", "8") == [(1, "12", 1)]
    assert mines.ranking("42", None) == [(1, "12", 2), (2, "10", 1), (3, "11", 0), (3, "14", 0)]
    assert not mines.ranking("4", None)
    with mines._games() as db:
        assert db.execute("SELECT COUNT(*) FROM contributors").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM games").fetchone() == (0,)


def test_same_coordinate_race(fixed):
    fixed(9262)
    from concurrent.futures import ThreadPoolExecutor

    mines.play("42", "23", "V 5", "14")

    def submit(uid):
        return mines.play("42", "23", "D3 .", uid)

    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(submit, ["31", "32"]))
        assert sum(reply.accepted for reply in replies) == 1
        assert mines.Reply("提交的格子全部重复。") in replies
    assert len(mines.ranking("42", "23")) == 1


def test_record_label_and_visible_rules():
    assert mines_render.record_label("+QM", 8, 26, 9314, True) == "[Q][M][@c]8x8-26-9314"
    assert mines_render.record_label("&'D'", 5, 10, 1234, True) == "[D'][#'][@c]5x5-10-1234"
    for pair in ("MX", "NX", "MN", "LM"):
        board = mines_render.Board("#'", 5, 1234, 10, True, ("1:" + pair,) + (".",) * 24)
        assert mines_render.visible_rules(board) == ["#'", *pair]
        combined = mines_render.Board("+" + pair, 5, 1234, 10, True, ("1",) + (".",) * 24)
        assert mines_render.visible_rules(combined) == list(pair)
        assert mines_render.record_label("+" + pair, 5, 10, 1234, True).startswith(f"[{pair[0]}][{pair[1]}]")


def test_combined_annotations_show_each_known_rule_once_in_order():
    cells = ("3:LM", "1:M", "2:MX", "1:NX", "0:MN", "1:X'", "V2:E'", "2:LM") + (".",) * 17
    board = mines_render.Board("&'D'", 5, 1, 10, True, cells)
    assert mines_render.visible_rules(board) == ["D'", "#'", "L", "M", "X", "N", "X'", "E'"]
    assert board.cells == cells
    assert mines_render.visible_rules(mines_render.Board("#'", 5, 1, 10, True, (".",) * 25)) == ["#'"]
    assert mines_render.visible_rules(mines_render.Board("+CD", 5, 1, 10, False, (".",) * 25)) == ["C", "D", "V"]


def test_opening_cascades_before_the_only_render_and_reset(fixed, tmp_path, monkeypatch):
    fixed(9205)
    # C5=0 opens its neighbours, then D5=1 forces the E4 flag.
    rendered = []
    original = mines.render

    def track(board, *args, **kwargs):
        rendered.append(board)
        return original(board, *args, **kwargs)

    monkeypatch.setattr(mines, "render", track)
    first = mines.play("42", "8", "V 5x5", "11")
    assert first.image and not first.extra_images and not first.accepted
    (board,) = rendered
    assert board.cells[22:24] == ("0", "1") and board.cells[19] == "f"
    with mines._games() as db:
        (state,) = db.execute("SELECT progress FROM games").fetchone()
        assert state == "....oo..........ooof.oooo"
        assert not db.execute("SELECT * FROM contributors").fetchall()
    assert not mines.ranking("42", None)
    (path,) = (tmp_path / "mines/rendered").glob("*.png")
    assert path.read_bytes() == first.image == mines.play("42", "8", "", "12").image
    assert len(rendered) == 1
    assert mines.play("42", "8", "D5. E4*", "12") == mines.Reply("提交的格子全部重复。")
    assert mines.play("42", "8", "E3.", "12").accepted
    reset = mines.play("42", "8", "reset", "13")
    assert not reset.accepted and reset.image == first.image
    assert mines.ranking("42", "8") == [(1, "12", 0)]


def test_opening_preserves_ambiguous_clues_and_is_idempotent(local):
    # Two mines can cancel out at N=0. Only M=1 forces its grey neighbours.
    tokens = "fqqqq" "qMqqq" "qqqqq" "qqqff" "qqqqN"
    p = mines.Puzzle("#", 5, 0, tokens.count("f"), tokens, True)
    opened = mines.judge(p, p.initial, "open")
    assert opened.board.cells[6] == "1:M" and opened.board.cells[24] == "0:N"
    assert all(opened.progress[i] == "o" for i in [1, 5, 7, 11])
    assert all(opened.progress[i] == "." for i in [18, 19, 23])
    assert opened == mines.judge(p, opened.progress, "open")
    assert mines.judge(p, p.initial, "show").progress == p.initial


@pytest.mark.parametrize("playable", [True, False])
def test_skip_fully_automatic_opening_without_publishing_or_scoring(fixed, tmp_path, monkeypatch, playable):
    fixed(1234)
    import sqlite3
    from contextlib import closing

    bank = tmp_path / "sample.sqlite3"
    rows = [
        ("V", 5, 1234, 1, "OfQQQ" + "QQQQQ" + "q" * 15, False),
        ("V", 5, 1235, 15, "OoQQQ" + "QQQQQ" + "f" * 15, False),
    ]
    if playable:
        p = mines.load_puzzle("V", 5, 9205)
        rows.append((p.rule, p.size, p.pid, p.mines, p.tokens, p.colored))
    with closing(sqlite3.connect(bank)) as db:
        db.execute("CREATE TABLE policies(rule TEXT)")
        db.execute("INSERT INTO policies VALUES ('V')")
        db.execute(
            "CREATE TABLE puzzles(rule TEXT,size INTEGER,pid INTEGER,mines INTEGER,tokens TEXT,colored INTEGER)"
        )
        db.executemany("INSERT INTO puzzles VALUES(?,?,?,?,?,?)", rows)
        db.commit()
    monkeypatch.setattr(mines, "_bank", lambda: closing(sqlite3.connect(bank)))
    rendered = []
    original = mines.render

    def track(board, **kwargs):
        rendered.append(board.pid)
        return original(board, **kwargs)

    monkeypatch.setattr(mines, "render", track)
    if playable:
        reply = mines.play("42", "8", "V 5", "11")
        assert not reply.accepted and reply.image and rendered == [9205]
        assert "通关" not in reply.message and "1234" not in reply.message
        assert mines.active_records("42")["8"].endswith("-9205")
    else:
        with pytest.raises(mines.InvalidMove, match="自动解完"):
            mines.play("42", "8", "V 5", "11")
        assert not rendered and not mines.active_records("42")
    assert len(list(tmp_path.rglob("*.png"))) == int(playable)
    assert not mines.ranking("42", None)
    with mines._games() as db:
        assert not db.execute("SELECT * FROM contributors").fetchall()


def test_opening_already_resolves_previously_reported_pair(fixed):
    fixed(10071)
    mines.play("42", "8", "V 8x8", "11")
    with mines._games() as db:
        (state,) = db.execute("SELECT progress FROM games").fetchone()
        assert state == "ffo.....oof.....oof.....off.....ff..........o......o.....o...o.."
    assert mines.play("42", "8", "2B. C4*", "12") == mines.Reply("提交的格子全部重复。")
    assert not mines.ranking("42", None)


@pytest.mark.parametrize("cmd", ["4B. E2*", "B 4 . 2 e *", "４Ｂ．，Ｅ２＊", "4B.E2*", "E2* B4."])
def test_mixed_submission_cascades_and_caches_once(fixed, tmp_path, cmd):
    fixed(7118)
    mines.play("42", "8", "M 5x5", "11")
    reply = mines.play("42", "8", cmd, "12")
    assert reply.accepted and "翻开 1 格，标雷 1 格" in reply.message
    assert "自动翻开 1 格，自动标雷 3 格" in reply.message
    with mines._games() as db:
        (state,) = db.execute("SELECT progress FROM games").fetchone()
        assert state == "...oof.fof.o.o.foo.o.o.o."
        assert db.execute("SELECT uid FROM contributors").fetchall() == [("12",)]
    assert mines.play("42", "8", "", "15").image == reply.image
    assert len(list(tmp_path.rglob("*.png"))) == 1
    assert mines.play("42", "8", "A2*", "13") == mines.Reply("提交的格子全部重复。")
    assert mines.ranking("42", "8") == [(1, "12", 0)]


@pytest.mark.parametrize(
    "cmd,detail",
    [
        ("D3. A1* E3.", "第 2 格 A1 有误。"),
        ("C4* 1A. B1*", "第 2 格 A1 有误。"),
        ("D3 E3 . C4 C5 * C3.", "第 5 格 C3 有误。"),
        ("A1* D3.", "第 1 格 A1 有误。"),
        ("D1* D3. 3D* A1* 1A.", "第 4 格 A1 有误。"),
    ],
)
def test_first_unprovable_claim_is_identified_without_updating(fixed, cmd, detail, monkeypatch):
    fixed(9262)
    original = mines.play("42", "7", "V 5x5", "21").image
    with monkeypatch.context() as patch:
        patch.setattr(mines, "render", lambda *a, **kw: pytest.fail("rendered a rejected claim"))
        reply = mines.play("42", "7", cmd, "22")
    assert reply == mines.Reply(detail)
    assert mines.play("42", "7", "", "21").image == original
    assert not mines.ranking("42", None)


@pytest.mark.parametrize("cmd", ["D3 E3*.", "B2. C4", "D3 . *", "D3. 1F*", "D1* 1F."])
def test_reject_bad_mixed_submission(fixed, cmd):
    fixed(9262)
    original = mines.play("42", "7", "V 5x5", "21").image
    with pytest.raises(mines.InvalidMove) as err:
        mines.play("42", "7", cmd, "22")
    assert len(str(err.value).splitlines()) == 1 and mines.HELP not in str(err.value)
    assert mines.play("42", "7", "", "21").image == original


def test_cascade_stops_at_nontrivial_step_and_awards_once(fixed, tmp_path):
    fixed(9262)

    def play(text, uid):
        return mines.play("42", "7", text, uid)

    play("V 5x5", "21")
    for cmd in ["D3 E3 . C4 C5 *", "C3.", "D4.", "C2."]:
        reply = play(cmd, "22")
        assert reply.accepted and "通关" not in reply.message
    reply = play("4B.", "23")
    assert "自动翻开" in reply.message and "通关！2 人" in reply.message
    assert not mines.active_records("42") and not list(tmp_path.rglob("*.png"))
    assert not play("4B.", "24").accepted
    assert mines.ranking("42", None) == [(1, "22", 1), (1, "23", 1)]


@pytest.mark.parametrize(
    "tokens,claims",
    [
        # Unnumbered safe cells cannot propagate an ordinary clue to the other edge.
        ("OfQQQ" + "QQQQQ" + "q" * 15, {1: "f"}),
        ("OoQQQ" + "QQQQQ" + "f" * 15, {1: "o"}),
    ],
)
def test_global_count_opens_or_flags_every_remaining_cell(local, tokens, claims):
    puzzle = mines.Puzzle("V", 5, 0, tokens.count("f"), tokens, False)
    result = mines.judge(puzzle, puzzle.initial, "batch", claims=claims)
    assert result.status == "accepted" and result.board.complete
    assert result.progress == "".join("f" if c == "f" else "o" for c in tokens)


def test_weighted_clue_and_ambiguous_zero(local):
    # At A1 the grey mine B1 accounts for both units. N=0 at E5
    # can still see a balanced pair of mines, so it must not blanket-open.
    tokens = "Mfqqq" + "Qqqqq" + "qqqqq" + "qqqff" + "qqqqN"
    p = mines.Puzzle("#", 5, 0, 3, tokens, True)
    result = mines.judge(p, p.initial, "batch", claims={1: "f"})
    # B2 is black, so it cannot by itself account for the two units at A1.
    assert result.status == "accepted" and result.board.cells[0] == "2:M"
    assert result.progress[6] == "o"
    assert result.board.cells[24] == "0:N"
    assert all(result.progress[i] == "." for i in [18, 19, 23])


def test_ignore_repeated_cells_without_skipping_new_claims(fixed):
    fixed(9262)

    def play(text, user="11"):
        return mines.play("42", "7", text, user)

    play("V 5x5")
    first = play("D1* D3 3D . D3*")
    assert first.accepted and "翻开 1 格，标雷 0 格" in first.message
    second = play("3D* C4* 4C. E3. 3E.", "12")
    assert second.accepted and "翻开 1 格，标雷 1 格" in second.message
    assert play("").image == second.image
    assert mines.ranking("42", "7") == [(1, "11", 0), (1, "12", 0)]


def test_all_repeated_is_text_only_and_does_not_touch_the_board(fixed, monkeypatch, tmp_path):
    fixed(9262)
    mines.play("42", "7", "V 5x5", "11")
    original = mines.play("42", "7", "D3. C4*", "11")
    assert original.accepted
    (path,) = (tmp_path / "mines/rendered").glob("*.png")
    with monkeypatch.context() as patch:

        def unexpected(*args, **kwargs):
            pytest.fail("A duplicate-only message must not load, judge or draw the puzzle")

        for name in ("judge", "select_puzzle", "render"):
            patch.setattr(mines, name, unexpected)
        reply = mines.play("42", "7", "D1. 3D* 4C. C4*", "13")
        assert reply == mines.Reply("提交的格子全部重复。")
    assert path.read_bytes() == original.image == mines.play("42", "7", "", "11").image
    assert mines.ranking("42", "7") == [(1, "11", 0)]


def test_real_multiple_one_opens_only_forced_neighbors(local):
    p = mines.load_puzzle("M", 5, 7118)
    result = mines.judge(p, p.initial, "batch", claims={17: "o"})
    assert result.board.cells[17] == "1"  # C4
    assert all(result.progress[i] == "o" for i in [11, 13, 21, 23])  # B3 D3 B5 D5
    assert all(result.progress[i] == "." for i in [12, 16, 18, 22])  # C3 B4 D4 C5
    assert result.progress[8] == "o"  # A further deduction from a newly revealed clue.


@pytest.mark.parametrize(
    "top,clue,grey",
    [
        ("fqqqq" "qMqqq" "qqqqq", "1", "o"),
        ("qqfqq" "qMqqq" "qqqqq", "1", "o"),
        ("fffqq" "fMfqq" "ffqqq", "11", "f"),
        ("qfqqq" "qMqqq" "qqqqq", "2", "."),
    ],
)
def test_one_weighted_clue_can_resolve_some_cells_without_resolving_others(local, top, clue, grey):
    tokens = top + "qqqQQ" + "qqqfM"
    p = mines.Puzzle("M", 5, 0, tokens.count("f"), tokens, True)
    result = mines.judge(p, p.initial, "batch", claims={23: "f"})
    assert result.board.cells[6] == clue
    assert all(result.progress[i] == grey for i in [1, 5, 7, 11])
    assert all(result.progress[i] == "." for i in [0, 2, 10, 12])


def test_automatic_moves_do_not_combine_clues_or_field_constraints(local):
    # A1 and B1 together prove C1 safe. Neither does on its own.
    p = mines.Puzzle("V", 5, 0, 2, "OOqqq" "fqqqq" "qqqqq" "qqqQQ" "qqqfO", False)
    result = mines.judge(p, p.initial, "batch", claims={23: "f"})
    assert result.progress[2] == "."
    assert mines.judge(p, result.progress, "safe", (2,)).status == "accepted"

    # T forbids a mine at C1 next to the two flags. D1 alone is ambiguous.
    p = mines.Puzzle("T", 5, 0, 4, "ffqOf" "qqqqq" "qqqqq" "qqqQQ" "qqqfO", False)
    result = mines.judge(p, "ff" + p.initial[2:], "batch", claims={23: "f"})
    assert result.progress[2] == "."
    assert mines.judge(p, result.progress, "safe", (2,)).status == "accepted"


@pytest.mark.parametrize("command", ["9314", "V 9262", "5x5 9262", "QM 8x8 9314", "V 5 9262"])
def test_no_player_puzzle_id_lookup(fixed, command, monkeypatch):
    def forbidden(*args):
        pytest.fail("A numbered request must not draw or restore a record")

    with monkeypatch.context() as patch:
        patch.setattr(mines, "select_puzzle", forbidden)
        patch.setattr(mines, "load_puzzle", forbidden)
        with pytest.raises(mines.InvalidMove, match="规则和边长"):
            mines.play("42", "8", command, "11")
    assert not mines.active_records("42")
    fixed(9262)
    original = mines.play("42", "8", "V 5x5", "11")
    with pytest.raises(mines.InvalidMove):
        mines.play("42", "8", command, "11")
    assert mines.play("42", "8", "", "11").image == original.image


def test_selections_are_read_only_and_keep_the_original_cached(fixed, tmp_path):
    fixed(10071)

    def play(command):
        return mines.play("42", "8", command, "11")

    assert "还没有" in play("8H 7D").message
    board = play("V 8")
    (path,) = (tmp_path / "mines/rendered").glob("*.png")
    with mines._games() as db:
        before = db.execute("SELECT * FROM games").fetchall()
    selected = play("8H 7D")
    assert selected.image and selected.image != board.image and not selected.accepted
    assert play("ｈ８，D7 H8 7d").image == selected.image
    assert play("H8 7D A1").image == selected.image  # A1 is a flag
    assert play("1A").image == board.image
    assert play("E7").image != play("D7").image
    with Image.open(BytesIO(play("8H 7D E7").image)) as image:
        # D7 is both selected and a clue for E7. Apply a single 50% tint
        # on each base color even where two directions overlap.
        for cell, color in [
            ("C6", mines_render.BLUE), ("C7", mines_render.BLUE), ("F8", mines_render.GREEN),
            ("E6", mines_render.TEAL), ("D7", mines_render.TEAL),
        ]:
            row, col = divmod(mines._index(cell, 8), 8)
            rgb = image.getpixel((88 + 86 * col + 12, 178 + 86 * row + 12))
            base = 76 if (row + col) % 2 else 0
            assert color[3] == 128
            assert rgb == tuple((v * 128 + base * 127 + 127) // 255 for v in color[:3])
        assert image.getpixel((88 + 86 * 7 + 4, 178 + 86 * 7 + 4)) == (255, 255, 0)
    assert play("").image == path.read_bytes() == board.image
    assert list(tmp_path.rglob("*.png")) == [path]
    with mines._games() as db:
        assert db.execute("SELECT * FROM games").fetchall() == before
        assert not db.execute("SELECT * FROM contributors").fetchall()
    assert not mines.ranking("42", None)


def test_selecting_question_marks_and_bad_inputs(fixed):
    fixed(9262)

    def play(command):
        return mines.play("42", "8", command, "11")

    original = play("V 5")
    assert play("A2").image == original.image  # given '?'
    assert play("A2 D3").image == play("D3").image
    for cmd in ("D3. C4", "D3 C4*", "D3 C4. B2*", "4C* 3D", "A1 8H", "D3 H9"):
        with pytest.raises(mines.InvalidMove):
            play(cmd)
        assert play("").image == original.image
    assert not mines.ranking("42", "8")
    # The explicitly grouped syntax is still a batch, not a selection.
    assert play("D3 E3 . C4 *").accepted


@pytest.mark.parametrize(
    "rule,token,expected",
    [
        ("V", "2", {6, 7, 8, 11, 13, 16, 17, 18}),
        ("+CD", "2", {6, 7, 8, 11, 13, 16, 17, 18}),
        ("+MN", "1", {6, 7, 8, 11, 13, 16, 17, 18}),
        ("W", "12", {6, 7, 8, 11, 13, 16, 17, 18}),
        ("+MX", "1", {2, 7, 10, 11, 13, 14, 17, 22}),
        ("+NX", "1", {2, 7, 10, 11, 13, 14, 17, 22}),
        ("+QX'", "2", {7, 11, 13, 17}),
        ("+BK", "3", {1, 3, 5, 9, 15, 19, 21, 23}),
        ("#", "3:X", {2, 7, 10, 11, 13, 14, 17, 22}),
        ("#'", "1:NX", {2, 7, 10, 11, 13, 14, 17, 22}),
        ("&'D'", "3:MX", {2, 7, 10, 11, 13, 14, 17, 22}),
        ("&'T", "2:K", {1, 3, 5, 9, 15, 19, 21, 23}),
    ],
)
def test_selected_ranges_follow_the_individual_clue(rule, token, expected):
    board = mines_render.Board(rule, 5, 1, 8, True, (".",) * 12 + (token,) + (".",) * 12)
    ranges = mines_render.clue_ranges(board)
    assert ranges[12].unresolved == expected
    assert ranges[12].highlighted == expected | {12}
    assert mines_render.selection_layers(ranges, (12,)) == (expected | {12}, set())
    for i in range(25):
        if i != 12:
            assert mines_render.selection_layers(ranges, (i,)) == (set(), {12} if i in expected else set())


@pytest.mark.parametrize("rule,token", [("E", "7"), ("E'", "H1"), ("+QE", "7"), ("#'", "H1:E'")])
def test_sight_stops_before_blank_and_flag(rule, token):
    # 7??.* highlights exactly 7??. In reverse the first unknown can extend the line.
    cells = (token, "?", "?", ".", "f") + ("?",) * 20
    board = mines_render.Board(rule, 5, 1, 2, False, cells)
    area = mines_render.clue_ranges(board)[0]
    assert area.highlighted == {0, 1, 2, 5, 10, 15, 20}
    assert area.unresolved == {3}
    assert mines_render.selection_layers({0: area}, (3,)) == (set(), {0})
    cells = (token, "?", "f", ".", "?", ".", "?", "?", "?", "?") + (".",) * 15
    board = mines_render.Board(rule, 5, 1, 7, False, cells)
    area = mines_render.clue_ranges(board)[0]
    assert area.highlighted == {0, 1}
    assert area.unresolved == {5}
    assert mines_render.selection_layers({0: area}, (3, 10)) == (set(), set())


@pytest.mark.parametrize("n", [5, 6, 7, 8])
def test_checkerboard_is_independent_of_bank_color_tag(n):
    board = mines_render.Board("V", n, 0, 8, False, (".",) * (n * n))
    step = (700 // n) // 2 * 2
    left = (864 - step * n) // 2
    with mines_render.draw_board(board) as image:
        for i in range(n * n):
            r, c = divmod(i, n)
            color = 76 if (r + c) % 2 else 0
            assert image.getpixel((left + c * step + 10, 178 + r * step + 10)) == (color,) * 3
    assert "@c" not in mines_render.record_label("V", n, 8, 0, board.colored)


def test_render_grays_only_resolved_clues_and_questions(tmp_path):
    cells = ("1", "f", ".", ".", "2", "?", "?") + (".",) * 18
    board = mines_render.Board("V", 5, 0, 8, False, cells)
    with mines_render.draw_board(board) as image:

        def brightest(i):
            x, y = 82 + 140 * (i % 5), 178 + 140 * (i // 5)
            return image.crop((x + 10, y + 10, x + 130, y + 130)).getextrema()[0][1]

        assert brightest(0) == 128
        assert brightest(5) == 166
        assert brightest(4) == 255
    assert mines_render.render(board, selected=(1, 5)) == mines_render.render(board)
    with pytest.raises(ValueError):
        mines_render.render(board, selected=(4,), cache=tmp_path / "selection.png", state=("bad",))
