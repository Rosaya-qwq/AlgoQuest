"""Live metadata only: no solution text, chat history or completed jobs."""
from dataclasses import dataclass, replace
import itertools
import time
from contextvars import ContextVar
from contextlib import contextmanager


@dataclass(frozen=True)
class QueueEntry:
    token: int
    bot_id: str
    user_id: str
    target: str
    state: str
    created_at: float


_ids=itertools.count(1)
_entries: dict[int,QueueEntry]={}
_current=ContextVar('judge_queue_token',default=None)


def enter(bot_id: str,user_id: str,target: str) -> int:
    token=next(_ids)
    _entries[token]=QueueEntry(token,str(bot_id),str(user_id),target,'等待',time.monotonic())
    return token


def update(token: int,state: str):
    if token in _entries: _entries[token]=replace(_entries[token],state=state)


def leave(token: int):
    _entries.pop(token,None)


def snapshot(bot_id: str) -> list[QueueEntry]:
    return [entry for entry in _entries.values() if entry.bot_id==str(bot_id)]


@contextmanager
def bind(token: int):
    marker=_current.set(token)
    try: yield
    finally: _current.reset(marker)


def mark_current(state: str):
    update(_current.get(),state)
