import asyncio
from dataclasses import replace
import importlib
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock

import nonebot
from nonebot.adapters.onebot.v11 import GroupMessageEvent, Message, MessageSegment, PrivateMessageEvent
from nonebot.exception import FinishedException
import pytest

from bot.services import submission_refs as refs
from bot.services.problem_random import RenderedProblem
from bot.services.submission import SubmissionReview
from bot.services.submission_refs import SubmissionContext, SubmissionInputError, prepare_submission


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setattr(refs, "SUBMISSION_REFS_PATH", tmp_path / "references.sqlite3")
    return SubmissionContext("10000", "20000", "group:30000", "cf", "easy", "round-one")


def put(context, mid, text, parent=None):
    return prepare_submission(context, message_id=mid, text=text, reply_id=parent)


def rows():
    with sqlite3.connect(refs.SUBMISSION_REFS_PATH) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute("SELECT * FROM submission_refs ORDER BY rowid").fetchall()


def test_chain_uses_own_submissions_in_order_and_stores_only_new_text(store):
    put(store, 1, "先排序")
    put(store, 2, "再用双指针", 1)
    result = put(store, 3, "补充证明：每次移走较小的一端", 2)
    assert result.referenced_count == 2 and not result.notice
    assert result.text.index("先排序") < result.text.index("再用双指针") < result.text.index("补充证明")
    assert result.text.count("先排序") == 1
    assert [row["text"] for row in rows()] == ["先排序", "再用双指针", "补充证明：每次移走较小的一端"]
    assert rows()[-1]["parent_id"] == "2"


def test_references_survive_reopening_database_and_allow_no_new_text(store):
    put(store, 1, "完整思路")
    result = put(store, 2, "", 1)
    assert "完整思路" in result.text and result.referenced_count == 1
    assert "完整思路" in put(store, 3, "补充理由", 2).text


def test_other_users_submission_is_ignored_and_does_not_enter_future_chain(store):
    put(replace(store, user_id="99999"), 1, "别人的答案")
    result = put(store, 2, "自己的思路", 1)
    assert result.text == "自己的思路" and result.referenced_count == 0
    assert "自己的提交" in result.notice
    assert rows()[-1]["parent_id"] is None
    assert "别人的答案" not in put(store, 3, "补充", 2).text


@pytest.mark.parametrize("changes", [
    {"source": "at"}, {"difficulty": "hard"}, {"snapshot": "next-problem-same-difficulty"},
    {"snapshot": "same-problem-new-round"}, {"conversation": "group:40000"},
    {"conversation": "private:20000"}, {"bot_id": "10001"},
])
def test_references_cannot_cross_problem_round_source_difficulty_conversation_or_bot(store, changes):
    put(replace(store, **changes), 1, "不该带入的内容")
    result = put(store, 2, "这次的内容", 1)
    assert result.text == "这次的内容" and result.notice and result.referenced_count == 0


def test_unknown_or_forged_message_id_is_not_trusted(store):
    result = put(store, 1, "当前思路", 98765)
    assert result.text == "当前思路" and "没有可用的提交记录" in result.notice


def test_no_text_and_invalid_reference_does_not_create_submission(store):
    put(replace(store, user_id="99999"), 1, "别人的答案")
    with pytest.raises(SubmissionInputError, match="自己的提交"):
        put(store, 2, "", 1)
    assert len(rows()) == 1


def test_entire_chain_is_revalidated_not_just_direct_parent(store):
    put(replace(store, user_id="99999"), 1, "别人的答案")
    put(store, 2, "自己的内容")
    with sqlite3.connect(refs.SUBMISSION_REFS_PATH) as connection:
        connection.execute("UPDATE submission_refs SET parent_id = '1' WHERE message_id = '2'")
    result = put(store, 3, "新内容", 2)
    assert result.text == "新内容" and "自己的提交" in result.notice


def test_cycle_is_bounded_and_ignored_without_duplicate_content(store):
    put(store, 1, "原文")
    with sqlite3.connect(refs.SUBMISSION_REFS_PATH) as connection:
        connection.execute("UPDATE submission_refs SET parent_id = '1'")
    result = put(store, 2, "新文", 1)
    assert result.text == "新文" and "绕回去" in result.notice


def test_chain_limit_requires_consolidating_instead_of_silently_truncating(store, monkeypatch):
    monkeypatch.setattr(refs, "MAX_CHAIN_LENGTH", 3)
    put(store, 1, "a")
    put(store, 2, "b", 1)
    put(store, 3, "c", 2)
    with pytest.raises(SubmissionInputError, match="整理成一条"):
        put(store, 4, "d", 3)
    assert len(rows()) == 3


def test_longer_submission_is_preserved_and_overflow_is_not_truncated(store):
    original = "甲" * 15000
    put(store, 1, original)
    result = put(store, 2, "乙" * 15000, 1)
    assert result.text.count("甲") == result.text.count("乙") == 15000
    with pytest.raises(SubmissionInputError, match="合起来超过"):
        put(store, 3, "丙" * 20000, 2)
    with pytest.raises(SubmissionInputError, match="太长"):
        put(store, 4, "丁" * 48001)
    assert len(rows()) == 2


def test_expired_records_are_deleted_and_missing_ancestors_are_not_silently_lost(store, monkeypatch):
    monkeypatch.setattr(refs.time, "time", lambda: 100000)
    put(store, 1, "secret-old-submission")
    monkeypatch.setattr(refs.time, "time", lambda: 100000 + refs.RETENTION_SECONDS - 1)
    put(store, 2, "依赖上文", 1)
    monkeypatch.setattr(refs.time, "time", lambda: 100000 + refs.RETENTION_SECONDS + 1)
    refs.cleanup_submission_refs()
    result = put(store, 3, "全新思路", 2)
    assert result.text == "全新思路" and "清理" in result.notice
    assert [row["message_id"] for row in rows()] == ["2", "3"]
    assert b"secret-old-submission" not in refs.SUBMISSION_REFS_PATH.read_bytes()


def test_global_record_cap_and_completed_problem_cleanup(store, monkeypatch):
    monkeypatch.setattr(refs, "MAX_RECORDS", 3)
    for mid in range(6):
        put(store, mid, str(mid))
    assert len(rows()) == 3 and rows()[0]["message_id"] == "3"
    other = replace(store, snapshot="another-active-source", source="at")
    put(other, 7, "keep")
    refs.cleanup_submission_refs({other.snapshot})
    assert len(rows()) == 1 and rows()[0]["message_id"] == "7"
    refs.cleanup_submission_refs(set())
    assert rows() == []


def test_maintenance_cleans_even_without_new_submissions_and_can_stop(store, monkeypatch):
    put(store, 1, "旧题")
    cleaned = asyncio.Event()
    real_cleanup = refs.cleanup_submission_refs

    def cleanup():
        real_cleanup(set())
        cleaned.set()

    monkeypatch.setattr(refs, "cleanup_completed_submission_refs", cleanup)

    async def run():
        refs.start_submission_ref_maintenance()
        task = refs._maintenance_task
        refs.start_submission_ref_maintenance()
        assert refs._maintenance_task is task
        await asyncio.wait_for(cleaned.wait(), timeout=1)
        await refs.stop_submission_ref_maintenance()
        assert refs._maintenance_task is None

    asyncio.run(run())
    assert rows() == []


@pytest.fixture
def submit_runtime(store, monkeypatch, tmp_path):
    from bot.services import submission as rating
    try:
        nonebot.get_driver()
    except ValueError:
        nonebot.init(driver="~fastapi", log_level="WARNING")
    plugin = importlib.import_module("bot.plugins.submission")
    monkeypatch.setattr(plugin, "is_superuser", lambda _: True)
    monkeypatch.setattr(rating, "USER_STATS_PATH", tmp_path / "users.json")
    problem = RenderedProblem(
        contest_id=1, index="A", rating=1000, tags=[], original_name="Hidden",
        url="https://codeforces.com/problemset/problem/1/A", difficulty="easy",
        statement_image="unused", samples_image="unused", generated_at="round-one",
        statement_text="题面",
    )
    monkeypatch.setattr(plugin, "get_current_problem", lambda *args, **kwargs: problem)
    monkeypatch.setattr(plugin, "_first_blood_snapshot_keys", set())
    monkeypatch.setattr(plugin, "_submit_counters", {key: 0 for key in plugin._QUEUE_KEYS})
    monkeypatch.setattr(plugin, "_submit_queues", {key: [] for key in plugin._QUEUE_KEYS})
    monkeypatch.setattr(plugin, "_submit_conditions", {key: asyncio.Condition() for key in plugin._QUEUE_KEYS})
    review = SubmissionReview("INCOMPLETE", .2, .8, "", [], "", "", [], [], "", ["关键理由还没说明"])
    judge = AsyncMock(return_value=review)
    monkeypatch.setattr(plugin, "review_submission", judge)
    messages = []

    async def send(message):
        messages.append(message)

    async def finish(message=None):
        if message is not None:
            messages.append(message)
        raise FinishedException

    monkeypatch.setattr(plugin.submit_cmd, "send", send)
    monkeypatch.setattr(plugin.submit_cmd, "finish", finish)
    client = SimpleNamespace(self_id="10000", call_api=AsyncMock(), send=AsyncMock())
    return plugin, client, problem, judge, messages


def event(mid, text, parent=None, *, user=20000, private=False):
    message = Message(text)
    if parent is not None:
        message = MessageSegment.reply(parent) + message
    payload = dict(time=1, self_id=10000, post_type="message", message_type="private" if private else "group",
                   sub_type="friend" if private else "normal", user_id=user, message_id=mid,
                   message=message, raw_message=str(message), font=0,
                   sender={"user_id": user, "nickname": "Alice"})
    if not private:
        payload["group_id"] = 30000
    return (PrivateMessageEvent if private else GroupMessageEvent)(**payload)


async def invoke(plugin, client, message, arguments):
    with pytest.raises(FinishedException):
        await plugin.handle_submit(client, message, Message(arguments))


@pytest.mark.parametrize("private", [False, True])
def test_submit_handler_sends_combined_content_to_judge_and_only_one_progress_notice(submit_runtime, private):
    plugin, client, problem, judge, messages = submit_runtime

    async def run():
        await invoke(plugin, client, event(1, "/submit cf easy 先排序", private=private), "cf easy 先排序")
        await invoke(plugin, client, event(2, "/submit cf easy 再双指针", 1, private=private), "cf easy 再双指针")
        await invoke(plugin, client, event(3, "/submit cf easy 补证明", 2, private=private), "cf easy 补证明")

    asyncio.run(run())
    solution = judge.call_args.kwargs["user_solution"]
    assert solution.index("先排序") < solution.index("再双指针") < solution.index("补证明")
    assert "/submit" not in solution
    assert len(messages) == 6  # One receipt and one verdict per submit.
    assert "2 条提交" in str(messages[-2])
    assert "\\\\n" not in str(messages[-2])
    assert plugin._submit_queues["cf:easy"] == []
    client.call_api.assert_not_called()


def test_submit_handler_rejects_other_author_without_new_content(submit_runtime):
    plugin, client, problem, judge, messages = submit_runtime

    async def run():
        await invoke(plugin, client, event(1, "/submit cf easy 别人的答案", user=99999), "cf easy 别人的答案")
        await invoke(plugin, client, event(2, "/submit cf easy", 1), "cf easy")
        await invoke(plugin, client, event(3, "/submit cf easy 我自己的算法", 1), "cf easy 我自己的算法")

    asyncio.run(run())
    assert judge.await_count == 2
    assert judge.call_args.kwargs["user_solution"] == "我自己的算法"
    assert "自己的提交" in str(messages[2])
    assert "自己的提交" in str(messages[3])
    assert plugin._submit_queues["cf:easy"] == []


def test_finished_problem_is_not_reused_when_difficulty_stays_the_same(submit_runtime, monkeypatch):
    plugin, client, problem, judge, messages = submit_runtime

    async def run():
        await invoke(plugin, client, event(1, "/submit cf easy 旧题思路"), "cf easy 旧题思路")
        monkeypatch.setattr(plugin, "get_current_problem", lambda *args, **kwargs: replace(problem, index="B"))
        await invoke(plugin, client, event(2, "/submit cf easy 新题思路", 1), "cf easy 新题思路")

    asyncio.run(run())
    assert judge.call_args.kwargs["user_solution"] == "新题思路"
    assert "不是当前这道题" in str(messages[-2])


def test_problem_advance_immediately_cleans_finished_references(store, monkeypatch):
    from bot.services import problem_random as problems
    from bot.services.submission import problem_snapshot_key

    try:
        nonebot.get_driver()
    except ValueError:
        nonebot.init(driver="~fastapi", log_level="WARNING")
    plugin = importlib.import_module("bot.plugins.problem_random")
    old_problem = RenderedProblem(
        contest_id=1, index="A", rating=1000, tags=[], original_name="Old",
        url="unused", difficulty="easy", statement_image="unused", samples_image="unused", generated_at="old",
    )
    current = replace(old_problem, index="B", generated_at="new")
    other = replace(old_problem, index="C", source="at", difficulty="hard", generated_at="other")
    old_context = replace(store, snapshot=problem_snapshot_key("easy", old_problem, "cf"))
    other_context = replace(store, source="at", difficulty="hard", snapshot=problem_snapshot_key("hard", other, "at"))
    put(old_context, 1, "finished")
    put(other_context, 2, "still active")
    monkeypatch.setattr(plugin, "giveup_to_next", AsyncMock(return_value=current))
    monkeypatch.setattr(plugin, "warm_states_in_background", lambda *args, **kwargs: None)
    monkeypatch.setattr(problems, "get_current_problem", lambda difficulty, source="cf":
                        current if (source, difficulty) == ("cf", "easy") else
                        other if (source, difficulty) == ("at", "hard") else None)
    assert asyncio.run(plugin.advance_problem("easy")) == current
    assert [row["message_id"] for row in rows()] == ["2"]
