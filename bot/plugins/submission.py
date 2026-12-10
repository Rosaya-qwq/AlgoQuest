from __future__ import annotations
from bot.services.commands import command_aliases


import asyncio
import sqlite3
from bot.services import judge_queue

from nonebot import on_command
from nonebot.adapters.onebot.v11 import Bot, Event, GroupMessageEvent, Message, MessageEvent, MessageSegment
from nonebot.log import logger
from nonebot.params import CommandArg
from nonebot.plugin import PluginMetadata

from bot.plugins.problem_random import advance_problem, send_problem_image, send_solution_image
from bot.services.problem_random import (
    DIFFICULTIES_BY_SOURCE,
    difficulty_usage,
    get_current_problem,
    read_problem_markdown,
    read_problem_tutorial,
)
from bot.services.group_config import algo_enabled_for_event, conversation_key
from bot.services.message_refs import reply_message_id
from bot.services.submission_refs import SubmissionContext, SubmissionInputError, prepare_submission
from bot.services.permissions import get_event_user_id, is_group_admin, is_superuser
from bot.services.submission import (
    record_submission_result,
    format_review_message,
    parse_submit_args,
    problem_snapshot_key,
    review_submission,
)


__plugin_meta__ = PluginMetadata(
    name="题解提交评审",
    description="用 AI 评审当前题的解题思路，并记录解题数。",
    usage="/submit codeforces easy 我的做法是...；可引用自己的同题提交补充思路",
)


submit_cmd = on_command("submit", aliases=command_aliases('submit', '提交', '判题'),priority=5, block=True)
pass_cmd = on_command("pass", aliases=command_aliases('pass', '通过'),priority=5, block=True)

_QUEUE_KEYS = [
    f"{source}:{key}"
    for source, difficulties in DIFFICULTIES_BY_SOURCE.items()
    for key in difficulties
]
_submit_counters: dict[str, int] = {key: 0 for key in _QUEUE_KEYS}
_submit_queues: dict[str, list[int]] = {key: [] for key in _QUEUE_KEYS}
_submit_conditions: dict[str, asyncio.Condition] = {key: asyncio.Condition() for key in _QUEUE_KEYS}
_first_blood_snapshot_keys: set[str] = set()


@submit_cmd.handle()
async def handle_submit(bot: Bot, event: Event, args: Message = CommandArg()) -> None:
    from bot.plugins.contest import try_submit
    if isinstance(event,MessageEvent) and await try_submit(bot,event,args.extract_plain_text().strip()):
        await submit_cmd.finish()
    superuser = is_superuser(event)
    if not superuser and not algo_enabled_for_event(event):
        await submit_cmd.finish()

    reply_prefix = _reply_to_event(event)
    user_id = _event_user_id(event)
    if user_id is None:
        await submit_cmd.finish("没读到你的账号，重新发一下试试。")

    source, difficulty_key, solution = parse_submit_args(args.extract_plain_text())
    if source is None or difficulty_key is None:
        await submit_cmd.finish(_submit_usage())
    queue_key = _queue_key(source, difficulty_key)
    sequence = await _reserve_submit_turn(queue_key)
    queue_token=judge_queue.enter(str(bot.self_id),user_id,f"{'codeforces' if source=='cf' else 'atcoder'} {difficulty_key}")
    next_problem = None
    refresh_error: Exception | None = None
    try:
        problem = get_current_problem(difficulty_key, source=source)
        if problem is None:
            await submit_cmd.finish(
                f"{source} {DIFFICULTIES_BY_SOURCE[source][difficulty_key].display_name} 还没有题。"
                f"先发 /giveup {source} {difficulty_key} 出一道。"
            )

        problem_statement = read_problem_markdown(problem)
        if not problem_statement.strip():
            await submit_cmd.finish("这题的题面没读到，暂时判不了，重新 /giveup 出一道吧。")

        try:
            prepared = prepare_submission(
                SubmissionContext(
                    bot_id=str(bot.self_id), user_id=user_id, conversation=conversation_key(event),
                    source=source, difficulty=difficulty_key,
                    snapshot=problem_snapshot_key(difficulty_key, problem, source),
                ),
                message_id=event.message_id, text=solution, reply_id=reply_message_id(event),
            )
        except SubmissionInputError as exc:
            await submit_cmd.finish(reply_prefix + MessageSegment.text(str(exc).strip()))
        except (OSError, sqlite3.Error):
            logger.warning("Cannot save or resolve submission references")
            await submit_cmd.finish("提交记录暂时读写不了，稍后再试一下。")
        solution = prepared.text
        notices = [prepared.notice] if prepared.notice else []
        if prepared.referenced_count:
            notices.append(f"带上了你前面 {prepared.referenced_count} 条提交。")
        queued = _submit_queues[queue_key][0] != sequence
        notices.append("前面还有提交在判，排到你会继续。" if queued else "收到，正在判。")
        await submit_cmd.send(reply_prefix + MessageSegment.text("\n".join(notices)))
        await _wait_submit_turn(queue_key, sequence)
        judge_queue.update(queue_token,'准备判题')
        try:
            with judge_queue.bind(queue_token):
                review = await review_submission(
                    problem=problem,
                    problem_statement=problem_statement,
                    user_solution=solution,
                    tutorial_text=read_problem_tutorial(problem),
                    tutorial_url=problem.tutorial_url,
                    difficulty_key=difficulty_key,
                )
            snapshot_key = problem_snapshot_key(difficulty_key, problem, source=source)
            first_blood = snapshot_key not in _first_blood_snapshot_keys
            submission_update = record_submission_result(
                user_id=user_id, source=source, difficulty_key=difficulty_key,
                problem=problem, review=review,
            )
            if review.accepted and first_blood:
                judge_queue.update(queue_token,'更新题目')
                _first_blood_snapshot_keys.add(snapshot_key)
                try:
                    next_problem = await advance_problem(difficulty_key, source=source)
                except Exception as exc:
                    refresh_error = exc
                    logger.exception("Failed to refresh next problem after first blood submit")
        except Exception:
            logger.exception("Failed to review submission")
            await submit_cmd.finish("这次判题出错了，没记入结果，稍后再交一下。")

        await submit_cmd.send(
            reply_prefix
            + MessageSegment.text(
                format_review_message(
                    difficulty_key=difficulty_key,
                    problem=problem,
                    review=review,
                    submission_update=submission_update,
                )
            )
        )

        if review.accepted:
            await send_solution_image(bot, event, problem)

        if refresh_error is not None:
            await submit_cmd.finish("这题已经过了，但下一题没换出来，稍后用 /giveup 再试一下。")

        if next_problem is not None:
            try:
                await submit_cmd.send(reply_prefix + MessageSegment.text("下一题："))
                await send_problem_image(bot, event, next_problem)
            except Exception:
                logger.exception("Failed to send next problem image after first blood submit")
                await submit_cmd.finish("这题已经过了，但下一题的图片没发出来，用 /current 再看一下。")
    finally:
        judge_queue.leave(queue_token)
        await _leave_submit_turn(queue_key, sequence)

    await submit_cmd.finish()


@pass_cmd.handle()
async def handle_pass(bot: Bot, event: Event, args: Message = CommandArg()) -> None:
    superuser = is_superuser(event)
    if not superuser and not algo_enabled_for_event(event):
        await pass_cmd.finish()

    source, difficulty_key, extra_arg = parse_submit_args(args.extract_plain_text())
    if source is None or difficulty_key is None:
        await pass_cmd.finish("引用要通过的提交，再发 /pass <codeforces|atcoder> <难度>\n\n" + difficulty_usage("/pass"))
    if extra_arg.strip():
        await pass_cmd.finish("引用要通过的提交，再发 /pass <codeforces|atcoder> <难度>，不用填 uid。")
    if not _has_reply(event):
        await pass_cmd.finish("先引用要通过的那条提交，再发 /pass，不用填 uid。")

    problem = get_current_problem(difficulty_key, source=source)
    if problem is None:
        await pass_cmd.finish(f"{source} {difficulty_key} 还没有题。")

    if not (superuser or await is_group_admin(bot, event)):
        await pass_cmd.finish()

    snapshot_key = problem_snapshot_key(difficulty_key, problem, source=source)
    if _is_reply_to_bot(bot, event):
        await pass_cmd.finish("要引用用户自己的提交，不能引用机器人的回复。")

    user_id = _extract_reply_user_id(event)
    if user_id is None:
        await pass_cmd.finish("没读到这条提交是谁发的，重新引用一下。")
    if user_id == str(bot.self_id):
        await pass_cmd.finish("不能给机器人自己判通过。")

    if snapshot_key in _first_blood_snapshot_keys:
        await pass_cmd.finish("这题的一血已经有人拿了，不能再 /pass。")

    review = _forced_accept_review()
    submission_update = record_submission_result(
        user_id=user_id,
        source=source,
        difficulty_key=difficulty_key,
        problem=problem,
        review=review,
    )
    _first_blood_snapshot_keys.add(snapshot_key)
    await pass_cmd.send(
        _reply_to_event(event)
        + MessageSegment.text(
            format_review_message(
                difficulty_key=difficulty_key,
                problem=problem,
                review=review,
                submission_update=submission_update,
            )
        )
    )
    await send_solution_image(bot, event, problem)
    try:
        next_problem = await advance_problem(difficulty_key, source=source)
    except Exception:
        logger.exception("Failed to refresh next problem after /pass")
        await pass_cmd.finish("已经判过了，但下一题没换出来，稍后用 /giveup 再试一下。")

    await pass_cmd.send(_reply_to_event(event) + MessageSegment.text("下一题："))
    await send_problem_image(bot, event, next_problem)
    await pass_cmd.finish()


async def _reserve_submit_turn(queue_key: str) -> int:
    condition = _submit_conditions[queue_key]
    async with condition:
        _submit_counters[queue_key] += 1
        sequence = _submit_counters[queue_key]
        _submit_queues[queue_key].append(sequence)
        condition.notify_all()
        return sequence


async def _wait_submit_turn(queue_key: str, sequence: int) -> None:
    condition = _submit_conditions[queue_key]
    async with condition:
        while not _submit_queues[queue_key] or _submit_queues[queue_key][0] != sequence:
            await condition.wait()


async def _leave_submit_turn(queue_key: str, sequence: int) -> None:
    condition = _submit_conditions[queue_key]
    async with condition:
        queue = _submit_queues[queue_key]
        if queue and queue[0] == sequence:
            queue.pop(0)
        else:
            try:
                queue.remove(sequence)
            except ValueError:
                pass
        condition.notify_all()


def _queue_key(source: str, difficulty_key: str) -> str:
    return f"{source}:{difficulty_key}"


def _forced_accept_review():
    from bot.services.submission import SubmissionReview

    return SubmissionReview(
        verdict="ACCEPTED",
        score=1.0,
        confidence=1.0,
        sample_simulation="管理员判过了。",
        extra_tests=[],
        proof_check="管理员判过了。",
        complexity_check="管理员判过了。",
        issues=[],
        suggestions=[],
        summary="管理员判过了。",
    )


def _extract_reply_user_id(event: Event) -> str | None:
    message = getattr(event, "reply", None)
    sender = getattr(message, "sender", None)
    user_id = getattr(sender, "user_id", None)
    return str(user_id) if user_id is not None else None


def _has_reply(event: Event) -> bool:
    return getattr(event, "reply", None) is not None


def _is_reply_to_bot(bot: Bot, event: Event) -> bool:
    reply_user_id = _extract_reply_user_id(event)
    return reply_user_id is not None and reply_user_id == str(bot.self_id)

def _event_user_id(event: Event) -> str | None:
    if isinstance(event, MessageEvent):
        return str(event.user_id)
    user_id = getattr(event, "user_id", None)
    return str(user_id) if user_id is not None else None


def _reply_to_event(event: Event) -> Message:
    message_id = getattr(event, "message_id", None)
    if isinstance(message_id, int):
        return Message(MessageSegment.reply(message_id))
    return Message()


def _submit_usage() -> str:
    return (
        "用法：/submit <codeforces|atcoder> <难度> <思路>\n"
        "例如：/submit codeforces easy 我先排序，然后用双指针维护...\n"
        "补充思路可以引用自己这道题之前的提交，支持链式引用。\n\n"
        + difficulty_usage()
    )
