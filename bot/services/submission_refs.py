"""Bounded, persistent references to a user's own submissions, never chat history."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager, suppress
from dataclasses import dataclass
import hashlib
import sqlite3
import time

from nonebot.log import logger

from bot.services.paths import runtime_data_dir
from bot.services.submission import MAX_REVIEW_SUBMISSION_CHARS

SUBMISSION_REFS_PATH = runtime_data_dir() / "submissions/references.sqlite3"
RETENTION_SECONDS = 24 * 60 * 60
MAX_RECORDS = 1000
MAX_CHAIN_LENGTH = 20  # Includes the new submission.
CLEANUP_INTERVAL_SECONDS = 60
_maintenance_task: asyncio.Task | None = None


@dataclass(frozen=True)
class SubmissionContext:
    bot_id: str
    user_id: str
    conversation: str
    source: str
    difficulty: str
    snapshot: str

    @property
    def snapshot_hash(self) -> str:
        return hashlib.sha256(self.snapshot.encode()).hexdigest()


@dataclass(frozen=True)
class PreparedSubmission:
    text: str
    referenced_count: int = 0
    notice: str = ""


class SubmissionInputError(ValueError):
    """The submission cannot be judged without dropping user-provided content."""


@contextmanager
def _connect():
    SUBMISSION_REFS_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(SUBMISSION_REFS_PATH, timeout=5)
    connection.row_factory = sqlite3.Row
    try:
        # Reclaim deleted text and free pages instead of retaining a growing archive.
        connection.execute("PRAGMA auto_vacuum = FULL")
        connection.execute("PRAGMA secure_delete = ON")
        connection.execute("""CREATE TABLE IF NOT EXISTS submission_refs (
            bot_id TEXT NOT NULL, message_id TEXT NOT NULL,
            user_id TEXT NOT NULL, conversation TEXT NOT NULL,
            source TEXT NOT NULL, difficulty TEXT NOT NULL, snapshot TEXT NOT NULL,
            text TEXT NOT NULL, parent_id TEXT, created_at REAL NOT NULL,
            PRIMARY KEY (bot_id, message_id)
        )""")
        with connection:
            yield connection
    finally:
        connection.close()


def _prune(connection: sqlite3.Connection, now: float) -> None:
    connection.execute("DELETE FROM submission_refs WHERE created_at <= ?", (now - RETENTION_SECONDS,))
    connection.execute("""DELETE FROM submission_refs WHERE rowid NOT IN (
        SELECT rowid FROM submission_refs ORDER BY created_at DESC, rowid DESC LIMIT ?
    )""", (MAX_RECORDS,))


def _reference_chain(connection, context: SubmissionContext, reply_id: str):
    chain: list[str] = []
    visited: set[str] = set()
    current_id: str | None = reply_id
    while current_id is not None:
        if current_id in visited:
            return [], "引用链绕回去了，这次没带引用内容。"
        if len(visited) >= MAX_CHAIN_LENGTH - 1:
            raise SubmissionInputError(f"这条引用链已经有 {MAX_CHAIN_LENGTH - 1} 条了，把思路整理成一条再交吧。")
        visited.add(current_id)
        row = connection.execute(
            "SELECT * FROM submission_refs WHERE bot_id = ? AND message_id = ?",
            (context.bot_id, current_id),
        ).fetchone()
        if row is None:
            return [], "引用没有可用的提交记录，可能不是提交消息，或记录已经清理了。这次没带引用内容。"
        if row["user_id"] != context.user_id:
            return [], "只能引用你自己的提交，这次没带引用内容。"
        if row["conversation"] != context.conversation:
            return [], "只能引用当前群或私聊里的提交，这次没带引用内容。"
        if (row["source"], row["difficulty"], row["snapshot"]) != (
            context.source, context.difficulty, context.snapshot_hash,
        ):
            return [], "引用的不是当前这道题，这次没带引用内容。"
        chain.append(row["text"])
        current_id = row["parent_id"]
    return list(reversed(chain)), ""


def prepare_submission(
    context: SubmissionContext, *, message_id: int | str,
    text: str, reply_id: int | str | None = None,
) -> PreparedSubmission:
    """Resolve only records observed by /submit; quoted text is never trusted.

    Each message stores only its new text and the validated parent ID. All
    ancestors must still belong to the same author, conversation and snapshot.
    A broken/expired chain is ignored in full, with an explicit user notice.
    """
    text = text.strip()
    if len(text) > MAX_REVIEW_SUBMISSION_CHARS:
        raise SubmissionInputError(f"这次提交太长了，整理到 {MAX_REVIEW_SUBMISSION_CHARS} 字以内再交吧。")
    now = time.time()
    with _connect() as connection:
        _prune(connection, now)
        chain, notice = _reference_chain(connection, context, str(reply_id)) if reply_id is not None else ([], "")
        parts = [part for part in [*chain, text] if part.strip()]
        combined = "\n\n".join(
            f"【第 {index} 段提交】\n{part}" for index, part in enumerate(parts, 1)
        ) if chain else text
        if not combined:
            raise SubmissionInputError(
                notice + "\n补上这次的思路，或重新引用自己的同题提交。"
                if notice else "还没写思路，在难度后面补上就行，比如 /submit cf easy 我的做法是……"
            )
        if len(combined) > MAX_REVIEW_SUBMISSION_CHARS:
            raise SubmissionInputError(f"引用和这次提交合起来超过 {MAX_REVIEW_SUBMISSION_CHARS} 字了，整理成一条再交吧。")
        # Never overwrite an earlier observation with a forged quote or duplicate event.
        connection.execute("""INSERT OR IGNORE INTO submission_refs
            (bot_id, message_id, user_id, conversation, source, difficulty, snapshot, text, parent_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (context.bot_id, str(message_id), context.user_id, context.conversation,
             context.source, context.difficulty, context.snapshot_hash, text,
             str(reply_id) if chain else None, now),
        )
        _prune(connection, now)
    return PreparedSubmission(combined, len(chain), notice)


def cleanup_submission_refs(active_snapshots: set[str] | None = None) -> None:
    """Delete expired/overflow records and, when known, completed problem rounds."""
    if not SUBMISSION_REFS_PATH.exists():
        return
    with _connect() as connection:
        _prune(connection, time.time())
        if active_snapshots is not None:
            hashes = [hashlib.sha256(snapshot.encode()).hexdigest() for snapshot in active_snapshots]
            if hashes:
                placeholders = ",".join("?" for _ in hashes)
                connection.execute(f"DELETE FROM submission_refs WHERE snapshot NOT IN ({placeholders})", hashes)
            else:
                connection.execute("DELETE FROM submission_refs")


def cleanup_completed_submission_refs() -> None:
    from bot.services.problem_random import DIFFICULTIES_BY_SOURCE, get_current_problem
    from bot.services.submission import problem_snapshot_key

    snapshots = {
        problem_snapshot_key(difficulty, problem, source)
        for source, difficulties in DIFFICULTIES_BY_SOURCE.items()
        for difficulty in difficulties
        if (problem := get_current_problem(difficulty, source=source)) is not None
    }
    cleanup_submission_refs(snapshots)


async def _maintain_refs() -> None:
    while True:
        try:
            cleanup_completed_submission_refs()
        except (OSError, sqlite3.Error):
            logger.warning("Cannot clean up submission reference records")
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)


def start_submission_ref_maintenance() -> None:
    global _maintenance_task
    if _maintenance_task is None or _maintenance_task.done():
        _maintenance_task = asyncio.create_task(_maintain_refs())


async def stop_submission_ref_maintenance() -> None:
    global _maintenance_task
    if _maintenance_task is not None:
        _maintenance_task.cancel()
        with suppress(asyncio.CancelledError):
            await _maintenance_task
        _maintenance_task = None
