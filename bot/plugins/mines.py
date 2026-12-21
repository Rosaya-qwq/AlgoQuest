"""NoneBot entry point for the local mines judge."""

import asyncio
import sqlite3
import subprocess
import unicodedata

from nonebot import on_command
from nonebot.adapters.onebot.v11 import Bot, Message, MessageEvent, MessageSegment
from nonebot.log import logger
from nonebot.params import CommandArg
from nonebot.plugin import PluginMetadata

from bot.services import contacts, mines, mines_render, ranklist, user_names
from bot.services.commands import command_aliases
from bot.services.group_config import group_id_from_event, mines_enabled_for_event, private_user_from_event
from bot.services.permissions import is_superuser

__plugin_meta__ = PluginMetadata(
    name="扫雷", description="解题库中的扫雷变体，验证每步推理。", usage=mines.HELP
)
mines_cmd = on_command("mines", aliases=command_aliases("mines", "扫雷"), priority=5, block=True)


async def _send_ranking(bot: Bot, event: MessageEvent, group: str | None) -> None:
    rows = await asyncio.to_thread(mines.ranking, str(bot.self_id), group)
    title = "扫雷 · 跨群总榜" if group is None else "扫雷 · 本群榜"
    limit = 30
    pages = max(1, (len(rows) + limit - 1) // limit)
    for page in range(pages):
        chunk = rows[page * limit : (page + 1) * limit]
        ids = [uid for _, uid, _ in chunk]
        names, avatars = await asyncio.gather(
            user_names.resolve_user_names(bot, ids, event=event), ranklist._download_avatars(ids, size=60)
        )
        try:
            png = await asyncio.to_thread(
                mines_render.rank_image, title, chunk, names, avatars, page + 1, pages
            )
        finally:
            for avatar in avatars.values():
                avatar.close()
        segment = MessageSegment.image(png)
        segment.data["summary"] = title
        await mines_cmd.send(Message(segment))


async def _send_overview(bot: Bot) -> None:
    groups, records = await asyncio.gather(
        contacts.groups(bot), asyncio.to_thread(mines.active_records, str(bot.self_id))
    )
    lines = []
    if groups is None:
        lines.append("群列表读取失败，以下仅列出本地有进度的群。")
        groups = {gid: "未知群名" for gid in records}
    for gid, name in groups.items():
        lines.append(f"{contacts.identity(name,gid)}  {records.get(gid,'未开局')}")
    for page in contacts.report_pages("各群扫雷进度", lines or ["当前未加入任何群。"]):
        await mines_cmd.send(page)


@mines_cmd.handle()
async def handle_mines(bot: Bot, event: MessageEvent, args: Message = CommandArg()) -> None:
    group = group_id_from_event(event)
    admin = is_superuser(event)
    uid = str(event.user_id)
    text = args.extract_plain_text().strip()
    rank = unicodedata.normalize("NFKC", text).lower() in mines.RANK_COMMANDS
    if group is None:
        if not admin or private_user_from_event(event) != uid or (text and not rank):
            await mines_cmd.finish()
    elif not admin and not mines_enabled_for_event(event):
        await mines_cmd.finish()
    try:
        if rank:
            await _send_ranking(bot, event, None if admin else group)
            await mines_cmd.finish()
        if group is None:
            await _send_overview(bot)
            await mines_cmd.finish()
        reply = await asyncio.to_thread(mines.play, str(bot.self_id), group, text, uid)
    except mines.InvalidMove as exc:
        await mines_cmd.finish(str(exc))
    except subprocess.TimeoutExpired:
        await mines_cmd.finish("本次推理超时，无法判定。原棋盘未变，可以换一个格子。")
    except (OSError, sqlite3.Error, subprocess.SubprocessError, RuntimeError, ValueError) as exc:
        logger.warning(f"Mines request failed ({type(exc).__name__})")
        await mines_cmd.finish("扫雷服务暂时不可用，请稍后再试。")
    if reply.accepted:
        nickname = getattr(getattr(event, "sender", None), "nickname", None)
        try:
            await asyncio.to_thread(user_names.remember_user_name, str(bot.self_id), uid, nickname)
        except (OSError, sqlite3.Error):
            logger.warning("Cannot update mines player's cached display name")
    message = Message(MessageSegment.text(reply.message)) if reply.message else Message()
    if reply.image:
        for summary, content in ((reply.summary, reply.image), *reply.extra_images):
            segment = MessageSegment.image(content)
            segment.data["summary"] = summary
            message.append(segment)
    try:
        await mines_cmd.send(message)
    except Exception as exc:
        logger.warning(f"Mines reply failed ({type(exc).__name__})")
        await mines_cmd.finish(reply.message + ("\n图片未能发送。" if reply.image else ""))
    await mines_cmd.finish()
