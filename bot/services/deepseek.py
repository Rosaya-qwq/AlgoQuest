"""DeepSeek API integration for problem translation and solution briefs."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv
from nonebot.log import logger

from bot.services.translation_style import TRANSLATION_STYLE, translation_examples_prompt, solution_examples_prompt

# NoneBot2 only loads its own config vars from .env.  Explicitly load
# custom DEEPSEEK_* variables so they are visible in os.environ.
_env_path = Path(".env")
if _env_path.exists():
    load_dotenv(_env_path)

DEEPSEEK_API_KEY = "DEEPSEEK_API_KEY"
DEEPSEEK_BASE_URL = "DEEPSEEK_BASE_URL"
DEEPSEEK_TRANSLATION_ENABLED = "DEEPSEEK_TRANSLATION_ENABLED"
DEEPSEEK_OBFUSCATION = "DEEPSEEK_OBFUSCATION"
DEEPSEEK_TIMEOUT_SECONDS = "DEEPSEEK_TIMEOUT_SECONDS"
DEEPSEEK_MAX_TOKENS = "DEEPSEEK_MAX_TOKENS"

DEFAULT_TIMEOUT_SECONDS = 1800.0
DEFAULT_MAX_TOKENS = 24000
DEFAULT_MODEL = "deepseek-flash"
MAX_OUTPUT_TOKENS = 393216
_DEEPSEEK_API_LOCKS: dict[int, asyncio.Lock] = {}
_CONTEST_JUDGE_LIMITS: dict[int, asyncio.Semaphore] = {}


def _config(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def deepseek_timeout_seconds(default: float = DEFAULT_TIMEOUT_SECONDS) -> float:
    try:
        return max(30.0, float(_config(DEEPSEEK_TIMEOUT_SECONDS, str(default))))
    except ValueError:
        return default


def deepseek_max_tokens(default: int = DEFAULT_MAX_TOKENS) -> int:
    try:
        return max(1024, int(_config(DEEPSEEK_MAX_TOKENS, str(default))))
    except ValueError:
        return default


def deepseek_judge_max_tokens() -> int:
    try:
        return min(MAX_OUTPUT_TOKENS, max(4096, int(_config("DEEPSEEK_JUDGE_MAX_TOKENS", "131072"))))
    except ValueError:
        return 131072


def deepseek_base_url() -> str:
    """Return a normalized HTTP(S) API root and reject malformed configuration."""
    base_url = _config(DEEPSEEK_BASE_URL, "").strip() or "https://api.deepseek.com"
    base_url = base_url.rstrip("/")
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise RuntimeError(
            "DEEPSEEK_BASE_URL 配置无效，必须以 http:// 或 https:// 开头，"
            "例如 https://api.deepseek.com。"
        )
    return base_url


def deepseek_api_lock() -> asyncio.Lock:
    """Return the shared DeepSeek API lock for the current event loop."""
    loop = asyncio.get_running_loop()
    loop_id = id(loop)
    lock = _DEEPSEEK_API_LOCKS.get(loop_id)
    if lock is None:
        lock = asyncio.Lock()
        _DEEPSEEK_API_LOCKS[loop_id] = lock
    return lock


def contest_judge_limit() -> asyncio.Semaphore:
    loop_id=id(asyncio.get_running_loop())
    if loop_id not in _CONTEST_JUDGE_LIMITS:
        _CONTEST_JUDGE_LIMITS[loop_id]=asyncio.Semaphore(3)
    return _CONTEST_JUDGE_LIMITS[loop_id]


def deepseek_model_for(kind: str, difficulty_key: str | None = None, default: str = DEFAULT_MODEL) -> str:
    return _config("DEEPSEEK_MODEL", "").strip() or default


def is_translation_enabled() -> bool:
    """Return True when statement translation is explicitly enabled.

    ``DEEPSEEK_OBFUSCATION`` is kept as a backward-compatible alias, but the
    story context is preserved; only individual character names are replaced.
    """
    val = _config(DEEPSEEK_TRANSLATION_ENABLED, "").strip().lower()
    if not val:
        val = _config(DEEPSEEK_OBFUSCATION, "false").strip().lower()
    return val in ("1", "true", "yes", "enabled")


def is_obfuscation_enabled() -> bool:
    """Backward-compatible alias for the old environment variable."""
    return is_translation_enabled()


def is_configured() -> bool:
    """Return whether either AI provider is enabled/configured."""
    from bot.services.ai_router import ai_available
    return ai_available()


class DeepSeekClient:
    """Thin wrapper around DeepSeek's chat-completion API (OpenAI-compatible)."""

    def __init__(self, difficulty_key: str = "") -> None:
        self._api_key = _config(DEEPSEEK_API_KEY)
        self._base_url = deepseek_base_url()
        self._model = deepseek_model_for("translation", difficulty_key)
        self._enabled = is_translation_enabled()
        self.model_used = self._model

    @property
    def enabled(self) -> bool:
        return self._enabled and is_configured()

    async def translate_statement(self, blocks: list[dict[str, str]]) -> list[dict[str, str]]:
        """Translate problem statement blocks into Simplified Chinese.

        Sends the raw text of the blocks to DeepSeek and receives
        translated markdown, preserving all LaTeX formulas and structure.
        Returns the original blocks unchanged when disabled or on error.
        """
        if not self.enabled:
            return blocks

        raw_text = _blocks_to_text(blocks)
        try:
            content = await self._chat(_build_translation_prompt(raw_text))
            parsed = _parse_markdown_blocks(content)
            return parsed if parsed else blocks
        except Exception:
            logger.exception("DeepSeek translation failed, falling back to original")
            return blocks

    async def obfuscate_statement(self, blocks: list[dict[str, str]]) -> list[dict[str, str]]:
        """Backward-compatible alias; keep the setting and replace character names."""
        return await self.translate_statement(blocks)

    async def generate_brief(self, problem_info: dict[str, Any]) -> str:
        """Generate a 2-3 sentence Chinese summary of the problem.

        Returns empty string when disabled or on error.
        """
        if not self.enabled:
            return ""

        try:
            return await self._chat(_build_brief_prompt(problem_info))
        except Exception:
            logger.exception("DeepSeek brief generation failed")
            return ""

    async def _chat(self, prompt: str) -> str:
        from bot.services.ai_router import route_completion,model_used
        content=await route_completion(kind='translation',system=_SYSTEM_PROMPT,prompt=prompt,
            fallback=lambda:self._deepseek_chat(prompt))
        self.model_used=model_used(self._model)
        return content

    async def _deepseek_chat(self, prompt: str) -> str:
        if not self._api_key:
            raise RuntimeError("未配置 DEEPSEEK_API_KEY。")
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
            "max_tokens": deepseek_max_tokens(),
        }
        async with deepseek_api_lock():
            async with httpx.AsyncClient(timeout=deepseek_timeout_seconds()) as client:
                resp = await client.post(
                    f"{self._base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"].strip()


async def generate_solution_brief(
    problem_info: dict[str, Any], problem_statement: str, tutorial_text: str = "",
    tutorial_url: str = "", difficulty_key: str = "",
) -> str:
    from bot.services.ai_router import route_completion
    prompt=_build_solution_brief_prompt(problem_info,problem_statement,
        tutorial_text=tutorial_text,tutorial_url=tutorial_url)
    return await route_completion(kind='solution',system=_SOLUTION_BRIEF_SYSTEM_PROMPT,prompt=prompt,
        fallback=lambda:_deepseek_solution_brief(problem_info,problem_statement,tutorial_text,tutorial_url,difficulty_key))


async def _deepseek_solution_brief(
    problem_info: dict[str, Any],
    problem_statement: str,
    tutorial_text: str = "",
    tutorial_url: str = "",
    difficulty_key: str = "",
) -> str:
    """Generate a short public solution after the current problem is given up."""
    api_key = _config(DEEPSEEK_API_KEY)
    if not api_key:
        return "未配置 DEEPSEEK_API_KEY，无法生成简要题解。"

    base_url = deepseek_base_url()
    model = deepseek_model_for("solution", difficulty_key)
    prompt = _build_solution_brief_prompt(
        problem_info,
        problem_statement,
        tutorial_text=tutorial_text,
        tutorial_url=tutorial_url,
    )
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": _SOLUTION_BRIEF_SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "max_tokens": min(deepseek_max_tokens(), 12288),
    }

    try:
        async with deepseek_api_lock():
            async with httpx.AsyncClient(timeout=deepseek_timeout_seconds()) as client:
                response = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
                if data['choices'][0].get('finish_reason')=='length':
                    raise RuntimeError('题解未完整生成，请稍后重试。')
                return data["choices"][0]["message"]["content"].strip()
    except Exception as exc:
        logger.exception("DeepSeek solution brief generation failed")
        return f"简要题解生成失败：{exc}"


_SYSTEM_PROMPT = (
    "You are a competitive programming problem translator. "
    "You receive a Codeforces or AtCoder problem statement and must:\n"
    "1. TRANSLATE only: Output in Simplified Chinese (zh-CN). Do not change the "
    "story context, variables, constraints, input/output format, or any "
    "numerical values. The one authorized exception is character names: replace "
    "individual people with names from Saint Cecilia and Pastor Lawrence, as "
    "specified by the shared Chinese style rules below.\n"
    "2. FIX and PRESERVE LaTeX formulas: Use $...$ for inline math and $$...$$ "
    "for display math. Fix any malformed LaTeX delimiters (e.g. $$$, extra $, "
    "$$$...$$$, missing delimiters) to the standard form and remove redundant "
    "dollar signs. Do NOT change the mathematical "
    "content of formulas.\n"
    "3. Use standard markdown formatting: ## for section headings, "
    "``` for code/IO, paragraphs separated by blank lines. Use **text** "
    "or *text* only for bold emphasis; do not use italic formatting. Never "
    "use _text_ for italic or __text__ for bold; underscores often appear "
    "in variables and code. Use backticks for inline code/literals such as "
    "`1 l r`. Pay special attention to embedded formulas: do not wrap "
    "LaTeX formulas with markdown emphasis markers.\n"
    "4. Preserve structural markers exactly when they appear: [IMG], "
    ":::note, and the closing ::: marker. Keep note content inside the note "
    "marker block.\n"
    "5. Preserve unordered and ordered lists as markdown lists.\n"
    "6. Do NOT include sample test cases in the output.\n"
    "7. Write natural, readable Chinese rather than word-for-word translation. "
    "Make references, variable meanings, quantifiers and operation order explicit; "
    "split overloaded sentences where useful. Do not invent conditions, examples, "
    "algorithm hints or explanations absent from the source.\n"
    "Output ONLY the translated markdown, no extra commentary.\n\n"
    + TRANSLATION_STYLE
)


_SOLUTION_BRIEF_SYSTEM_PROMPT = (
    "你是算法竞赛题解助手。当前题目已经结束，因此可以公开简要题解。"
    "必须使用简体中文回答。不输出代码。说明要足够清楚，不要把关键推理压成一句口号。"
    "内容包含核心观察、算法步骤和复杂度；如果题面信息不足，明确说明不确定。"
    "像在群里给同学讲题一样写。先用自然语言解释为什么会想到这个观察，再说按什么顺序做、各步解决什么问题，最后解释为什么得到答案以及复杂度。"
    "用短句把因果说清楚，不写‘综上所述’‘显而易见’或‘通过上述分析’等套话，不省略关键理由。"
    "固定使用四段：## 核心观察、## 具体做法、## 为什么可行、## 复杂度。"
    "禁止输出代码块、完整程序或伪代码；用自然语言和必要公式讲清做法。"
    "洛谷或官方题解只作为待核对的参考，不照搬原文。参考只有代码或省略关键推理时，必须自行补齐观察、算法和理由。"
    "所有公式用合法的 $...$ 或 $$...$$，不要把数学公式放到反引号里；遇到不完整的原文LaTeX，要按题意修复后再讲，不能复制损坏源码。"

)


def _build_translation_prompt(raw_text: str) -> str:
    return (
        "Translate the following competitive programming problem statement. "
        "Keep the original setting and story objects; replace only individual "
        "character names under the shared style rules. Do not change the problem "
        "meaning. Keep all constraints, input/output format, variables, "
        "and LaTeX formulas exactly the same. Output and answer only in Simplified "
        "Chinese (zh-CN, 简体中文) using standard markdown format (no sample tests). "
        "Do not use italic formatting, do not wrap LaTeX formulas with markdown "
        "emphasis markers, and do not use _text_ for italic or __text__ for bold; "
        "use *text* or **text** for bold emphasis and backticks for inline "
        "code/literals instead.\n\n"
        + translation_examples_prompt()
        + "\n\n下面是本次唯一需要翻译的题面：\n\n"
        + raw_text
    )


def _build_obfuscation_prompt(raw_text: str) -> str:
    """Backward-compatible alias for translation with character-name replacement."""
    return _build_translation_prompt(raw_text)


def _build_brief_prompt(problem_info: dict[str, Any]) -> str:
    tags = ", ".join(problem_info.get("tags", []) or [])
    return (
        f"In one or two short Simplified Chinese (zh-CN, 简体中文) sentences, "
        f"briefly describe what kind of algorithm problem this is. Tags: {tags}. "
        f"Do NOT include the problem name or any identifying details. "
        f"Just say something like '这是一道关于动态规划的算法题，需要优化状态转移。'"
    )


def _build_solution_brief_prompt(
    problem_info: dict[str, Any],
    problem_statement: str,
    *,
    tutorial_text: str = "",
    tutorial_url: str = "",
) -> str:
    problem_id = (
        f"{problem_info.get('contest_id', '')}{problem_info.get('index', '')}"
        if problem_info.get("source", "cf") == "cf" else str(problem_info.get("index", ""))
    )
    tutorial_block = ""
    if tutorial_text.strip():
        tutorial_block = (
            "\n\n官方 / 洛谷社区参考题解（核对后参考，如果和题面冲突以题面为准）：\n"
            f"链接：{tutorial_url or problem_info.get('tutorial_url', '')}\n"
            f"{tutorial_text[:16000]}"
        )
    return (
        "请基于下面的算法题面写一份同学能顺着读懂的中文题解。不要为简短而跳过关键联系。\n"
        "要求：使用简体中文；不要输出代码块、程序或伪代码；按核心观察、具体做法、为什么可行、复杂度四段讲；"
        "讲清关键步骤的目的、变量和公式含义，不堆无关实现细节，不用显然/易知代替解释。需要时给一个小例子帮助理解，但不要凑例子。公式使用 $...$ 或 $$...$$，公式前后说明它表示什么。"
        "修复参考原文中不合法的 LaTeX 格式，保持数学含义。"
        "如果提供了官方或洛谷社区题解，先核对是否匹配本题再总结。若参考中有配图，"
        "可在对应段落保留原始 Markdown 图片引用，不要编造或修改图片地址。\n\n"
        + solution_examples_prompt()
        + "\n\n以下是本次唯一需要讲解的题目：\n"
        f"来源：{problem_info.get('source', 'cf')}；题号：{problem_id}\n"
        f"名称：{problem_info.get('name', '')}\n"
        f"tags：{', '.join(problem_info.get('tags', []) or [])}\n\n"
        f"题面：\n{problem_statement[:20000]}"
        f"{tutorial_block}"
    )


def _blocks_to_text(blocks: list[dict[str, str]]) -> str:
    lines: list[str] = []
    for block in blocks:
        block_type = block.get("type", "paragraph")
        text = block.get("text", "")
        if block_type == "image":
            lines.append("[IMG]")  # placeholder for images
        elif block_type == "note":
            lines.append(":::note")
            lines.append(_blocks_to_text(block.get("blocks") or []))
            lines.append(":::")
        elif block_type == "heading":
            lines.append(f"## {text}")
        elif block_type == "pre":
            lines.append("```")
            lines.append(text)
            lines.append("```")
        elif block_type == "list_item":
            lines.append(f"- {text}")
        elif block_type == "ordered_list_item":
            lines.append(f"1. {text}")
        else:
            lines.append(text)
        lines.append("")
    return "\n".join(lines).strip()


def _parse_markdown_blocks(md_text: str) -> list[dict[str, str]]:
    """Parse DeepSeek's markdown output back into our block format."""
    import re

    blocks: list[dict[str, str]] = []
    lines = md_text.strip().splitlines()

    pending_lines: list[str] = []
    in_code_block = False
    code_lines: list[str] = []
    in_note_block = False
    note_lines: list[str] = []

    def flush_pending() -> None:
        nonlocal pending_lines
        if pending_lines:
            blocks.append({"type": "paragraph", "text": "\n".join(pending_lines)})
            pending_lines = []

    for raw_line in lines:
        line = raw_line.rstrip()

        if in_note_block:
            if line.strip() == ":::":
                note_blocks = _parse_markdown_blocks("\n".join(note_lines))
                blocks.append({"type": "note", "blocks": note_blocks})
                note_lines = []
                in_note_block = False
            else:
                note_lines.append(line)
            continue

        if line.strip() == ":::note":
            flush_pending()
            in_note_block = True
            note_lines = []
            continue

        if line.strip() == "[IMG]":
            flush_pending()
            blocks.append({"type": "image", "text": ""})
            continue

        if line.startswith("```"):
            if in_code_block:
                if code_lines:
                    blocks.append({"type": "pre", "text": "\n".join(code_lines)})
                code_lines = []
                in_code_block = False
            else:
                flush_pending()
                in_code_block = True
            continue

        if in_code_block:
            code_lines.append(line)
            continue

        heading_match = re.match(r"^\s{0,3}#{1,6}\s+(.+)$", line)
        if heading_match:
            flush_pending()
            blocks.append({"type": "heading", "text": heading_match.group(1).strip()})
            continue

        list_match = re.match(r"^\s*[-*+]\s+(.+)$", line)
        if list_match:
            flush_pending()
            blocks.append({"type": "list_item", "text": list_match.group(1).strip()})
            continue

        ordered_match = re.match(r"^\s*\d+[.)]\s+(.+)$", line)
        if ordered_match:
            flush_pending()
            blocks.append({"type": "ordered_list_item", "text": ordered_match.group(1).strip()})
            continue

        if not line.strip():
            flush_pending()
            continue

        pending_lines.append(line)

    if in_code_block and code_lines:
        blocks.append({"type": "pre", "text": "\n".join(code_lines)})
    if in_note_block and note_lines:
        blocks.append({"type": "note", "blocks": _parse_markdown_blocks("\n".join(note_lines))})
    flush_pending()

    return blocks
