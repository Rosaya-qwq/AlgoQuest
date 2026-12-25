"""/search: one rendered answer, followed by one merged image forward."""
from __future__ import annotations

import asyncio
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

__plugin_meta__ = PluginMetadata(name='联网搜索', description='结合文字和图片搜索，GPT优先，DeepSeek回退。', usage='/search 关键词 [图片]，也可以引用图片。')
search_cmd = on_command('search', aliases=command_aliases('search','搜索'), priority=5, block=True)
_active: set[tuple[str,str]] = set()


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


@search_cmd.handle()
async def handle_search(bot: Bot, event: MessageEvent, args: Message = CommandArg()) -> None:
    if is_bot_self(event) or not (is_superuser(event) or search_enabled_for_event(event)):
        await search_cmd.finish()
    key = (str(bot.self_id),conversation_key(event))
    if key in _active:
        await search_cmd.finish(_reply(event)+MessageSegment.text('这个会话还有一个搜索没结束，等它返回后再发。'))
    _active.add(key)
    try:
        values = _images(event.message)
        quoted = await quoted_message(bot,event)
        if quoted is not None:
            values.extend(_images(quoted))
        values = list(dict.fromkeys(values))
        query = args.extract_plain_text().strip()
        if not query and quoted is not None:
            query = quoted.extract_plain_text().strip()
        reply = await web_search.search_web(query,tuple(values))
        with tempfile.TemporaryDirectory(prefix='aq-search-') as temporary:
            try:
                path = await web_search.render_search_image(reply,Path(temporary)/'answer.png')
                image = MessageSegment.image(path.read_bytes())
                image.data['summary'] = '搜索结果'
                await bot.send(event,_reply(event)+image)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning('Search answer image failed ({})',type(exc).__name__)
                await bot.send(event,_reply(event)+MessageSegment.text('搜索结果图暂时没生成出来，先发文字：\n'+reply.text))
        images = await web_search.collect_relevant_images(reply)
        if images:
            nodes = []
            for index,image in enumerate(images,1):
                content = Message(MessageSegment.text(f'图片 {index}\n来源：{image.source_url}\n'))+MessageSegment.image(image.data)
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
                await bot.send(event,_reply(event)+MessageSegment.text('搜索结果已发，图片合并转发失败了，稍后再试一下。'))
        else:
            await bot.send(event,_reply(event)+MessageSegment.text('这次没找到可发送的相关图片。'))
    except asyncio.CancelledError:
        raise
    except (ValueError,web_search.SearchUnavailable) as exc:
        await bot.send(event,_reply(event)+MessageSegment.text(str(exc)))
    except (httpx.HTTPError,TimeoutError) as exc:
        logger.warning('Search request failed ({})',type(exc).__name__)
        await bot.send(event,_reply(event)+MessageSegment.text('搜索连接超时或接口暂时不可用，稍后再试一下。'))
    except Exception as exc:
        logger.warning('Search failed ({})',type(exc).__name__)
        await bot.send(event,_reply(event)+MessageSegment.text('这次搜索没完成，稍后再试一下。'))
    finally:
        _active.discard(key)
    await search_cmd.finish()
