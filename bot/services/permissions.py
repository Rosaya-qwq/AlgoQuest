from __future__ import annotations

from nonebot import get_driver
from nonebot.adapters.onebot.v11 import Bot, Event, GroupMessageEvent, MessageEvent, PrivateMessageEvent
import asyncio


def get_event_user_id(event: Event) -> str | None:
    if isinstance(event, MessageEvent):
        return str(event.user_id)
    user_id = getattr(event, "user_id", None)
    return str(user_id) if user_id is not None else None


def is_superuser(event: Event) -> bool:
    user_id = get_event_user_id(event)
    if user_id is None:
        return False
    return user_id in set(get_driver().config.superusers)


def is_bot_self(event: Event) -> bool:
    user_id = get_event_user_id(event)
    self_id = getattr(event, "self_id", None)
    return user_id is not None and self_id is not None and user_id == str(self_id)


def can_manage_config(event: Event) -> bool:
    return is_bot_self(event) or is_superuser(event)


async def is_group_admin_or_superuser(bot: Bot, event: Event) -> bool:
    if is_superuser(event):
        return True
    return await is_group_admin(bot, event)


async def is_group_admin(bot: Bot, event: Event) -> bool:
    if not isinstance(event, GroupMessageEvent):
        return False
    user_id = get_event_user_id(event)
    if user_id is None:
        return False
    try:
        info = await bot.call_api(
            "get_group_member_info",
            group_id=event.group_id,
            user_id=int(user_id),
            no_cache=False,
        )
    except Exception:
        return False
    role = str(info.get("role", "")) if isinstance(info, dict) else ""
    return role in {"owner", "admin"}


async def is_administrator(bot: Bot,event: Event) -> bool:
    """Private admin commands require an actual role in an enabled algo group."""
    if is_superuser(event): return True
    if isinstance(event,GroupMessageEvent): return await is_group_admin(bot,event)
    if not isinstance(event,PrivateMessageEvent): return False
    from bot.services.group_config import algo_group_ids
    limit=asyncio.Semaphore(4)
    async def check(gid):
        async with limit:
            try:
                info=await asyncio.wait_for(bot.call_api('get_group_member_info',group_id=int(gid),user_id=event.user_id,no_cache=True),timeout=4)
                return isinstance(info,dict) and info.get('role') in {'owner','admin'}
            except Exception:
                return False
    return any(await asyncio.gather(*(check(gid) for gid in algo_group_ids())))
