from pathlib import Path
import os

import nonebot
from nonebot.adapters.onebot.v11 import Adapter as OneBotV11Adapter
from nonebot.log import logger


PROJECT_ROOT = Path(__file__).resolve().parent
os.chdir(PROJECT_ROOT)

nonebot.init()

driver = nonebot.get_driver()
driver.register_adapter(OneBotV11Adapter)


@driver.on_startup
async def ensure_problem_buffers() -> None:
    from bot.services.problem_random import ensure_all_difficulties_on_startup
    from bot.services.submission import remove_invalid_rank_users, repair_rank_stats

    try:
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


@driver.on_startup
async def start_submission_refs() -> None:
    from bot.services.submission_refs import start_submission_ref_maintenance

    start_submission_ref_maintenance()


@driver.on_shutdown
async def stop_submission_refs() -> None:
    from bot.services.submission_refs import stop_submission_ref_maintenance

    await stop_submission_ref_maintenance()


@driver.on_bot_connect
async def cleanup_bot_rank_record(bot) -> None:
    from bot.services.submission import remove_rank_user

    try:
        if remove_rank_user(str(bot.self_id)):
            logger.info(f"Removed bot self_id {bot.self_id} from rank stats")
    except Exception:
        logger.exception("Unexpected failure while removing bot rank stats")


nonebot.load_from_toml("pyproject.toml")


if __name__ == "__main__":
    nonebot.run()
