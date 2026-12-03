"""Notify each configured superuser privately about explicit group @mentions."""
from __future__ import annotations

from collections import OrderedDict
import time

from nonebot import get_driver
from nonebot.adapters.onebot.v11 import Bot, GroupMessageEvent, Message, MessageSegment
from nonebot.log import logger

_seen: OrderedDict[tuple[str, int, int], float] = OrderedDict()


def explicitly_mentions_bot(event: GroupMessageEvent) -> bool:
    if not isinstance(event, GroupMessageEvent) or event.user_id == event.self_id:
        return False
    original = event.original_message
    return any(segment.type == "at" and str(segment.data.get("qq", "")) == str(event.self_id) for segment in original)


async def notify_superusers(bot: Bot, event: GroupMessageEvent) -> int:
    if not explicitly_mentions_bot(event):
        return 0
    recipients = sorted({str(uid) for uid in get_driver().config.superusers if str(uid).isdecimal() and int(uid) > 0 and str(uid) != str(bot.self_id)})
    if not recipients:
        return 0
    now = time.monotonic()
    while _seen and (next(iter(_seen.values())) < now - 300 or len(_seen) >= 4096):
        _seen.popitem(last=False)
    key = (str(bot.self_id), event.group_id, event.message_id)
    if key in _seen:
        return 0
    _seen[key] = now
    group_name = "未知群名"
    try:
        info = await bot.call_api("get_group_info", group_id=event.group_id, no_cache=False)
        if isinstance(info, dict) and info.get("group_name"):
            group_name = str(info["group_name"])
    except Exception as exc:
        logger.warning(f"Cannot resolve mention group name ({type(exc).__name__})")
    sender = event.sender.card or event.sender.nickname or str(event.user_id)
    message = Message(MessageSegment.text(
        f"有人在群里 @ 了机器人。\n群：{group_name}（{event.group_id}）\n"
        f"发送者：{sender}（{event.user_id}）"
    ))
    sent = 0
    for uid in recipients:
        try:
            await bot.call_api("send_private_msg", user_id=int(uid), message=message)
            sent += 1
        except Exception as exc:
            logger.warning(f"Cannot deliver bot-mention notification to superuser {uid} ({type(exc).__name__})")
    return sent
