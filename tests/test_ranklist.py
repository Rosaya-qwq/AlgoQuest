from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from bot.services import ranklist


def test_ranklist_draw_text_handles_emoji(tmp_path: Path) -> None:
    image = Image.new("RGB", (360, 90), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    font = ranklist._load_font(24, bold=True)

    ranklist._draw_text(draw, (12, 24), "蓝毛😡真可爱✨", font, (15, 23, 42))

    output = tmp_path / "emoji.png"
    image.save(output)
    assert output.stat().st_size > 0


def test_rank_row_displays_integer_aq_rating_and_practice_counts(monkeypatch):
    from unittest.mock import Mock

    image = Image.new("RGB", (ranklist.WIDTH, 300), "white")
    draw = ImageDraw.Draw(image)
    text = Mock(wraps=draw.text)
    monkeypatch.setattr(draw, "text", text)
    font = ranklist._load_font(18)
    ranklist._draw_rank_row(
        image=image, draw=draw, y=0, rank=1,
        entry={"user_id": "123", "total_solved": 3, "aq_rating": 1500,
               "difficulty_solved_counts": {"easy": 3}},
        user_name="Alice", avatar=None, fonts=(font, font, font, font, font),
    )
    displayed = " ".join(str(call.args[1]) for call in text.call_args_list)
    assert "Solved 3" in displayed
    assert "CF " not in displayed and "AT " not in displayed
    assert "AQ Rating" in displayed and "1500" in displayed
    assert "AQ Rating" in ranklist._ranklist_footer()


def test_rating_rank_is_combined_with_smaller_rank_and_equal_width_labels(monkeypatch):
    from unittest.mock import Mock
    image=Image.new('RGB',(800,100),'white')
    draw=ImageDraw.Draw(image)
    captured=Mock()
    monkeypatch.setattr(ranklist,'_draw_text',captured)
    ranklist._draw_rating_rank(draw,(20,20),500,3,ranklist._load_font(50),ranklist._load_font(23))
    calls=captured.call_args_list
    assert [call.args[2] for call in calls]==['500','#3']
    assert calls[1].args[3].size<calls[0].args[3].size
    assert calls[1].args[1][0]>calls[0].args[1][0]
    labels=[ranklist._difficulty_label(key) for key in ranklist.RANK_DIFFICULTY_ORDER]
    assert labels==['IMP','HRD','MED','ESY','CHK']
    assert {len(label) for label in labels}=={3}


import asyncio
import importlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import nonebot
import pytest
from nonebot.adapters.onebot.v11 import Message
from nonebot.exception import FinishedException

from bot.services import contest_play as play, contest_store as store


def practice(uid, **counts):
    return {"user_id": str(uid), "total_solved": sum(counts.values()), "difficulty_solved_counts": counts}


@pytest.fixture
def aq_board(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "CONTEST_DB_PATH", tmp_path / "contests.sqlite3")
    monkeypatch.setattr(ranklist, "_download_avatars", AsyncMock(return_value={}))
    monkeypatch.setenv("AQ_INITIAL_RATING", "1500")
    for key in ["ALGOQUEST_RANKLIST_SUBTITLE", "ALGOQUEST_RANKLIST_FOOTER", "ALGOQUEST_USER_RANK_EMPTY_TEXT"]:
        monkeypatch.delenv(key, raising=False)
    entries = [practice(10001, easy=1), practice(10002, impossible=1, hard=1),
               practice(10003, impossible=1, hard=1), practice(10004, impossible=1, medium=20),
               practice(10005, impossible=999)]
    monkeypatch.setattr(ranklist, "get_practice_rank_entries", lambda: entries)
    for uid, value in [(10001, 1600), (10005, 1400), (10006, 1700)]:
        play.set_account_rating("10000", str(uid), value, actor_id="90001")
    return entries


def test_aq_descending_then_imp_vector_and_shared_ranks_without_creating_accounts(aq_board):
    before = play.account_ratings("10000")
    entries = ranklist._with_display_ranks(ranklist.get_rank_entries("10000"))
    assert [row["user_id"] for row in entries] == ["10006", "10001", "10002", "10003", "10004", "10005"]
    assert [row["display_rank"] for row in entries] == [1, 2, 3, 3, 5, 6]
    assert entries[0]["total_solved"] == 0  # Zero-AC / manually set accounts still appear.
    assert all(type(row["aq_rating"]) is int for row in entries)
    assert entries[2]["aq_rating"] == 1500  # Unrated practice users use initial rating.
    assert play.account_ratings("10000") == before
    assert "aq_rating" not in aq_board[0]  # No rating is written into practice statistics.


def test_rating_accounts_are_bot_scoped_and_bot_itself_is_never_ranked(aq_board):
    play.set_account_rating("10000", "10000", 9999, actor_id="90001")
    play.set_account_rating("20000", "10001", 8000, actor_id="90001")
    play.set_account_rating("20000", "10007", 7000, actor_id="90001")
    entries = ranklist.get_rank_entries("10000")
    assert not {"10000", "10007"} & {row["user_id"] for row in entries}
    assert ranklist.get_rank_entry_for_user("10001", bot_id="10000")["aq_rating"] == 1600
    assert ranklist.get_rank_entry_for_user("10001", bot_id="20000")["aq_rating"] == 8000


def test_initial_rating_configuration_only_affects_unrated_practice_users(aq_board, monkeypatch):
    monkeypatch.setenv("AQ_INITIAL_RATING", "1800")
    assert ranklist.get_rank_entry_for_user("10002", bot_id="10000")["aq_rating"] == 1800
    assert ranklist.get_rank_entry_for_user("10001", bot_id="10000")["aq_rating"] == 1600
    assert play.account_ratings("10000")["10001"] == 1600
    monkeypatch.setenv("AQ_INITIAL_RATING", "1500.5")
    assert ranklist.get_rank_entry_for_user("10002", bot_id="10000")["aq_rating"] == 500


def test_vector_tiebreak_uses_numeric_counts_in_each_difficulty(aq_board):
    aq_board[:] = [practice(11001, impossible=999999, hard=99), practice(11002, impossible=1000000),
                   practice(11003, hard=1, easy=9), practice(11004, medium=100, easy=1000)]
    entries = ranklist.get_rank_entries("30000")
    assert [row["user_id"] for row in entries] == ["11002", "11001", "11003", "11004"]


def test_global_and_personal_images_use_the_same_aq_rank_and_show_initial_card(aq_board, monkeypatch, tmp_path):
    captured = Mock(wraps=ranklist._draw_rank_row)
    monkeypatch.setattr(ranklist, "_draw_rank_row", captured)
    async def run():
        overall = await ranklist.render_ranklist_image(bot_id="10000")
        personal = await ranklist.render_user_rank_image("10004", bot_id="10000")
        empty = await ranklist.render_user_rank_image("99999", bot_id="10000")
        assert len({overall, personal, empty}) == 3
        for data in (overall, personal, empty):
            with Image.open(BytesIO(data)) as image:
                assert image.format == "PNG"
                if data != overall:
                    assert image.height == 590
        assert not list(tmp_path.rglob("*.png"))
    asyncio.run(run())
    assert [call.kwargs["rank"] for call in captured.call_args_list] == [1, 2, 3, 3, 5, 6]
    assert "1500" in ranklist._user_rank_empty_text("新用户", "99999")
    assert "99999" not in play.account_ratings("10000")


@pytest.mark.parametrize("all_users", [True, False])
def test_rank_command_passes_bot_scope_and_resolves_names_from_aq_entries(aq_board, monkeypatch, tmp_path, all_users):
    try:
        nonebot.get_driver()
    except ValueError:
        nonebot.init(driver="~fastapi", log_level="WARNING")
    plugin = importlib.import_module("bot.plugins.ranklist")
    monkeypatch.setattr(plugin, "is_superuser", lambda _: all_users)
    monkeypatch.setattr(plugin, "algo_enabled_for_event", lambda _: True)
    monkeypatch.setattr(plugin, "rank_mode_for_event", lambda _: "self")
    monkeypatch.setattr(plugin, "is_group_admin", AsyncMock(return_value=False))
    monkeypatch.setattr(plugin, "get_event_user_id", lambda _: "10004")
    monkeypatch.setattr(plugin, "remove_rank_user", Mock())
    global_renderer = AsyncMock(return_value=b"rank")
    personal_renderer = AsyncMock(return_value=b"self")
    monkeypatch.setattr(plugin, "render_ranklist_image", global_renderer)
    monkeypatch.setattr(plugin, "render_user_rank_image", personal_renderer)
    async def api(name, **kwargs):
        return {"nickname": f"用户{kwargs['user_id']}"}
    bot = SimpleNamespace(self_id="10000", call_api=AsyncMock(side_effect=api), send=AsyncMock())
    async def finish(*args):
        raise FinishedException
    monkeypatch.setattr(plugin.rank_cmd, "finish", finish)
    with pytest.raises(FinishedException):
        asyncio.run(plugin.handle_rank(bot, SimpleNamespace(), Message()))
    assert bot.send.call_args.args[1][0].data["file"].startswith("base64://")
    if all_users:
        assert list(global_renderer.call_args.kwargs["user_names"]) == ["10006", "10001", "10002", "10003", "10004", "10005"]
        assert global_renderer.call_args.kwargs["bot_id"] == "10000"
        personal_renderer.assert_not_awaited()
    else:
        personal_renderer.assert_awaited_once_with("10004", user_names={"10004": "用户10004"}, bot_id="10000")
        global_renderer.assert_not_awaited()
