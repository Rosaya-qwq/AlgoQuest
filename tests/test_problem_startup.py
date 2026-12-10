import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from bot.services import problem_startup as startup
from bot.services import problem_random, practice_migration, submission


@pytest.fixture
def isolated_startup(monkeypatch):
    monkeypatch.setattr(startup, "_task", None)
    migration = Mock(return_value={"stats_changed": False, "removed_images": 0})
    monkeypatch.setattr(practice_migration, "upgrade_practice_data", migration)
    monkeypatch.setattr(submission, "remove_invalid_rank_users", Mock(return_value=[]))
    monkeypatch.setattr(submission, "repair_rank_stats", Mock(return_value=False))
    return migration


def test_warmup_starts_without_blocking_qq_and_duplicate_start_reuses_task(monkeypatch, isolated_startup):
    async def run():
        entered, release = asyncio.Event(), asyncio.Event()
        async def warmup():
            entered.set()
            await release.wait()
        ensure = AsyncMock(side_effect=warmup)
        monkeypatch.setattr(problem_random, "ensure_all_difficulties_on_startup", ensure)
        task = startup.start_problem_startup()
        assert startup.start_problem_startup() is task
        await entered.wait()
        assert not task.done()
        isolated_startup.assert_called_once()
        release.set()
        await task
        ensure.assert_awaited_once()
        await startup.stop_problem_startup()
        assert startup._task is None
    asyncio.run(run())


def test_shutdown_cancels_inflight_warmup(monkeypatch, isolated_startup):
    async def run():
        entered, cancelled = asyncio.Event(), asyncio.Event()
        async def warmup():
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()
        monkeypatch.setattr(problem_random, "ensure_all_difficulties_on_startup", warmup)
        task = startup.start_problem_startup()
        await entered.wait()
        await startup.stop_problem_startup()
        assert task.cancelled() and cancelled.is_set()
        assert startup._task is None
    asyncio.run(run())


def test_failed_warmup_does_not_crash_service_or_leave_task_unhandled(monkeypatch, isolated_startup):
    async def run():
        ensure = AsyncMock(side_effect=RuntimeError("synthetic fetch failure"))
        monkeypatch.setattr(problem_random, "ensure_all_difficulties_on_startup", ensure)
        first = startup.start_problem_startup()
        await first  # Failure is logged; it cannot abort application startup.
        second = startup.start_problem_startup()
        assert second is not first
        await second
        assert ensure.await_count == 2
        await startup.stop_problem_startup()
    asyncio.run(run())
