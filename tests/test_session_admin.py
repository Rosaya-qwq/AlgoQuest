import asyncio
from collections import OrderedDict
import importlib
import json
from unittest.mock import AsyncMock

import nonebot
from nonebot.adapters.onebot.v11 import Adapter, GroupMessageEvent, Message, MessageSegment, PrivateMessageEvent
from nonebot.exception import FinishedException, IgnoredException
import pytest

from bot.services import group_config as config
from bot.services import mention_notifications as notices
from bot.services.group_config import GroupConfig
from bot.services.permissions import can_manage_config, is_superuser
from bot.services.self_events import PrivateMessageSentEvent, GroupMessageSentEvent


@pytest.fixture
def runtime(monkeypatch, tmp_path):
    try:
        driver = nonebot.get_driver()
    except ValueError:
        nonebot.init(driver="~fastapi", log_level="WARNING")
        driver = nonebot.get_driver()
    monkeypatch.setattr(driver.config, "superusers", {"90001", "90002"})
    monkeypatch.setattr(config, "GROUP_CONFIG_PATH", tmp_path / "groups.json")
    monkeypatch.setattr(config, "PRIVATE_CONFIG_PATH", tmp_path / "private.json")
    plugin = importlib.import_module("bot.plugins.session_admin")
    monkeypatch.setattr(plugin, "_self_seen", OrderedDict())
    monkeypatch.setattr(notices, "_seen", OrderedDict())
    return plugin


def event(*, user=20000, target=None, group=None, message="", sent=False, message_id=1, with_font=True):
    payload = {
        "time": 1, "self_id": 10000, "post_type": "message_sent" if sent else "message",
        "message_type": "group" if group is not None else "private",
        "sub_type": "normal" if group is not None else "friend", "user_id": user,
        "message_id": message_id, "message": Message(message), "raw_message": str(message),
        "sender": {"user_id": user, "nickname": "Alice", "card": "群名片"},
    }
    if with_font:
        payload["font"] = 0
    if group is not None:
        payload["group_id"] = group
    if target is not None:
        payload["target_id"] = target
    return Adapter.json_to_event(payload)


def bot(handler=None):
    from types import SimpleNamespace

    return SimpleNamespace(self_id="10000", call_api=AsyncMock(side_effect=handler))


def handle_self(runtime, client, message):
    with pytest.raises(IgnoredException):
        asyncio.run(runtime.handle_self_config(client, message))


def capture_matcher(monkeypatch, matcher):
    messages = []

    async def finish(message=None):
        if message is not None:
            messages.append(message)
        raise FinishedException

    async def send(message):
        messages.append(message)

    monkeypatch.setattr(matcher, "finish", finish)
    monkeypatch.setattr(matcher, "send", send)
    return messages


@pytest.mark.parametrize("group,model", [(None, PrivateMessageSentEvent), (30000, GroupMessageSentEvent)])
def test_snowluma_sent_event_models_accept_missing_font(runtime, group, model):
    outgoing = event(user=10000, target=20000, group=group, message="/initialize algo:enable", sent=True, with_font=False)
    assert isinstance(outgoing, model)
    assert outgoing.font == 0


@pytest.mark.parametrize("sent", [True, False])
def test_bot_self_authorizes_recipient_only_and_permission_survives_reload(runtime, sent):
    client = bot()
    outgoing = event(user=10000, target=20000, message="/initialize algo:enable", sent=sent)
    handle_self(runtime, client, outgoing)
    assert config.get_private_config("20000").algo_enabled
    assert config.get_private_config("20000").giveup_count == 1
    assert not config.get_private_config("20001").algo_enabled
    assert not config.get_private_config("10000").algo_enabled
    assert not config.get_group_config("20000").algo_enabled
    saved = json.loads(config.PRIVATE_CONFIG_PATH.read_text())
    assert set(saved["users"]) == {"20000"}
    call = client.call_api.call_args
    assert call.args == ("send_private_msg",) and call.kwargs["user_id"] == 20000
    handle_self(runtime, client, event(user=10000, target=20000, message="/initialize algo:disable", sent=sent, message_id=2))
    assert not config.algo_enabled_for_event(event(user=20000))


def test_self_account_can_update_group_configuration_partially(runtime):
    config.set_group_config("30000", GroupConfig(algo_enabled=True, rank_mode="all", giveup_count=4, emoji_enabled=True))
    client = bot()
    handle_self(runtime, client, event(user=10000, group=30000, message="/initialize algo:disable", sent=True))
    assert config.get_group_config("30000") == GroupConfig(rank_mode="all", giveup_count=4, emoji_enabled=True)
    assert client.call_api.call_args.args == ("send_group_msg",)
    assert client.call_api.call_args.kwargs["group_id"] == 30000
    assert not config.PRIVATE_CONFIG_PATH.exists()


def test_regular_user_cannot_grant_permissions_or_become_superuser(runtime, monkeypatch):
    basic = importlib.import_module("bot.plugins.basic")
    capture_matcher(monkeypatch, basic.init_cmd)
    ordinary = event(user=20000, target=20001, message="/initialize algo:enable")
    assert not can_manage_config(ordinary)
    asyncio.run(runtime.handle_self_config(bot(), ordinary))
    with pytest.raises(FinishedException):
        asyncio.run(basic.handle_init(ordinary, Message("algo:enable")))
    assert not config.PRIVATE_CONFIG_PATH.exists()
    config.set_private_config("20000", GroupConfig(algo_enabled=True))
    assert config.algo_enabled_for_event(ordinary)
    assert not is_superuser(ordinary) and not can_manage_config(ordinary)
    assert not config.config_for_event(event(user=20001)).algo_enabled


def test_regular_user_cannot_update_an_enabled_group(runtime, monkeypatch):
    basic = importlib.import_module("bot.plugins.basic")
    capture_matcher(monkeypatch, basic.init_cmd)
    previous = GroupConfig(algo_enabled=True)
    config.set_group_config("30000", previous)
    with pytest.raises(FinishedException):
        asyncio.run(basic.handle_init(event(user=20000, group=30000), Message("algo:disable")))
    assert config.get_group_config("30000") == previous


def test_incoming_private_target_id_cannot_redirect_another_users_permission(runtime):
    config.set_private_config("20000", GroupConfig(algo_enabled=True))
    incoming = event(user=20001, target=20000)
    assert config.private_user_from_event(incoming) == "20001"
    assert not config.algo_enabled_for_event(incoming)


def test_missing_recipient_does_not_authorize_the_bot_or_send_to_someone_else(runtime):
    client = bot()
    handle_self(runtime, client, event(user=10000, message="/initialize algo:enable", sent=True))
    assert not config.PRIVATE_CONFIG_PATH.exists()
    client.call_api.assert_not_called()


def test_self_config_echo_cannot_loop_and_duplicate_events_are_ignored(runtime):
    client = bot()
    query = event(user=10000, target=20000, message="/configuration", sent=True)
    handle_self(runtime, client, query)
    reply = client.call_api.call_args.kwargs["message"]
    assert reply.startswith("当前私聊") and "\n/initialize " in reply
    handle_self(runtime, client, event(user=10000, target=20000, message=reply, sent=True, message_id=2))
    handle_self(runtime, client, query)
    assert client.call_api.await_count == 1
    assert not config.PRIVATE_CONFIG_PATH.exists()


def test_authorized_private_cur_works_and_other_users_stay_disabled(runtime, monkeypatch):
    problem_plugin = importlib.import_module("bot.plugins.problem_random")
    config.set_private_config("20000", GroupConfig(algo_enabled=True, giveup_count=1))
    capture_matcher(monkeypatch, problem_plugin.cur_cmd)
    sample = object()
    monkeypatch.setattr(problem_plugin, "get_current_problem", lambda *args, **kwargs: sample)
    deliver = AsyncMock()
    monkeypatch.setattr(problem_plugin, "send_problem_image", deliver)
    client = bot()
    for user in (20000, 20001):
        with pytest.raises(FinishedException):
            asyncio.run(problem_plugin.handle_cur(client, event(user=user), Message("cf easy")))
    assert deliver.await_count == 1
    assert deliver.call_args.args[1].user_id == 20000


def test_authorized_private_help_and_ping_are_not_gated_by_group_config(runtime, monkeypatch):
    basic = importlib.import_module("bot.plugins.basic")
    config.set_private_config("20000", GroupConfig(algo_enabled=True, giveup_count=1))
    incoming = event(user=20000)
    replies = capture_matcher(monkeypatch, basic.help_cmd)
    with pytest.raises(FinishedException):
        asyncio.run(basic.handle_help(bot(), incoming))
    assert "/current <codeforces|atcoder>" in replies[0] and "群成员" not in replies[0]
    assert "管理员命令" not in replies[0]
    pong = capture_matcher(monkeypatch, basic.ping_cmd)
    monkeypatch.setattr(basic, "ping_image", lambda: None)
    with pytest.raises(FinishedException):
        asyncio.run(basic.handle_ping(incoming))
    assert pong == ["pong"]


def test_private_vote_and_cooldown_scopes_are_independent(runtime):
    first, second, group = event(user=20000), event(user=20001), event(group=20000)
    assert config.giveup_count_for_event(first) == 1
    assert len({config.conversation_key(item) for item in (first, second, group)}) == 3


@pytest.mark.parametrize("content", ['{"users":{"20000":{"algo_enabled":"false"}}}', 'not json', '[]'])
def test_invalid_private_permission_file_fails_closed(runtime, content):
    config.PRIVATE_CONFIG_PATH.write_text(content)
    assert not config.algo_enabled_for_event(event())


def test_partial_init_preserves_unspecified_settings_and_rejects_bad_keys(runtime):
    current = GroupConfig(rank_mode="all", giveup_count=4, emoji_enabled=True)
    parsed = config.parse_init_config_args("algo:enable", base=current)
    assert config.init_args_to_config(parsed) == GroupConfig(algo_enabled=True, rank_mode="all", giveup_count=4, emoji_enabled=True)
    for invalid in ("", "algo:on", "algo:enable algo:disable", "admin:enable", "giveup:0"):
        assert config.parse_init_config_args(invalid, base=current) is None


def test_explicit_group_mention_notifies_all_superusers_even_if_group_disabled(runtime, monkeypatch):
    monkeypatch.setattr(nonebot.get_driver().config, "superusers", {"90001", "90002", "10000", "not-a-qq-id"})
    client = bot(lambda api, **kwargs: {"group_name": "测试算法群"} if api == "get_group_info" else {"message_id": 99})
    incoming = event(group=30000, message=Message([MessageSegment.at(10000), MessageSegment.text("来看看")]))
    incoming.message = Message("来看看")  # Adapter already removed the leading @.
    assert notices.explicitly_mentions_bot(incoming)
    assert not config.algo_enabled_for_event(incoming)
    assert asyncio.run(notices.notify_superusers(client, incoming)) == 2
    deliveries = [call for call in client.call_api.call_args_list if call.args == ("send_private_msg",)]
    assert {call.kwargs["user_id"] for call in deliveries} == {90001, 90002}
    for call in deliveries:
        text = str(call.kwargs["message"])
        assert "测试算法群（30000）" in text and "Alice（20000）" in text
    assert asyncio.run(notices.notify_superusers(client, incoming)) == 0


def test_mentions_of_others_all_self_messages_or_replies_do_not_notify(runtime):
    client = bot()
    candidates = [
        event(group=30000, message=MessageSegment.at(20001)),
        event(group=30000, message=MessageSegment.at("all")),
        event(group=30000, message="只引用机器人回复"),
        event(user=10000, group=30000, message=MessageSegment.at(10000)),
        event(message=MessageSegment.at(10000)),
    ]
    for item in candidates:
        assert not notices.explicitly_mentions_bot(item)
        assert asyncio.run(notices.notify_superusers(client, item)) == 0
    client.call_api.assert_not_called()


def test_group_lookup_and_one_private_delivery_failure_do_not_block_other_superuser(runtime):
    def handler(api, **kwargs):
        if api == "get_group_info" or kwargs.get("user_id") == 90001:
            raise RuntimeError("unavailable")
        return {"message_id": 99}

    client = bot(handler)
    incoming = event(group=30000, message=MessageSegment.at(10000))
    assert asyncio.run(notices.notify_superusers(client, incoming)) == 1
    calls = [call for call in client.call_api.call_args_list if call.args == ("send_private_msg",)]
    assert len(calls) == 2
    assert all("30000" in str(call.kwargs["message"]) for call in calls)


def test_notification_names_are_plain_text_not_interpreted_as_cq_media(runtime):
    client = bot(lambda api, **kwargs: {"group_name": "群[CQ:image,file=https://invalid.example/x]"} if api == "get_group_info" else {})
    incoming = event(group=30000, message=MessageSegment.at(10000))
    incoming.sender.card = "名片[CQ:at,qq=all]"
    assert asyncio.run(notices.notify_superusers(client, incoming)) == 2
    deliveries = [call for call in client.call_api.call_args_list if call.args == ("send_private_msg",)]
    for call in deliveries:
        message = call.kwargs["message"]
        assert len(message) == 1 and message[0].type == "text"
        assert "[CQ:image," in message[0].data["text"]


def adapter_bot(monkeypatch, handler):
    from types import SimpleNamespace
    from nonebot.adapters.onebot.v11 import Bot

    adapter = SimpleNamespace(config=nonebot.get_driver().config, get_name=lambda: "OneBot V11")
    client = Bot(adapter, "10000")
    monkeypatch.setattr(client, "call_api", AsyncMock(side_effect=handler))
    blacklist = importlib.import_module("bot.plugins.blacklist")
    monkeypatch.setattr(blacklist, "is_blacklisted", lambda _: False)
    return client


def test_real_nonebot_event_pipeline_handles_self_sent_private_config(runtime, monkeypatch):
    client = adapter_bot(monkeypatch, lambda *args, **kwargs: {"message_id": 55})
    outgoing = event(user=10000, target=20000, message="/initialize algo:enable", sent=True, with_font=False)
    asyncio.run(client.handle_event(outgoing))
    assert config.get_private_config("20000").algo_enabled
    deliveries = [call for call in client.call_api.call_args_list if call.args == ("send_private_msg",)]
    assert len(deliveries) == 1 and deliveries[0].kwargs["user_id"] == 20000


def test_real_nonebot_event_pipeline_detects_mention_after_adapter_strips_it(runtime, monkeypatch):
    client = adapter_bot(monkeypatch, lambda api, **kwargs: {"group_name": "集成测试群"} if api == "get_group_info" else {"message_id": 55})
    incoming = event(group=30000, message=Message([MessageSegment.at(10000), MessageSegment.text("来看看")]))
    asyncio.run(client.handle_event(incoming))
    assert all(segment.type != "at" for segment in incoming.message)
    deliveries = [call for call in client.call_api.call_args_list if call.args == ("send_private_msg",)]
    assert len(deliveries) == 2
    assert all("集成测试群（30000）" in str(call.kwargs["message"]) for call in deliveries)
