"""OneBot extensions for manually sent messages from the bot's QQ account."""
from __future__ import annotations

from typing import Literal

from nonebot.adapters.onebot.v11 import Adapter, GroupMessageEvent, PrivateMessageEvent


class PrivateMessageSentEvent(PrivateMessageEvent):
    post_type: Literal["message_sent"]
    target_id: int | None = None
    font: int = 0
    raw_message: str = ""
    sub_type: str = "friend"


class GroupMessageSentEvent(GroupMessageEvent):
    post_type: Literal["message_sent"]
    font: int = 0
    raw_message: str = ""
    sub_type: str = "normal"


def register_self_event_models() -> None:
    Adapter.add_custom_model(PrivateMessageSentEvent, GroupMessageSentEvent)
