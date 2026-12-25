"""Configuration replies shared by received commands and the bot's own messages."""

from __future__ import annotations

import asyncio
from nonebot.adapters.onebot.v11 import Bot, Event

from bot.services import contacts, group_config

from bot.services.group_config import (
    config_for_event,
    format_group_config,
    group_id_from_event,
    init_args_to_config,
    parse_init_config_args,
    private_user_from_event,
    set_config_for_event,
)

INIT_USAGE = (
    "用法：/initialize algo:enable（只修改指定项）\n"
    "完整配置：/initialize algo:enable rank:self giveup:2 emoji:disable mines:disable search:disable\n"
    "支持 algo:enable|disable、rank:self|all、giveup:1-999、emoji:enable|disable、mines:enable|disable（仅群聊，简写 min）、search:enable|disable。"
)


def config_label(event: Event) -> str:
    group_id = group_id_from_event(event)
    if group_id is not None:
        return f"当前群（{group_id}）"
    user_id = private_user_from_event(event)
    if user_id is None:
        raise ValueError("无法识别私聊对象；Bot 自身发出的私聊事件需要包含 target_id。")
    return f"当前私聊（用户 {user_id}）"


def update_config_reply(event: Event, text: str) -> str:
    label = config_label(event)
    if group_id_from_event(event) is None and any(
        t.split(":", 1)[0] in {"mines", "min"} for t in text.split()
    ):
        return "扫雷仅限群聊，请在群内发送 /init mines:enable。私聊配置未修改。"
    config = config_for_event(event)
    parsed = parse_init_config_args(text, base=config)
    if parsed is None:
        return INIT_USAGE
    updated = init_args_to_config(parsed)
    set_config_for_event(event, updated)
    return f"{label}的配置改好了。\n" + format_group_config(group_id_from_event(event), updated)


def show_config_reply(event: Event) -> str:
    # Keep a non-command first line. Otherwise a bridge reporting this outgoing
    # message could execute the copyable /initialize line as a new self command.
    return f"{config_label(event)}配置：\n" + format_group_config(
        group_id_from_event(event), config_for_event(event)
    )


async def all_config_lines(bot: Bot) -> list[str]:
    groups, friends = await asyncio.gather(contacts.groups(bot), contacts.friends(bot))
    lines = []
    for label, entries, private in (("群", groups, False), ("好友", friends, True)):
        if entries is None:
            lines.append(f"{label}列表读取失败，请稍后重试。")
            continue
        configs = group_config.contact_configs(private=private)
        default = group_config.DEFAULT_PRIVATE_CONFIG if private else group_config.DEFAULT_GROUP_CONFIG
        lines.append(f"【{label} · {len(entries)}】")
        for uid, name in entries.items():
            config = configs.get(uid, default)
            fields = format_group_config(None if private else uid, config).removeprefix("/initialize ")
            mark = "" if uid in configs else "（默认）"
            lines.append(f"{contacts.identity(name,uid)}{mark}  {fields}")
    return lines
