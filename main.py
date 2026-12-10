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
    from bot.services.problem_startup import start_problem_startup

    start_problem_startup()


@driver.on_shutdown
async def stop_problem_buffers() -> None:
    from bot.services.problem_startup import stop_problem_startup

    await stop_problem_startup()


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
