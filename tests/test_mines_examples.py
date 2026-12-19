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
    assert set(CATALOG) == set(renderer.TITLES) == {s for s in RULES if re.fullmatch("[A-Z#]'?", s)}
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
    board = mines.play("42", "1", "V 5x5 9262", "2")
    active = mines.active_records("42")
    mines.play("42", "1", "example Q", "3")
    assert mines.active_records("42") == active
    assert mines.play("42", "1", "", "3").image == board.image
    assert not mines.ranking("42", "1")
    assert len(list((tmp_path / "mines/rendered").glob("*.png"))) == 1
