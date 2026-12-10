from __future__ import annotations
from bot.services.commands import command_aliases


from pathlib import Path
from typing import Any

from nonebot import on_command
from nonebot.adapters.onebot.v11 import Bot, Event, GroupMessageEvent, Message, MessageSegment
from nonebot.log import logger
from nonebot.plugin import PluginMetadata
from nonebot.params import CommandArg

from bot.services.group_config import algo_enabled_for_event, rank_mode_for_event
from bot.services.permissions import get_event_user_id, is_group_admin, is_superuser
from bot.services.ranklist import get_rank_entries, render_ranklist_image, render_user_rank_image
from bot.services.submission import remove_rank_user


__plugin_meta__ = PluginMetadata(
    name="排行榜",
    description="按 AQ Rating 降序排名，同分按 IMP/H/M/E/CI 过题数向量排序。",
    usage="/ranklist",
)


rank_cmd = on_command("ranklist", aliases=command_aliases('ranklist', '排行榜', '排名'),priority=5, block=True)


@rank_cmd.handle()
async def handle_rank(bot: Bot, event: Event, args: Message = CommandArg()) -> None:
    if isinstance(args,Message) and args.extract_plain_text().strip():
        from bot.plugins.contest import try_rank
        if await try_rank(bot,event,args.extract_plain_text().strip()):
            await rank_cmd.finish()
    superuser = is_superuser(event)
    if not superuser and not algo_enabled_for_event(event):
        await rank_cmd.finish()

    remove_rank_user(str(bot.self_id))
    try:
        can_view_all = superuser or rank_mode_for_event(event) == "all" or await is_group_admin(bot, event)
        if can_view_all:
            user_names = await _resolve_rank_user_names(bot, event)
            image_path = await render_ranklist_image(user_names=user_names, bot_id=str(bot.self_id))
        else:
            user_id = get_event_user_id(event)
            if user_id is None:
                await rank_cmd.finish("没读到你的账号，重新发一下试试。")
            user_names = {user_id: await _resolve_user_name(bot, event, user_id)}
            image_path = await render_user_rank_image(user_id, user_names=user_names, bot_id=str(bot.self_id))
    except Exception:
        logger.exception("Failed to render ranklist")
        await rank_cmd.finish("排行榜没画出来，稍后再试一下。")

    await bot.send(event, Message(MessageSegment.image(Path(image_path).resolve().as_uri())))
    await rank_cmd.finish()


async def _resolve_rank_user_names(bot: Bot, event: Event) -> dict[str, str]:
    entries = get_rank_entries(str(bot.self_id))[:30]
    user_names: dict[str, str] = {}
    for entry in entries:
        user_id = str(entry["user_id"])
        user_names[user_id] = await _resolve_user_name(bot, event, user_id)
    return user_names


async def _resolve_user_name(bot: Bot, event: Event, user_id: str) -> str:
    from bot.services.user_names import resolve_user_name
    return await resolve_user_name(bot,user_id,event=event)


def _pick_display_name(data: Any) -> str | None:
    if not isinstance(data, dict):
        return None
    for key in ("nickname", "user_name"):
        value = str(data.get(key, "")).strip()
        if value:
            return value
    return None
