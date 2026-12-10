"""Warm problem buffers in the background so QQ can connect immediately."""
from __future__ import annotations

import asyncio
from contextlib import suppress

from nonebot.log import logger

_task: asyncio.Task | None = None


async def _warmup() -> None:
    try:
        from bot.services.problem_random import ensure_all_difficulties_on_startup
        from bot.services.submission import remove_invalid_rank_users, repair_rank_stats
        from bot.services.practice_migration import upgrade_practice_data

        migration = upgrade_practice_data()
        if migration["stats_changed"] or migration["removed_images"]:
            logger.info(f"Updated practice data and invalidated old score images: {migration}")
        removed_user_ids = remove_invalid_rank_users()
        if removed_user_ids:
            logger.info(f"Removed invalid rank user ids on startup: {removed_user_ids}")
        if repair_rank_stats():
            logger.info("Repaired aggregate rank counters from per-source solved counts")
        await ensure_all_difficulties_on_startup()
    except Exception:
        logger.exception("Unexpected failure while ensuring problem buffers")


def start_problem_startup() -> asyncio.Task:
    global _task
    if _task is None or _task.done():
        logger.info("Problem warmup is running in the background; QQ connection does not wait for missing buffers.")
        _task = asyncio.create_task(_warmup(), name="problem-startup-warmup")
    return _task


async def stop_problem_startup() -> None:
    global _task
    task = _task
    _task = None
    if task is not None:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
