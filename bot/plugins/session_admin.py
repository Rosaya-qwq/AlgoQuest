"""Self-account configuration and private superuser notifications."""
from __future__ import annotations

from collections import OrderedDict
import time

from nonebot import on_message
from nonebot.adapters.onebot.v11 import Bot, Event, GroupMessageEvent, MessageEvent
from nonebot.exception import IgnoredException
from nonebot.log import logger
from nonebot.message import event_preprocessor
from nonebot.plugin import PluginMetadata
from nonebot.rule import Rule

from bot.services.config_commands import show_config_reply, update_config_reply
from bot.services.group_config import conversation_key, group_id_from_event, private_user_from_event
from bot.services.mention_notifications import explicitly_mentions_bot, notify_superusers
from bot.services.permissions import is_bot_self
from bot.services.commands import matches_command
from bot.services.self_events import register_self_event_models

__plugin_meta__ = PluginMetadata(
    name="会话授权与提醒", description="Bot 自身管理群/私聊权限；群内 @Bot 时私聊通知超管。",
    usage="Bot 账号给目标私聊发送 /initialize algo:enable",
)
register_self_event_models()
_self_seen: OrderedDict[tuple[str, str, int], float] = OrderedDict()
mention_cmd = on_message(rule=Rule(explicitly_mentions_bot), priority=1, block=False)


@mention_cmd.handle()
async def handle_mention(bot: Bot, event: GroupMessageEvent) -> None:
    await notify_superusers(bot, event)


@event_preprocessor
async def handle_self_config(bot: Bot, event: Event) -> None:
    if not isinstance(event, MessageEvent) or not is_bot_self(event):
        return
    text = event.get_plaintext().strip()
    pieces = text.split(maxsplit=1)
    command = pieces[0] if pieces else ""
    arguments = pieces[1] if len(pieces) > 1 else ""
    if not (matches_command(command,'initialize','初始化') or matches_command(command,'configuration','配置')):
        raise IgnoredException("ignore bot's own non-configuration message")
    now = time.monotonic()
    while _self_seen and (next(iter(_self_seen.values())) < now - 300 or len(_self_seen) >= 4096):
        _self_seen.popitem(last=False)
    key = (str(bot.self_id), conversation_key(event), event.message_id)
    if key in _self_seen:
        raise IgnoredException("duplicate self configuration message")
    _self_seen[key] = now
    group_id = group_id_from_event(event)
    private_id = private_user_from_event(event)
    if group_id is None and private_id is None:
        logger.warning("Cannot apply self-sent private configuration: recipient target_id is missing")
        raise IgnoredException("missing self-message recipient")
    try:
        if matches_command(command,'configuration','配置'):
            reply = show_config_reply(event)
        else:
            reply = update_config_reply(event, arguments)
    except (OSError, ValueError) as exc:
        logger.warning(f"Cannot update self-message configuration ({type(exc).__name__})")
        reply = "这里的配置暂时读写不了，检查一下服务器的文件权限。"
    try:
        if group_id is not None:
            await bot.call_api("send_group_msg", group_id=int(group_id), message=reply)
        else:
            await bot.call_api("send_private_msg", user_id=int(private_id), message=reply)
    except Exception as exc:
        logger.warning(f"Cannot reply to self-message configuration ({type(exc).__name__})")
    raise IgnoredException("self configuration handled")
