from __future__ import annotations
from bot.services.commands import command_aliases


import asyncio
import sqlite3
import time
from pathlib import Path

from nonebot import on_command
from nonebot.adapters.onebot.v11 import Bot, Event, Message, MessageEvent, MessageSegment
from nonebot.log import logger
from nonebot.params import CommandArg
from nonebot.plugin import PluginMetadata

from bot.services.problem_random import (
    DIFFICULTIES_BY_SOURCE,
    RenderedProblem,
    format_problem_ratings,
    difficulty_usage,
    giveup_to_next,
    get_current_problem,
    parse_source_difficulty_args,
    read_problem_markdown,
    read_problem_tutorial,
    warm_states_in_background,
)
from bot.services.group_config import algo_enabled_for_event, conversation_key, giveup_count_for_event
from bot.services.permissions import get_event_user_id, is_group_admin, is_superuser


__plugin_meta__ = PluginMetadata(
    name="随机算法题",
    description="按难度随机 Codeforces / AtCoder 题目，渲染题面和样例 PNG 后发送。",
    usage="/giveup codeforces easy",
)

giveup_cmd = on_command("giveup", aliases=command_aliases('giveup', '放弃', '随机题'),priority=5, block=True)
cur_cmd = on_command("current", aliases=command_aliases('current', '当前题'),priority=5, block=True)

# Per-difficulty lock to prevent concurrent renders racing.
_busy_locks: dict[str, asyncio.Lock] = {
    f"{source}:{key}": asyncio.Lock()
    for source, difficulties in DIFFICULTIES_BY_SOURCE.items()
    for key in difficulties
}
_giveup_votes: dict[str, set[str]] = {}
_giveup_immunity_until: dict[str, float] = {}
_giveup_running: set[str] = set()
_GIVEUP_IMMUNITY_SECONDS = 5 * 60


@giveup_cmd.handle()
async def handle_giveup(bot: Bot, event: Event, args: Message = CommandArg()) -> None:
    superuser = is_superuser(event)
    if not superuser and not algo_enabled_for_event(event):
        await giveup_cmd.finish()

    source, difficulty_key, _ = parse_source_difficulty_args(args.extract_plain_text(), require_source=True)
    if source is None or difficulty_key is None:
        await giveup_cmd.finish(difficulty_usage("/giveup"))

    difficulty = DIFFICULTIES_BY_SOURCE[source][difficulty_key]
    reply_prefix = _reply_to_event(event)
    state_key = f"{conversation_key(event)}:{source}:{difficulty_key}"
    lock_key = f"{source}:{difficulty_key}"
    user_id = get_event_user_id(event) or "unknown"
    required_votes = giveup_count_for_event(event)
    privileged = superuser or await is_group_admin(bot, event)

    if not privileged:
        now = time.time()
        if state_key in _giveup_running:
            await giveup_cmd.finish(
                reply_prefix
                + MessageSegment.text("正在换题，等一下，这票不算到新题里。")
            )
        immunity_until = _giveup_immunity_until.get(state_key, 0.0)
        if now < immunity_until:
            remain = int(immunity_until - now)
            await giveup_cmd.finish(
                reply_prefix
                + MessageSegment.text(f"这题刚出，再等 {remain} 秒才能投票放弃。")
            )

        voters = _giveup_votes.setdefault(state_key, set())
        if user_id in voters:
            await giveup_cmd.finish(
                reply_prefix + MessageSegment.text(f"你已经投过了，现在 {len(voters)}/{required_votes} 票。")
            )
        voters.add(user_id)
        if len(voters) < required_votes:
            await giveup_cmd.finish(
                reply_prefix
                + MessageSegment.text(f"算你一票，现在 {len(voters)}/{required_votes} 票。")
            )

    # Serialize requests for the same difficulty so only one render runs.
    async with _busy_locks[lock_key]:
        _giveup_running.add(state_key)
        _giveup_votes[state_key] = set()
        try:
            old_problem = get_current_problem(difficulty_key, source=source)
            if old_problem is not None:
                await giveup_cmd.send(
                    reply_prefix
                    + MessageSegment.text(_format_giveup_message(old_problem))
                )
                await send_solution_image(bot, event, old_problem)
            else:
                await giveup_cmd.send(reply_prefix + MessageSegment.text("现在还没有题，直接出一道。"))

            await giveup_cmd.send(
                reply_prefix + MessageSegment.text(f"在找 {source} {difficulty.display_name} 的下一题，等一下。")
            )

            try:
                problem = await advance_problem(difficulty_key, source=source)
            except Exception:
                logger.exception("Failed to prepare random problem")
                await giveup_cmd.finish("题目没准备好，稍后再试一下。")

            _giveup_votes[state_key] = set()
            _giveup_immunity_until[state_key] = time.time() + _GIVEUP_IMMUNITY_SECONDS
            await send_problem_image(bot, event, problem)
            await giveup_cmd.finish()
        finally:
            _giveup_running.discard(state_key)


@cur_cmd.handle()
async def handle_cur(bot: Bot, event: Event, args: Message = CommandArg()) -> None:
    from bot.plugins.contest import try_cur
    if isinstance(event,MessageEvent) and await try_cur(bot,event,args.extract_plain_text().strip()):
        await cur_cmd.finish()
    if not is_superuser(event) and not algo_enabled_for_event(event):
        await cur_cmd.finish()

    source, difficulty_key, _ = parse_source_difficulty_args(args.extract_plain_text(), require_source=True)
    if source is None or difficulty_key is None:
        await cur_cmd.finish("用法：/current <codeforces|atcoder> <难度>\n\n" + difficulty_usage())

    problem = get_current_problem(difficulty_key, source=source)
    if problem is None:
        await cur_cmd.finish(
            f"{source} {DIFFICULTIES_BY_SOURCE[source][difficulty_key].display_name} 还没有题。"
            f"先发 /giveup {source} {difficulty_key} 出一道。"
        )

    await send_problem_image(bot, event, problem)
    await cur_cmd.finish()


def _reply_to_event(event: Event) -> Message:
    message_id = getattr(event, "message_id", None)
    if isinstance(event, MessageEvent) and isinstance(message_id, int):
        return Message(MessageSegment.reply(message_id))
    return Message()


def _problem_info(problem: RenderedProblem) -> dict[str, object]:
    return {
        "contest_id": problem.contest_id,
        "index": problem.index,
        "name": problem.original_name,
        "tags": problem.tags,
        "tutorial_url": problem.tutorial_url,
    }


def _format_giveup_message(problem: RenderedProblem) -> str:
    prefix = "CF" if problem.source == "cf" else "AT"
    problem_id = f"{problem.contest_id}{problem.index}" if problem.source == "cf" else problem.index
    return (
        f"放弃了，这题{format_problem_ratings(problem)}。\n"
        f"原题：{prefix}{problem_id} - {problem.original_name}\n"
        f"链接：{problem.url}"
    )


async def advance_problem(difficulty_key: str, source: str = "cf") -> RenderedProblem:
    problem = await giveup_to_next(difficulty_key, source=source)
    from bot.services.submission_refs import cleanup_completed_submission_refs

    try:
        cleanup_completed_submission_refs()
    except (OSError, sqlite3.Error):
        logger.warning("Cannot clean up completed submission references")
    warm_states_in_background(difficulty_key, exclude_keys={problem.key}, source=source)
    return problem


async def send_problem_image(
    bot: Bot,
    event: Event,
    problem: RenderedProblem,
) -> None:
    """Send a single merged image containing both statement and samples."""
    from bot.services.problem_random import ensure_problem_image
    await ensure_problem_image(problem)
    await bot.send(
        event,
        Message(
            MessageSegment.image(Path(problem.statement_image).resolve().as_uri())
        ),
    )


async def send_solution_image(bot: Bot, event: Event, problem: RenderedProblem) -> None:
    from bot.services.solutions import render_solution_image
    from bot.services.stars import ProblemId, record_solution_message

    try:
        image = await render_solution_image(problem)
        result = await bot.send(event, _reply_to_event(event) + MessageSegment.image(image.resolve().as_uri()))
    except Exception as exc:
        logger.warning(f"Failed to render/send solution image ({type(exc).__name__})")
        from bot.services.solutions import _contains_code
        fallback=problem.ai_brief or '这题暂时没有题解。'
        if _contains_code(fallback):
            fallback='这题题解还没整理好，稍后再试一下。'
        await bot.send(
            event,
            _reply_to_event(event) + MessageSegment.text(
                f"{'CF' if problem.source == 'cf' else 'AT_'}{problem.key}\n"
                "题解图片没生成出来，先发文字：\n" + fallback
            ),
        )
        return
    # Keep only the problem ID and sent message ID, so image-only solutions can
    # be bookmarked after a restart without OCR or copying attachment URLs.
    if isinstance(result, dict) and result.get("message_id") is not None:
        try:
            record_solution_message(str(bot.self_id), result["message_id"], ProblemId(problem.source, problem.key))
        except Exception as exc:
            logger.warning(f"Cannot record solution message for /star ({type(exc).__name__})")
