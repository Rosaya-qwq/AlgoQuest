"""/ask: one rendered answer and a merged forward of any available attachments."""
from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, field
from pathlib import Path
import tempfile

import httpx
from nonebot import on_command
from nonebot.adapters.onebot.v11 import Bot, GroupMessageEvent, Message, MessageEvent, MessageSegment, PrivateMessageEvent
from nonebot.log import logger
from nonebot.params import CommandArg
from nonebot.plugin import PluginMetadata

from bot.services.branding import app_name
from bot.services.commands import command_aliases
from bot.services.group_config import conversation_key, search_enabled_for_event
from bot.services.message_refs import quoted_message
from bot.services.permissions import is_bot_self, is_superuser
from bot.services import web_search

__plugin_meta__ = PluginMetadata(name='AI问答', description='把问题和附件直接交给AI，可自行联网。', usage='/ask 问题 [附件]，可以引用图片、GIF或视频。')
search_cmd = on_command('ask', aliases=command_aliases('ask','search','提问','搜索'), priority=5, block=True)


@dataclass
class _ConversationQueue:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    pending: int = 0


_queues: dict[tuple[str, str], _ConversationQueue] = {}


def _reply(event: MessageEvent) -> Message:
    return Message(MessageSegment.reply(event.message_id))


def _images(message: Message) -> list[str]:
    values = []
    for segment in message:
        if segment.type in {'image','mface'}:
            value = str(segment.data.get('url') or segment.data.get('file') or '').strip()
            if value:
                values.append(value)
    return values


def _videos(message: Message) -> list[tuple[str, str]]:
    return [('video', str(segment.data.get('url') or segment.data.get('file') or '').strip())
            for segment in message if segment.type == 'video' and (segment.data.get('url') or segment.data.get('file'))]


@search_cmd.handle()
async def handle_search(bot: Bot, event: MessageEvent, args: Message = CommandArg()) -> None:
    if is_bot_self(event) or not (is_superuser(event) or search_enabled_for_event(event)):
        await search_cmd.finish()
    key = (str(bot.self_id), conversation_key(event))
    queue = _queues.setdefault(key, _ConversationQueue())
    # Count both the owner and FIFO waiters, including during lock handoff.
    queue.pending += 1
    try:
        async with queue.lock:
            await _answer(bot, event, args)
    finally:
        queue.pending -= 1
        if not queue.pending:
            del _queues[key]
    await search_cmd.finish()


async def _answer(bot: Bot, event: MessageEvent, args: Message) -> None:
    try:
        values = _images(event.message)
        media = _videos(event.message)
        quoted = await quoted_message(bot,event)
        if quoted is not None:
            values.extend(_images(quoted))
            media.extend(_videos(quoted))
        values = list(dict.fromkeys(values))
        query = args.extract_plain_text().strip()
        if not query and quoted is not None:
            query = quoted.extract_plain_text().strip()
        media = list(dict.fromkeys(media))
        reply = await web_search.search_web(query,tuple(values),**({'media_values':tuple(media)} if media else {}))
        image_cache: dict[str, bytes] = {}
        with tempfile.TemporaryDirectory(prefix='aq-search-') as temporary:
            try:
                path = await web_search.render_search_image(reply,Path(temporary)/'answer.png',image_cache=image_cache)
                image = MessageSegment.image(path.read_bytes())
                image.data['summary'] = 'AI回答'
                await bot.send(event,_reply(event)+image)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning('Search answer image failed ({})',type(exc).__name__)
                await bot.send(event,_reply(event)+MessageSegment.text('这次图片没生成出来，先看文字吧：\n'+reply.text))
        images = await web_search.collect_images(reply,image_cache=image_cache)
        if images:
            nodes = []
            for index,image in enumerate(images,1):
                segment = MessageSegment.video('base64://'+base64.b64encode(image.data).decode('ascii')) if image.kind == 'video' else MessageSegment.image(image.data)
                content = Message(MessageSegment.text((image.title or f'附件 {index}')+'\n'))+segment
                nodes.append(MessageSegment.node_custom(int(bot.self_id),app_name(),content))
            try:
                if isinstance(event,GroupMessageEvent):
                    await bot.call_api('send_group_forward_msg',group_id=event.group_id,messages=nodes)
                elif isinstance(event,PrivateMessageEvent):
                    await bot.call_api('send_private_forward_msg',user_id=event.user_id,messages=nodes)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning('Search image forward failed ({})',type(exc).__name__)
                await bot.send(event,_reply(event)+MessageSegment.text('回答发了，不过附件转发没成功，等会儿再试一下吧。'))
        else:
            await bot.send(event,_reply(event)+MessageSegment.text('这次没有能发的附件。'))
    except asyncio.CancelledError:
        raise
    except (ValueError,web_search.SearchUnavailable) as exc:
        await bot.send(event,_reply(event)+MessageSegment.text(str(exc)))
    except (httpx.HTTPError,TimeoutError) as exc:
        logger.warning('Search request failed ({})',type(exc).__name__)
        await bot.send(event,_reply(event)+MessageSegment.text('这次连接没成功，等会儿再问一下吧。'))
    except Exception as exc:
        logger.warning('Search failed ({})',type(exc).__name__)
        await bot.send(event,_reply(event)+MessageSegment.text('这次没答完，重新问一下吧。'))
