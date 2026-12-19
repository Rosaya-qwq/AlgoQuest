"""OneBot contact lists and plain-text reports for the current account."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from nonebot.adapters.onebot.v11 import Bot, Message, MessageSegment
from nonebot.log import logger


def identity(name: str, uid: str) -> str:
    # Contact names may include line breaks or literal CQ syntax.
    return f"{' '.join(name.split())[:80]}（{uid}）"


async def _contacts(bot: Bot, api: str, key: str, field: str, fallback: str) -> dict[str, str] | None:
    try:
        rows = await asyncio.wait_for(bot.call_api(api), timeout=6)
        if isinstance(rows, dict):
            rows = rows.get("data")
        if not isinstance(rows, list):
            raise ValueError("Invalid contact list")
        contacts = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            uid = str(row.get(key, ""))
            if not uid.isdecimal() or int(uid) <= 0 or (key == "user_id" and uid == str(bot.self_id)):
                continue
            contacts[uid] = str(row.get(field) or "").strip() or fallback
        return dict(sorted(contacts.items(), key=lambda item: int(item[0])))
    except Exception as exc:
        logger.warning(f"Cannot load {api} ({type(exc).__name__})")
        return None


async def groups(bot: Bot) -> dict[str, str] | None:
    return await _contacts(bot, "get_group_list", "group_id", "group_name", "未知群名")


async def friends(bot: Bot) -> dict[str, str] | None:
    return await _contacts(bot, "get_friend_list", "user_id", "nickname", "未知昵称")


def report_pages(title: str, lines: list[str], limit: int = 1500) -> Iterator[Message]:
    """Keep complete entries together, repeat the heading and never interpret names as CQ tags."""
    page = title
    for line in lines:
        if len(page) + len(line) + 1 > limit and page != title:
            yield Message(MessageSegment.text(page))
            page = title + "（续）"
        page += "\n" + line
    yield Message(MessageSegment.text(page))
