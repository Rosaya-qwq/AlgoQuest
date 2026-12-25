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
async def start_codex_updates():
    from bot.services import codex_update
    codex_update.start()


@driver.on_shutdown
async def stop_codex_updates():
    from bot.services import codex_update
    await codex_update.stop()


@driver.on_startup
async def start_image_cache():
    from bot.services.image_cache import start
    start()


@driver.on_shutdown
async def stop_image_cache():
    from bot.services.image_cache import stop
    await stop()


@nonebot.adapters.Bot.on_calling_api
async def protect_upload_images(bot,api,data):
    if api in {'send_msg','send_group_msg','send_private_msg'} and data.get('message') is not None:
        from bot.services.image_cache import touch_message
        touch_message(data['message'])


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
    from bot.services.contest_play import import_finished_passes
    try:
        import_finished_passes(str(bot.self_id))
    except Exception:
        logger.exception('Could not import finalized contest ACs; will retry after reconnect')


nonebot.load_from_toml("pyproject.toml")


if __name__ == "__main__":
    nonebot.run()
