from io import BytesIO
import os
import re
import time

from PIL import Image
import pytest

from bot.services import image_cache, mines, mines_example_render as renderer
from bot.services.mines_examples import CATALOG, FIELDS, indices
from bot.services.mines_render import RULES
from scripts.build_mines_examples import verify


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOQUEST_DATA_DIR", str(tmp_path))


@pytest.mark.parametrize("command", ["example e'", "EXA E’", "示例 Ｅ＇", "example e′"])
def test_example_has_no_game_dependency(command, tmp_path, monkeypatch):
    monkeypatch.setattr(mines, "_games", lambda: pytest.fail("read game data"))
    monkeypatch.setattr(mines, "_bank", lambda: pytest.fail("read puzzle bank"))
    reply = mines.play("42", "1", command, "2")
    assert reply.image == (tmp_path / "mines/examples/E'.png").read_bytes()
    assert not reply.accepted and not reply.extra_images and "E'" in reply.summary
    assert not (tmp_path / "mines/games.sqlite3").exists()
    assert not (tmp_path / "mines/rendered").exists()


def test_mode_image_is_shared_and_never_uses_game_state(tmp_path, monkeypatch):
    monkeypatch.setattr(mines, "_games", lambda: pytest.fail("read game data"))
    monkeypatch.setattr(mines, "_bank", lambda: pytest.fail("read puzzle bank"))
    reply = mines.play("42", "1", "mode", "2")
    path = tmp_path / "mines/mode.png"
    assert reply.image == path.read_bytes() and reply.image
    assert not reply.accepted and not reply.message and not reply.extra_images
    assert [f for f in tmp_path.rglob("*") if f.is_file()] == [path]
    with Image.open(BytesIO(reply.image)) as image:
        assert image.width == renderer.WIDTH and image.height > image.width
        image.verify()
    with monkeypatch.context() as patch:
        patch.setattr(renderer, "draw_modes", lambda: pytest.fail("redrew a cached mode list"))
        for command in ("MOD", "模式", "ｍｏｄｅ"):
            assert mines.play("42", "3", command, "4") == reply
    path.write_bytes(b"truncated")
    assert mines.play("42", "1", "mode", "2") == reply


@pytest.mark.skipif(not (mines.ASSETS / "bank.sqlite3").exists(), reason="local bank is not installed")
def test_mode_sheet_matches_available_rules():
    with mines._bank() as db:
        policies = {r for (r,) in db.execute("SELECT rule FROM policies")}
    clues, fields, examples = [rows for _, _, _, rows in renderer._mode_sections()]
    singles = [code for code, _ in clues + fields]
    assert len(singles) == len(set(singles))
    assert set(singles) == {rule for rule in policies if re.fullmatch("[A-Z]'?", rule)}
    sample_codes = {code for code, _ in examples}
    assert {"+QE", "+LM", "+UW", "#", "#'", "&Q", "&'Q"} <= sample_codes <= policies
    assert mines._rule("EQ") == mines._rule("QE") == "+QE"


def test_mode_examples_and_boards_share_single_rule_descriptions(monkeypatch):
    from bot.services import mines_render as board_ui

    assert set(RULES) == set(CATALOG)
    mode_rows = {code: parts for _, _, _, rows in renderer._mode_sections() for code, parts in rows}
    assert [key for key, _, _ in mode_rows["+LM"]] == ["L", "M"]
    assert [key for key, _, _ in mode_rows["&'Q"]] == ["Q", "#'"]
    assert {key for parts in mode_rows.values() for key, _, _ in parts} == set(RULES)
    for parts in mode_rows.values():
        for key, title, description in parts:
            assert title == renderer.TITLES[key]
            assert description == RULES[key]
            assert f"[{key}] {description}" in board_ui.rules_text().splitlines()

    drawn = []

    def capture(d, x, y, value, *args, **kwargs):
        drawn.append(value)

    monkeypatch.setattr(renderer, "_text", capture)
    for key in CATALOG:
        drawn.clear()
        with renderer.draw_example(key):
            assert RULES[key] in drawn
    monkeypatch.setattr(board_ui, "_text", capture)
    for code, parts in mode_rows.items():
        drawn.clear()
        board = board_ui.Board(code, 7, 1, 18, True, (".",) * 49)
        with board_ui.draw_board(board):
            for key, _, description in parts:
                assert drawn.count(f"[{key}]  {description}") == 1


def test_single_rules_only_and_short_errors(tmp_path):
    help_reply = mines.play("42", "1", "example", "2")
    assert "/mines example" in help_reply.message and not help_reply.image
    for cmd in (
        "example +CD",
        "exa DC",
        "exa CD",
        "exa QM",
        "example &'D'",
        "exa #/Q/V/K",
        "exa ../V",
        "example V//Q",
        "exa X 5x5",
        "exa A1.",
    ):
        with pytest.raises(mines.InvalidMove, match="单条规则"):
            mines.play("42", "1", cmd, "2")
    assert not (tmp_path / "mines").exists()


def test_multiple_rules_in_input_order(tmp_path):
    reply = mines.play("42", "1", "example v / Q／E’ / V", "2")
    for (summary, contents), name in zip(
        ((reply.summary, reply.image), *reply.extra_images), ("V", "Q", "E'"), strict=True
    ):
        assert name in summary
        assert contents == (tmp_path / "mines/examples" / f"{name}.png").read_bytes()
    assert not reply.accepted


def test_persistent_and_repairable_across_groups(tmp_path, monkeypatch):
    original = mines.play("42", "1", "example V", "2").image
    path = tmp_path / "mines/examples/V.png"
    os.utime(path, (1, 1))
    image_cache.cleanup(now=time.time() + 86400 * 365)
    with monkeypatch.context() as patch:
        patch.setattr(renderer, "draw_example", lambda *_: pytest.fail("redrew a cached example"))
        assert mines.play("42", "3", "exa V", "4").image == original
    path.write_bytes(b"truncated")
    assert mines.play("42", "1", "example V", "2").image == original
    assert path.read_bytes() == original
    assert len(list(path.parent.iterdir())) == 1


def test_coverage_and_directions():
    assert set(CATALOG) == set(renderer.TITLES) == set(RULES)
    for label, cases in CATALOG.items():
        assert len(cases) % 2 == 0
        assert {p.invalid for p in cases} == {True, False}
        for p in cases:
            assert bool(p.clues) == (label not in FIELDS)
            for coords in (p.mines, p.focus, " ".join(coord for coord, _, _ in p.clues)):
                assert all(re.fullmatch("[A-E][1-5]", t) for t in coords.split())
                assert len(set(indices(coords))) == len(indices(coords))
        with Image.open(BytesIO(renderer.example_png(label))) as image:
            assert image.height == renderer.HEADER + renderer.ROW * len(cases) // 2 + 8
            image.verify()
    for name in ("E'", "#'"):
        assert {p.clues[0][2][0] for p in CATALOG[name] if not p.invalid and p.clues[0][1] in ("", "E'")} == {
            "H",
            "V",
            "0",
        }
    assert any(p.invalid and p.clues[0][2].startswith("V") for p in CATALOG["E'"])


@pytest.mark.skipif(not (mines.ASSETS / "minevar_judge").exists(), reason="native judge is not installed")
def test_native_examples():
    for label, cases in CATALOG.items():
        for case in cases:
            verify(label, case)


@pytest.mark.skipif(not (mines.ASSETS / "bank.sqlite3").exists(), reason="local bank is not installed")
def test_game_pair_order_and_progress(tmp_path):
    assert {mines._rule(name) for name in ("CD", "DC", "+cd", "+dc")} == {"+CD"}
    if not (mines.ASSETS / "minevar_judge").exists():
        pytest.skip("native judge is not installed")
    board = mines.play("42", "1", "V 5x5", "2")
    active = mines.active_records("42")
    mines.play("42", "1", "example Q", "3")
    mines.play("42", "1", "mode", "3")
    assert mines.active_records("42") == active
    assert mines.play("42", "1", "", "3").image == board.image
    assert not mines.ranking("42", "1")
    assert len(list((tmp_path / "mines/rendered").glob("*.png"))) == 1
