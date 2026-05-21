"""Entry point for ShopVDS Mail Bot."""

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from bot import imap_client
from bot.config import config
from bot.database import init_db
from bot.handlers import router
from bot.notifier import notification_loop

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def main() -> None:
    if not config.bot_token:
        logger.error("BOT_TOKEN is not set. Please configure .env file.")
        return
    if not config.admin_ids:
        logger.warning("ADMIN_IDS is not set. Bot will reject all commands.")
    if not config.mail_server:
        logger.warning("MAIL_SERVER is not set; inbox features will fail.")
    else:
        ok, msg = await asyncio.to_thread(imap_client.check_server_reachable)
        (logger.info if ok else logger.warning)("Startup IMAP probe: %s", msg)

    await init_db()

    bot = Bot(token=config.bot_token)
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    logger.info("Starting bot...")
    notifier_task = asyncio.create_task(notification_loop(bot))
    try:
        await dp.start_polling(bot)
    finally:
        notifier_task.cancel()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
