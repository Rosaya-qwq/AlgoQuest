from bot.services.commands import command_aliases
from nonebot import on_command, on_message
from nonebot.adapters.onebot.v11 import Bot, Event, Message, MessageEvent
from nonebot.params import CommandArg
from nonebot.log import logger
from nonebot.plugin import PluginMetadata
from nonebot.rule import Rule

from bot.services.group_config import (
    bot_enabled_for_event,
    config_exists_for_event,
    config_for_event,
    private_user_from_event,
)
from bot.services.config_commands import INIT_USAGE, all_config_lines, show_config_reply, update_config_reply
from bot.services.contacts import report_pages
from bot.services.problem_random import difficulty_usage
from bot.services.help_text import admin_help_text, group_help_text
from bot.services.permissions import can_manage_config, is_group_admin, is_superuser, is_administrator
from bot.services.ping import ping_image


__plugin_meta__ = PluginMetadata(
    name="基础指令",
    description="查看帮助，看看机器人在不在。",
    usage="/help\n/ping\n/giveup <codeforces|atcoder> <难度>\n/current <codeforces|atcoder> <难度>\n/submit <codeforces|atcoder> <难度> <题解描述>\n/ranklist",
)


help_cmd = on_command("help", aliases=command_aliases('help', '帮助'),priority=5, block=True)
ping_cmd = on_command("ping", aliases=command_aliases('ping', '状态'),priority=5, block=True)
init_cmd = on_command("initialize", aliases=command_aliases('initialize', '初始化'),priority=4, block=True)
config_cmd = on_command("configuration", aliases=command_aliases('configuration', '配置'),priority=5, block=True)


def _is_status_message(event: Event) -> bool:
    return isinstance(event, MessageEvent) and event.get_plaintext().strip() == "#sl"


status_cmd = on_message(rule=Rule(_is_status_message), priority=3, block=True)


@status_cmd.handle()
async def handle_status(bot: Bot, event: Event) -> None:
    if not is_superuser(event):
        await status_cmd.finish()
    try:
        status = await bot.call_api("get_status")
    except Exception:
        await status_cmd.finish("没查到 SnowLuma 的状态，稍后再试一下。")
    if not isinstance(status, dict):
        await status_cmd.finish("没查到 SnowLuma 的状态，稍后再试一下。")
    online = "在线" if status.get("online") else "离线"
    seconds = status.get("time")
    uptime = f"，运行 {int(seconds)} 秒" if isinstance(seconds, (int, float)) and seconds >= 0 else ""
    await status_cmd.finish(f"SnowLuma {online}{uptime}")


@help_cmd.handle()
async def handle_help(bot: Bot, event: Event) -> None:
    from dataclasses import replace
    superuser=is_superuser(event)
    private=private_user_from_event(event) is not None
    admin=superuser or (await is_administrator(bot,event) if private else await is_group_admin(bot,event))
    if not superuser and not admin and not private and not bot_enabled_for_event(event):
        await help_cmd.finish()
    config=config_for_event(event)
    if superuser:
        config=replace(config,algo_enabled=True,emoji_enabled=True,mines_enabled=True,search_enabled=True)
    help_text=group_help_text(config,private=private)
    if admin:
        help_text+='\n\n'+('超级管理员命令：' if superuser else '管理员命令：')+'\n'+admin_help_text(superuser=superuser)
    if config.algo_enabled:
        help_text+='\n\n'+difficulty_usage()
    await help_cmd.finish(help_text)


@ping_cmd.handle()
async def handle_ping(event: Event) -> None:
    if not is_superuser(event) and not bot_enabled_for_event(event):
        await ping_cmd.finish()
    try:
        image = ping_image()
    except (ValueError, OSError) as exc:
        logger.warning(f"Cannot load /ping image ({type(exc).__name__}); sending pong")
        await ping_cmd.finish("pong")
    if image is None:
        await ping_cmd.finish("pong")
    try:
        await ping_cmd.send(Message(image))
    except Exception as exc:
        logger.warning(f"Cannot send /ping image ({type(exc).__name__}); sending pong")
        await ping_cmd.finish("pong")
    await ping_cmd.finish()


@init_cmd.handle()
async def handle_init(event: Event, args: Message = CommandArg()) -> None:
    if not can_manage_config(event):
        await init_cmd.finish()
    try:
        reply = update_config_reply(event, args.extract_plain_text())
    except (OSError, ValueError) as exc:
        logger.warning(f"Cannot update conversation configuration ({type(exc).__name__})")
        await init_cmd.finish("配置没改成，可能没读到群号或私聊对象，也可能是文件写不了。")
    await init_cmd.finish(reply)


@config_cmd.handle()
async def handle_config(bot: Bot, event: Event) -> None:
    if not can_manage_config(event) and not config_exists_for_event(event):
        await config_cmd.finish()
    try:
        if is_superuser(event) and private_user_from_event(event) == str(event.user_id):
            for page in report_pages("全部会话配置", await all_config_lines(bot)):
                await config_cmd.send(page)
            await config_cmd.finish()
        reply = show_config_reply(event)
    except (OSError, ValueError):
        await config_cmd.finish("没读到这里的配置。")
    await config_cmd.finish(reply)


def _init_usage() -> str:
    return INIT_USAGE
