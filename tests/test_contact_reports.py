import asyncio
import importlib
from io import BytesIO
import base64
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import nonebot
from nonebot.adapters.onebot.v11 import Message
from nonebot.exception import FinishedException
from PIL import Image
import pytest

from bot.services import contacts, group_config as cfg, mines, permissions, user_names
from bot.services.config_commands import all_config_lines


@pytest.fixture
def client(monkeypatch, tmp_path):
    try:
        nonebot.get_driver()
    except ValueError:
        nonebot.init(driver="~fastapi", log_level="WARNING")
    monkeypatch.setenv("ALGOQUEST_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "GROUP_CONFIG_PATH", tmp_path / "groups.json")
    monkeypatch.setattr(cfg, "PRIVATE_CONFIG_PATH", tmp_path / "users.json")
    cfg.set_group_config(10, cfg.GroupConfig(mines_enabled=True))
    cfg.set_private_config(15, cfg.GroupConfig(emoji_enabled=True))
    cfg.set_private_config(16, cfg.GroupConfig(algo_enabled=True))

    async def api(action, **params):
        if action == "get_group_list":
            return [{"group_id": 20, "group_name": "乙群"}, {"group_id": 10, "group_name": "甲群"}]
        if action == "get_friend_list":
            return {
                "data": [
                    {"user_id": 15, "nickname": "昵称", "remark": "备注"},
                    {"user_id": 17, "nickname": "普通好友"},
                    {"user_id": 42},
                ]
            }
        pytest.fail(action)

    return SimpleNamespace(self_id="42", call_api=AsyncMock(side_effect=api))


def invoke(monkeypatch, bot, command, uid=100, group=None, args=""):
    plugin = importlib.import_module("bot.plugins." + ("basic" if command == "config" else "mines"))
    matcher = getattr(plugin, command + "_cmd")
    monkeypatch.setattr(plugin, "is_superuser", lambda event: event.user_id == 100)
    monkeypatch.setattr(permissions, "is_superuser", plugin.is_superuser)
    send = AsyncMock()
    finish = AsyncMock(side_effect=FinishedException)
    monkeypatch.setattr(matcher, "send", send)
    monkeypatch.setattr(matcher, "finish", finish)
    event = SimpleNamespace(
        user_id=uid, group_id=group, message_type="private" if group is None else "group", self_id=42
    )
    with pytest.raises(FinishedException):
        if command == "config":
            asyncio.run(plugin.handle_config(bot, event))
        else:
            asyncio.run(plugin.handle_mines(bot, event, Message(args)))
    return [call.args[0] for call in send.await_args_list], finish.call_args.args


def test_all_configuration_only_in_private_for_superuser(client, monkeypatch):
    before = cfg.PRIVATE_CONFIG_PATH.read_bytes()
    for uid, group in ((15, None), (100, 10), (100, 22), (55, None)):
        sent, _ = invoke(monkeypatch, client, "config", uid, group)
        assert not sent
    client.call_api.assert_not_called()
    sent, _ = invoke(monkeypatch, client, "config")
    report = sent[0].extract_plain_text()
    assert "甲群（10）" in report and "mines:enable" in report and "乙群（20）（默认）" in report
    assert "昵称（15）" in report and "普通好友（17）（默认）" in report
    assert "备注" not in report and "（16）" not in report and "（42）" not in report
    friends = report.split("【好友")[1]
    assert "giveup:1" in friends and "emoji:enable" in friends and "mines:" not in friends
    assert cfg.PRIVATE_CONFIG_PATH.read_bytes() == before


def test_partial_results_and_plain_text_pagination(client, monkeypatch):
    monkeypatch.setattr(contacts, "groups", AsyncMock(return_value=None))
    text = "\n".join(asyncio.run(all_config_lines(client)))
    assert "群列表读取失败" in text and "昵称（15）" in text
    lines = [contacts.identity("a\n[CQ:at,qq=all]", str(i)) for i in range(300)]
    pages = list(contacts.report_pages("报告", lines))
    assert len(pages) > 1
    assert all(len(p) == 1 and p[0].type == "text" and len(p.extract_plain_text()) <= 1500 for p in pages)
    assert sum(p.extract_plain_text().count("CQ:at") for p in pages) == 300


def test_overview_protected_and_idle_groups_included(client, monkeypatch):
    monkeypatch.setattr(mines, "active_records", lambda bot: {"10": "[Q][M][@c]8x8-26-9314"})
    monkeypatch.setattr(mines, "play", lambda *a: pytest.fail("unexpected game change"))
    for uid, group, cmd in (
        (15, None, ""),
        (15, None, "rank"),
        (100, None, "5x5"),
        (100, None, "giveup"),
        (15, 20, "rank"),
    ):
        sent, _ = invoke(monkeypatch, client, "mines", uid, group, cmd)
        assert not sent
    client.call_api.assert_not_called()
    sent, _ = invoke(monkeypatch, client, "mines")
    assert "甲群（10）  [Q][M][@c]8x8-26-9314" in sent[0].extract_plain_text()
    assert "乙群（20）  未开局" in sent[0].extract_plain_text()


@pytest.mark.parametrize("uid,group,scope", [(15, 10, "10"), (100, 10, None), (100, None, None)])
def test_rank_scope_images_and_pagination(client, monkeypatch, tmp_path, uid, group, scope):
    ranking = Mock(return_value=[(1, str(10000 + i), 5) for i in range(31)])
    monkeypatch.setattr(mines, "ranking", ranking)
    monkeypatch.setattr(user_names, "resolve_user_names", AsyncMock(return_value={"10000": "玩家😄"}))
    sent, _ = invoke(monkeypatch, client, "mines", uid, group, "ran" if uid == 15 else "rank")
    ranking.assert_called_once_with("42", scope)
    assert len(sent) == 2
    for msg in sent:
        assert len(msg) == 1 and msg[0].type == "image"
        assert ("本群榜" if scope else "跨群总榜") in msg[0].data["summary"]
        data = base64.b64decode(msg[0].data["file"].removeprefix("base64://"))
        with Image.open(BytesIO(data)) as im:
            im.verify()
    assert not list(tmp_path.rglob("*.png"))
