# Stateless multimodal AI Q&A. Providers handle optional web search themselves.
from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, replace
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

import httpx
from bot.services import ai_router
from bot.services.deepseek import _config, deepseek_api_lock, deepseek_base_url, deepseek_model_for
from bot.services.html_render import build_html, render_html_to_png
from bot.services.paths import PROJECT_ROOT
from bot.services.problem_random import _sanitize_block_math
from bot.services.search_assets import MAX_IMAGES, fetch_public, public_url
from bot.services.solutions import _solution_blocks
from bot.services.tutorials import _IMAGE_RE, image_links

MAX_QUERY_LENGTH = 4000
MAX_ANSWER_LENGTH = 24000
EXAMPLES_PATH = PROJECT_ROOT / 'source/ask_examples.json'
SYSTEM = '''你是在QQ群里帮同学解答问题的AI助手。用自然、清楚的简体中文，直接回答本次文字和附件提出的问题，不输出思考过程。
表达参考用户习惯：短句、先说结论，再把原因和做法讲清楚。少用套话、客服腔、过度敬语和空泛总结；不强行玩梗或撒娇。简单问题简短回答，复杂问题该讲清楚的还是要讲清楚。不要冒充用户本人，不编造经历。
你可以自主使用可用的原生联网搜索能力，不会收到服务器预先抓取的网页。基础知识、计算、解释、识图等能可靠回答的问题直接回答；涉及最新信息、核实出处、找图片或视频时，主动联网检索。
没有联网工具或搜索失败时，能从可靠知识回答的部分照常回答，只说明无法核实的部分；不能把常识回答伪装成已经联网，也不能编造检索记录、出处、附件地址或实时数据。
认真结合附件。GIF和视频可能以按时间排序的抽帧提供；依据实际帧和随附说明回答，不能声称看到了未提供的片段或听到了未提供的音轨。
找人物附件时核对作品、译名和原文名，不能把相近名字或其他角色混入。只选真正相关的素材，排除网站标识、装饰、广告和验证码。
只返回JSON：{"answer":"中文Markdown回答","sources":[{"title":"实际来源标题","url":"实际来源网址"}],"image_urls":["实际图片直链"],"attachments":[{"type":"image或gif或video","url":"实际附件直链","title":"简短说明"}],"attachments_requested":false}。
answer不输出参考来源列表、来源编号或引用脚注，不使用Markdown表格。可用短段落、标题、列表和必要的标准$...$公式。用户明确需要的链接可放正文。sources仅供内部核对，不显示给用户。
资料原本带有相关配图时，用![简短说明](实际图片直链)放在answer对应位置，图片会嵌入答案图。还可在attachments或image_urls返回最多5个图片、GIF或视频，合并转发。地址必须来自真实工具结果、用户提供的资料或确知的原站资源，不能猜文件名，不能拿输入附件凑数量。
用户明确要附件时attachments_requested设true；只上传附件提问不代表想收到额外附件。附件在回答后才下载核验，不能预先说“找到了N张”“已经发给你”。找不到就如实说明，不凑数。回答不超过24000字。
下面的例子只说明回答方式，不是当前问题的搜索结果：
'''

class SearchUnavailable(RuntimeError):
    pass

@dataclass(frozen=True)
class SearchSource:
    title: str
    url: str

@dataclass(frozen=True)
class Attachment:
    kind: str
    url: str
    title: str = ''

@dataclass(frozen=True)
class SearchReply:
    text: str
    sources: tuple[SearchSource, ...] = ()
    image_urls: tuple[str, ...] = ()
    model: str = ''
    question: str = ''
    attachments: tuple[Attachment, ...] = ()
    attachments_requested: bool = False

@dataclass(frozen=True)
class SearchImage:
    data: bytes
    source_url: str
    kind: str = 'image'
    title: str = ''


def system_prompt() -> str:
    return SYSTEM + EXAMPLES_PATH.read_text(encoding='utf-8')


def _clean_answer(text: str) -> str:
    text = re.sub(r'cite.*?', '', text)
    visible, fenced, source_level = [], False, None
    for line in text.splitlines():
        if line.lstrip().startswith(('```', '~~~')):
            fenced = not fenced
        heading = re.match(r'^\s{0,3}(#{1,6})\s+(.+)$', line)
        label = heading.group(2).strip() if heading else line.strip()
        if not fenced and re.fullmatch(r'(?:参考来源|参考资料|参考链接|信息来源|资料来源|Sources|References)\s*[:：]?', label, re.I):
            source_level = len(heading.group(1)) if heading else 6
            continue
        if source_level is not None:
            if not fenced and heading and len(heading.group(1)) <= source_level:
                source_level = None
            else:
                continue
        visible.append(line)
    text = '\n'.join(visible)
    protected = r'(```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]*`|\$\$[\s\S]*?\$\$|\$(?:\\.|[^$\\\n])+\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|!?\[[^\]\n]*\]\([^\n]*?\))'
    parts = re.split(protected, text)
    for index in range(0, len(parts), 2):
        parts[index] = re.sub(r'\[\^?\d+(?:\s*[,，、–-]\s*\d+)*\](?!\s*\()', '', parts[index])
    return ''.join(parts).strip()


def _parse_reply(content: str, *, model: str = '') -> SearchReply:
    try:
        payload = json.loads(content)
    except (ValueError, TypeError) as exc:
        raise SearchUnavailable('这次回答没收完整，重新问一下吧。') from exc
    if not isinstance(payload, dict) or not isinstance(payload.get('answer'), str) or not payload['answer'].strip():
        raise SearchUnavailable('这次AI没返回回答，重新问一下吧。')
    text = _clean_answer(payload['answer'])
    if len(text) > MAX_ANSWER_LENGTH:
        raise SearchUnavailable('回答有些长，可以把问题拆开问。')
    text = _IMAGE_RE.sub(lambda m: m.group(0) if any(public_url(u) for u, _ in image_links(m.group(0))) else '', text)
    if not text.strip():
        raise SearchUnavailable('这次AI没返回回答，重新问一下吧。')
    sources, seen = [], set()
    rows = payload.get('sources')
    for row in rows[:20] if isinstance(rows, list) else []:
        if isinstance(row, dict) and (url := public_url(row.get('url'))) and url not in seen:
            seen.add(url); sources.append(SearchSource(str(row.get('title') or '来源')[:160], url))
    candidates = payload.get('image_urls')
    urls = list(dict.fromkeys(u for value in [*(u for u, _ in image_links(text)), *(candidates if isinstance(candidates, list) else [])] if (u := public_url(value))))[:20]
    attachments, seen = [], set()
    rows = payload.get('attachments')
    for row in rows[:20] if isinstance(rows, list) else []:
        if not isinstance(row, dict):continue
        kind, url = row.get('type'), public_url(row.get('url'))
        if kind in {'image', 'gif', 'video'} and url and url not in seen:
            seen.add(url); attachments.append(Attachment(kind, url, str(row.get('title') or '')[:160]))
    return SearchReply(text.strip(), tuple(sources[:8]), tuple(urls), model,
                       attachments=tuple(attachments), attachments_requested=payload.get('attachments_requested') is True)


async def _deepseek_answer(question: str, images: tuple[str, ...]) -> str:
    if not _config('DEEPSEEK_API_KEY').strip():
        raise SearchUnavailable('GPT暂时连不上，DeepSeek也还没配。')
    content = [{'type': 'text', 'text': question}, *({'type': 'image_url', 'image_url': {'url': u}} for u in images)] if images else question
    async with deepseek_api_lock():
        async with httpx.AsyncClient(timeout=600) as client:
            response = await client.post(deepseek_base_url()+'/chat/completions',
                headers={'Authorization': 'Bearer '+_config('DEEPSEEK_API_KEY')},
                json={'model': deepseek_model_for('search'), 'messages': [{'role': 'system', 'content': system_prompt()}, {'role': 'user', 'content': content}],
                      'response_format': {'type': 'json_object'}, 'max_tokens': 24576,
                      'thinking': {'type': 'enabled'}, 'web_search_options': {'search_context_size': 'high'}})
            response.raise_for_status()
            try:
                choice = response.json()['choices'][0]
                if choice.get('finish_reason') == 'length':raise SearchUnavailable('回答被截断了，可以把问题拆开问。')
                text = choice['message']['content']
                if not isinstance(text, str) or not text.strip():raise ValueError('empty')
                return text.strip()
            except (ValueError, KeyError, TypeError, IndexError) as exc:
                raise SearchUnavailable('DeepSeek这次没返回完整回答，重新问一下吧。') from exc


async def search_web(raw_query: str, image_values: tuple[str, ...] = (), *, media_values: tuple[tuple[str, str], ...] = ()) -> SearchReply:
    query = raw_query.strip()
    if len(query) > MAX_QUERY_LENGTH or not query and not image_values and not media_values:
        raise ValueError(f'用法：/ask 问题 [附件]，文字最多{MAX_QUERY_LENGTH}字，也可以引用图片、GIF或视频。')
    from bot.services.ask_media import read_media
    normalized, notes = await read_media(image_values, media_values)
    question = query or '帮我看看这些附件里的内容。'
    today = datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d')
    prompt = f'今天是{today}。本次用户问题：\n{question}' + ('\n\n附件说明：\n'+notes if notes else '')
    async def fallback():return await _deepseek_answer(prompt, normalized)
    content = await ai_router.route_completion(kind='search', system=system_prompt(), prompt=prompt,
        fallback=fallback, json_output=True, images=normalized, web_search=True)
    try:return replace(_parse_reply(content, model=ai_router.model_used()), question=question)
    except SearchUnavailable:
        if ai_router.model_used().startswith('gpt-'):
            return replace(_parse_reply(await fallback(), model=deepseek_model_for('search')), question=question)
        raise


def _attachments(reply: SearchReply) -> list[Attachment]:
    rows = [*reply.attachments, *(Attachment('image', u) for u, _ in image_links(reply.text)), *(Attachment('image', u) for u in reply.image_urls)]
    output, seen = [], set()
    for item in rows:
        if public_url(item.url) and item.url not in seen:
            seen.add(item.url); output.append(item)
    return output[:20]


async def collect_images(reply: SearchReply, *, image_cache: dict[str, bytes] | None = None) -> list[SearchImage]:
    from bot.services.ask_media import download_attachment
    cache = image_cache if image_cache is not None else {}
    result, hashes = [], set()
    total_bytes = 0
    deadline = asyncio.get_running_loop().time() + 120
    for item in _attachments(reply):
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            break
        try:
            async with asyncio.timeout(min(45, remaining)):
                asset = await download_attachment(item.kind, item.url, cache)
            digest = hashlib.sha256(asset.data).digest()
            if digest not in hashes:
                if total_bytes + len(asset.data) > 50*1024*1024:
                    continue
                hashes.add(digest); result.append(SearchImage(asset.data, item.url, asset.kind, item.title))
                total_bytes += len(asset.data)
            if len(result) == MAX_IMAGES:break
        except (httpx.HTTPError, ValueError, OSError, TimeoutError):continue
    return result


async def render_search_image(reply: SearchReply, output_path: Path, *, image_cache: dict[str, bytes] | None = None) -> Path:
    from bot.services.ask_media import gif_bytes, preview_image
    cache = image_cache if image_cache is not None else {}
    items = [item for item in _attachments(reply) if item.kind != 'video'][:MAX_IMAGES]
    semaphore = asyncio.Semaphore(4)
    async def download(item):
        if item.url in cache:return
        try:
            async with semaphore:
                async with asyncio.timeout(15):
                    resource = await fetch_public(item.url, maximum=gif_bytes() if item.kind == 'gif' else 5*1024*1024)
                    cache[item.url] = resource.data
        except (httpx.HTTPError, ValueError, OSError, TimeoutError):pass
    await asyncio.gather(*(download(item) for item in items))
    assets = {}
    for item in items:
        if item.url not in cache:continue
        try:
            data = await asyncio.to_thread(preview_image, cache[item.url])
            assets[item.url] = 'data:image/jpeg;base64,'+base64.b64encode(data).decode('ascii')
        except (ValueError, OSError):continue
    blocks = _solution_blocks(_clean_answer(reply.text), assets)
    inline = {url for url, _ in image_links(reply.text)}
    blocks.extend({'type': 'image', 'data_uri': assets[item.url], 'text': item.title or '配图'} for item in items if item.url not in inline and item.url in assets)
    document = build_html(title='AI 回答', blocks=_sanitize_block_math(blocks))
    document = document.replace('</style>', '.card p {overflow-wrap:anywhere;}\n</style>', 1)
    await render_html_to_png(document, output_path)
    return output_path
