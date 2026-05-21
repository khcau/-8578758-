"""Background task for checking new emails and sending notifications."""

import asyncio
import logging

from aiogram import Bot

from bot import database as db
from bot import imap_client
from bot.config import config

logger = logging.getLogger(__name__)

_last_counts: dict[str, int] = {}
_seeded: set[str] = set()


async def check_new_emails(bot: Bot) -> None:
    mailboxes = await db.get_notified_mailboxes()
    for mb in mailboxes:
        email_addr = mb["email"]
        password = mb["password"]
        try:
            count = await asyncio.to_thread(
                imap_client.get_unseen_count, email_addr, password
            )
        except Exception:
            logger.exception("Failed to check %s", email_addr)
            continue

        # First successful read just seeds the baseline so we don't spam
        # admins with an "+N new" message every restart.
        if email_addr not in _seeded:
            _last_counts[email_addr] = count
            _seeded.add(email_addr)
            continue

        prev = _last_counts.get(email_addr, 0)
        if count > prev:
            diff = count - prev
            for admin_id in config.admin_ids:
                try:
                    await bot.send_message(
                        admin_id,
                        f"📬 Новых писем на <b>{email_addr}</b>: {diff}\n"
                        f"(Всего непрочитанных: {count})",
                        parse_mode="HTML",
                    )
                except Exception:
                    logger.exception("Failed to send notification to %s", admin_id)
        _last_counts[email_addr] = count


async def notification_loop(bot: Bot) -> None:
    while True:
        interval_str = await db.get_setting("check_interval", str(config.check_interval))
        try:
            interval = int(interval_str)
        except ValueError:
            interval = config.check_interval
        if interval <= 0:
            await asyncio.sleep(60)
            continue
        try:
            await check_new_emails(bot)
        except Exception:
            logger.exception("Notification loop error")
        await asyncio.sleep(interval)
