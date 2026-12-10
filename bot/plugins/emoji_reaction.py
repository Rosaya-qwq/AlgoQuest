from __future__ import annotations
from bot.services.commands import command_aliases


from nonebot import on_command, on_message, on_notice
from nonebot.adapters.onebot.v11 import Bot, Message, MessageEvent, NoticeEvent
from nonebot.log import logger
from nonebot.params import CommandArg
from nonebot.plugin import PluginMetadata

from bot.services.emoji_reaction import (
    auto_unicode_binding_action,
    extract_emoji_id,
    extract_notice_emoji_id,
    is_single_reaction_emoji_message,
    parse_emoji_binding_action,
    remove_unicode_emoji_binding,
    set_unicode_emoji_binding,
)
from bot.services.group_config import emoji_enabled_for_event
from bot.services.emoji_rename import quoted_media, renamed_media
from bot.services.message_refs import quoted_message, reply_message_id as _reply_message_id
from bot.services.permissions import is_superuser


__plugin_meta__ = PluginMetadata(
    name="表情回应与重命名",
    description="贴 QQ 表情回应，或引用图片设置预览名称并重发。",
    usage="/emoji <表情或ID>；引用图片：/emoji <名称>",
)


emoji_cmd = on_command("emoji", aliases=command_aliases('emoji', '贴表情'),priority=4, block=True)
auto_emoji = on_message(priority=20, block=False)
emoji_like_notice = on_notice(priority=20, block=False)


@emoji_cmd.handle()
async def handle_emoji(bot: Bot, event: MessageEvent, args: Message = CommandArg()) -> None:
    superuser = is_superuser(event)
    if (superuser or emoji_enabled_for_event(event)) and _reply_message_id(event) is not None:
        try:
            message = await quoted_message(bot, event)
        except Exception as exc:
            logger.warning(f"Cannot read quoted image for /emoji ({type(exc).__name__})")
            await emoji_cmd.finish("这条引用读不到，重新引用一下图片或表情包。")
        try:
            media = quoted_media(message) if message is not None else None
            renamed = renamed_media(media, args.extract_plain_text()) if media is not None else None
        except ValueError as exc:
            await emoji_cmd.finish(str(exc))
        if renamed is not None:
            try:
                # A pure media message preserves the image's custom preview;
                # adding a text caption would change the conversation preview.
                await bot.send(event, Message(renamed))
            except Exception as exc:
                logger.warning(f"Cannot resend renamed emoji ({type(exc).__name__})")
                await emoji_cmd.finish("这个表情没发出来，可能是原图失效了，或者 SnowLuma 不支持。")
            await emoji_cmd.finish()
    binding_action = parse_emoji_binding_action(args)
    if binding_action is not None:
        if not superuser:
            await emoji_cmd.finish()
        if binding_action.action == "bind":
            changed = set_unicode_emoji_binding(binding_action.emoji, binding_action.emoji_id)
            suffix = "已绑定" if changed else "已经绑过了"
            await emoji_cmd.finish(f"{suffix}：{binding_action.emoji} = {binding_action.emoji_id}")
        removed = remove_unicode_emoji_binding(binding_action.emoji, binding_action.emoji_id)
        if removed:
            await emoji_cmd.finish(f"已删除绑定：{binding_action.emoji} != {binding_action.emoji_id}")
        await emoji_cmd.finish("没找到这个绑定。")

    if not superuser and not emoji_enabled_for_event(event):
        await emoji_cmd.finish()

    emoji_id = extract_emoji_id(args)
    if emoji_id is None:
        await emoji_cmd.finish("表情不可用。")
    auto_binding_action = auto_unicode_binding_action(args)

    target_message_id = _reply_message_id(event) or getattr(event, "message_id", None)
    if target_message_id is None:
        await emoji_cmd.finish("表情不可用。")

    if not await _set_msg_emoji_like(bot, target_message_id, emoji_id):
        await emoji_cmd.finish("表情不可用。")
    if auto_binding_action is not None:
        set_unicode_emoji_binding(auto_binding_action.emoji, auto_binding_action.emoji_id)
    await emoji_cmd.finish()


@auto_emoji.handle()
async def handle_auto_emoji(bot: Bot, event: MessageEvent) -> None:
    superuser = is_superuser(event)
    if not superuser and not emoji_enabled_for_event(event):
        return
    if not is_single_reaction_emoji_message(event.message):
        return

    emoji_id = extract_emoji_id(event.message)
    message_id = getattr(event, "message_id", None)
    if emoji_id is None or message_id is None:
        return
    if not await _set_msg_emoji_like(bot, message_id, emoji_id):
        return
    auto_binding_action = auto_unicode_binding_action(event.message)
    if superuser and auto_binding_action is not None:
        set_unicode_emoji_binding(auto_binding_action.emoji, auto_binding_action.emoji_id)


@emoji_like_notice.handle()
async def handle_emoji_like_notice(bot: Bot, event: NoticeEvent) -> None:
    if not is_superuser(event) and not emoji_enabled_for_event(event):
        return
    if getattr(event, "notice_type", None) != "group_msg_emoji_like":
        return
    if getattr(event, "self_id", None) == getattr(event, "user_id", None):
        return
    if getattr(event, "is_add", True) is False:
        return

    message_id = getattr(event, "message_id", None)
    emoji_id = extract_notice_emoji_id(getattr(event, "likes", None))
    if message_id is None or emoji_id is None:
        return
    await _set_msg_emoji_like(bot, message_id, emoji_id)


async def _set_msg_emoji_like(bot: Bot, message_id: int | str, emoji_id: str) -> bool:
    last_error: Exception | None = None
    payloads = (
        {"message_id": message_id, "emoji_id": str(emoji_id), "set": True},
        {"message_id": message_id, "emoji_id": str(emoji_id)},
    )
    for payload in payloads:
        try:
            await bot.call_api("set_msg_emoji_like", **payload)
            return True
        except Exception as exc:
            last_error = exc
    logger.warning(
        f"Failed to set message emoji like: message_id={message_id}, "
        f"emoji_id={emoji_id}, error={last_error!r}"
    )
    return False
