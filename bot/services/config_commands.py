"""Configuration replies shared by received commands and the bot's own messages."""
from __future__ import annotations

from nonebot.adapters.onebot.v11 import Event

from bot.services.group_config import (
    config_for_event, format_group_config, group_id_from_event, init_args_to_config,
    parse_init_config_args, private_user_from_event, set_config_for_event,
)

INIT_USAGE = (
    "用法：/initialize algo:enable（只修改指定项）\n"
    "完整配置：/initialize algo:enable rank:self giveup:2 emoji:disable\n"
    "支持 algo:enable|disable、rank:self|all、giveup:1-999、emoji:enable|disable。"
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
    return f"{config_label(event)}配置：\n" + format_group_config(group_id_from_event(event), config_for_event(event))
