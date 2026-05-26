"""Telegram bot handlers."""

import asyncio
import functools
import html
import logging
import socket
from contextlib import suppress

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from bot import database as db
from bot import imap_client, ispmanager
from bot.config import config
from bot.keyboards import (
    back_to_main,
    confirm_delete_mailbox,
    confirm_delete_message,
    domain_select,
    inbox_messages,
    interval_options,
    mailbox_actions,
    mailbox_list,
    main_menu,
    mass_create_options,
    message_actions,
    settings_menu,
)
from bot.utils import generate_password, generate_username, truncate

logger = logging.getLogger(__name__)
router = Router()


class ForwardState(StatesGroup):
    waiting_address = State()


class AutoreplyState(StatesGroup):
    waiting_subject = State()
    waiting_text = State()


class ChangePasswordState(StatesGroup):
    waiting_password = State()


def _is_admin(user_id: int) -> bool:
    return user_id in config.admin_ids


def _admin_check(func):
    @functools.wraps(func)
    async def wrapper(update, **kwargs):
        user_id = update.from_user.id if hasattr(update, "from_user") else None
        if user_id and not _is_admin(user_id):
            if isinstance(update, Message):
                await update.answer("⛔ Доступ запрещён.")
            elif isinstance(update, CallbackQuery):
                await update.answer("⛔ Доступ запрещён.", show_alert=True)
            return
        return await func(update, **kwargs)

    return wrapper


def _format_imap_error(exc: BaseException) -> str:
    """Friendly HTML-safe error message for IMAP failures, with a hint for the common one."""
    raw = str(exc) or exc.__class__.__name__
    text = f"❌ Ошибка: {html.escape(raw)}"
    if (
        isinstance(exc, (socket.timeout, TimeoutError))
        or "timed out" in raw.lower()
        or "errno 110" in raw.lower()
    ):
        text += (
            "\n\n⚠️ Похоже, IMAP-сервер недоступен.\n"
            f"Проверьте, что <code>{html.escape(config.mail_server or 'не задан')}</code>"
            f":<code>{config.imap_port}</code> открыт (993/TLS) и совпадает "
            "с настройками почты в ISPmanager."
        )
    return text


async def _safe_edit(callback: CallbackQuery, text: str, **kwargs) -> None:
    """Edit the message tied to a callback, tolerating stale messages."""
    msg = callback.message
    if msg is None:
        try:
            await callback.bot.send_message(callback.from_user.id, text, **kwargs)
        except Exception:
            logger.exception("safe_edit fallback send_message failed")
        return
    try:
        await msg.edit_text(text, **kwargs)
    except TelegramBadRequest as e:
        if "message is not modified" in str(e).lower():
            return
        try:
            await msg.answer(text, **kwargs)
        except Exception:
            logger.exception("safe_edit fallback answer failed")


async def _safe_answer(callback: CallbackQuery, *args, **kwargs) -> None:
    with suppress(TelegramBadRequest, Exception):
        await callback.answer(*args, **kwargs)


async def _resolve_email_domains(
    callback: CallbackQuery,
) -> list[str] | None:
    """Return the list of domains usable for mailbox creation.

    Behavior:
    - Always tries ISPmanager (`emaildomain`) first — this is the source of truth
      for which domains have the mail service enabled.
    - If ``DOMAINS`` is set in ``.env``, it is treated as an *allowlist*: the
      ISP list is filtered down to those names (case-insensitive). This lets
      you hide some domains from the bot without removing them from ISPmanager.
    - If ISPmanager is unreachable, falls back to ``config.domains`` (env list)
      so the bot remains usable.
    - If both fail, shows a clear error message and returns ``None``.

    Returns ``None`` only when an error message has already been sent to the
    user. Otherwise returns a (possibly empty) deduped list.
    """
    isp_domains: list[str] = []
    isp_error: Exception | None = None
    try:
        isp_domains = await ispmanager.list_email_domains()
    except Exception as e:
        logger.exception("Failed to list email domains from ISPmanager")
        isp_error = e

    allowlist = config.domains
    if isp_domains:
        if allowlist:
            allow_lower = {d.lower() for d in allowlist}
            filtered = [d for d in isp_domains if d.lower() in allow_lower]
            if filtered:
                domains = filtered
            else:
                # The allowlist filtered everything out — the user probably
                # has stale names in .env. Use the ISP list anyway so they
                # aren't stuck, and log a warning.
                logger.warning(
                    "DOMAINS allowlist %s does not match any ISP email "
                    "domains %s; using ISP list as-is",
                    allowlist,
                    isp_domains,
                )
                domains = list(isp_domains)
        else:
            domains = list(isp_domains)
    elif allowlist:
        # ISP failed but the user has a manual list — use it.
        domains = list(allowlist)
    else:
        await _safe_edit(
            callback,
            (
                "❌ Не удалось получить список доменов из ISPmanager"
                + (f": {isp_error}" if isp_error else "")
                + "\n\nДобавьте домены в переменную <code>DOMAINS</code> "
                "в файле .env или проверьте подключение к панели."
            ),
            reply_markup=back_to_main(),
            parse_mode="HTML",
        )
        await _safe_answer(callback)
        return None

    # Final dedup preserving order
    seen: set[str] = set()
    out: list[str] = []
    for d in domains:
        key = d.lower()
        if key not in seen:
            seen.add(key)
            out.append(d)
    return out


# ── Start / Main Menu ──


@router.message(Command("start"))
@_admin_check
async def cmd_start(message: Message) -> None:
    await message.answer(
        "📬 <b>ShopVDS Mail Bot</b>\n\nУправление почтовыми ящиками на вашем хостинге.",
        reply_markup=main_menu(),
        parse_mode="HTML",
    )


@router.message(Command("menu"))
@_admin_check
async def cmd_menu(message: Message) -> None:
    await message.answer(
        "📬 Главное меню:",
        reply_markup=main_menu(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "main_menu")
@_admin_check
async def cb_main_menu(callback: CallbackQuery) -> None:
    await _safe_edit(
        callback,
        "📬 <b>ShopVDS Mail Bot</b>\n\nУправление почтовыми ящиками.",
        reply_markup=main_menu(),
        parse_mode="HTML",
    )
    await _safe_answer(callback)


# ── Create Mailbox ──


@router.callback_query(F.data == "create_mailbox")
@_admin_check
async def cb_create_mailbox(callback: CallbackQuery) -> None:
    domains = await _resolve_email_domains(callback)
    if domains is None:
        return
    if not domains:
        await _safe_edit(
            callback,
            "❌ Нет доступных доменов для создания почты.\n"
            "Добавьте почтовый домен в ISPmanager (раздел «Почта → "
            "Почтовые домены») или укажите его в DOMAINS в .env.",
            reply_markup=back_to_main(),
        )
        await _safe_answer(callback)
        return
    await _safe_edit(callback, "Выберите домен:", reply_markup=domain_select(domains, "create"))
    await _safe_answer(callback)


@router.callback_query(F.data.startswith("domain_create:"))
@_admin_check
async def cb_domain_create(callback: CallbackQuery) -> None:
    domain = callback.data.split(":", 1)[1]
    username = generate_username()
    password = generate_password()
    email_addr = f"{username}@{domain}"

    await _safe_edit(callback, "⏳ Создаю ящик...")
    try:
        await ispmanager.create_mailbox(username, domain, password)
        await db.add_mailbox(email_addr, password, domain)
        text = (
            f"✅ Ящик создан!\n\n"
            f"<code>{html.escape(email_addr)}:{html.escape(password)}</code>\n\n"
            f"📧 Email: <code>{html.escape(email_addr)}</code>\n"
            f"🔑 Пароль: <code>{html.escape(password)}</code>"
        )
        await _safe_edit(callback, text, reply_markup=back_to_main(), parse_mode="HTML")
    except Exception as e:
        logger.exception("Create mailbox error")
        await _safe_edit(callback, f"❌ Ошибка: {e}", reply_markup=back_to_main())
    await _safe_answer(callback)


# ── Mailbox List ──


@router.callback_query(F.data == "mailboxes")
@_admin_check
async def cb_mailboxes(callback: CallbackQuery) -> None:
    mailboxes = await db.get_mailboxes()
    if not mailboxes:
        await _safe_edit(callback, "📭 Нет сохранённых ящиков.", reply_markup=back_to_main())
        await _safe_answer(callback)
        return
    await _safe_edit(callback, "📧 Ваши ящики:", reply_markup=mailbox_list(mailboxes))
    await _safe_answer(callback)


@router.callback_query(F.data.startswith("mb:"))
@_admin_check
async def cb_mailbox_detail(callback: CallbackQuery) -> None:
    email_addr = callback.data.split(":", 1)[1]
    mb = await db.get_mailbox(email_addr)
    if not mb:
        await _safe_edit(callback, "❌ Ящик не найден.", reply_markup=back_to_main())
        await _safe_answer(callback)
        return
    notify_on = bool(mb.get("notify", 0))
    text = (
        f"📧 <b>{html.escape(email_addr)}</b>\n"
        f"🔑 Пароль: <code>{html.escape(mb['password'])}</code>\n"
        f"🔔 Уведомления: {'Вкл' if notify_on else 'Выкл'}"
    )
    await _safe_edit(
        callback,
        text,
        reply_markup=mailbox_actions(email_addr, notify_on),
        parse_mode="HTML",
    )
    await _safe_answer(callback)


# ── Delete Mailbox ──


@router.callback_query(F.data.startswith("delete_mb:"))
@_admin_check
async def cb_delete_mailbox(callback: CallbackQuery) -> None:
    email_addr = callback.data.split(":", 1)[1]
    await _safe_edit(
        callback,
        f"⚠️ Удалить ящик <b>{html.escape(email_addr)}</b>?\n\nЭто действие необратимо!",
        reply_markup=confirm_delete_mailbox(email_addr),
        parse_mode="HTML",
    )
    await _safe_answer(callback)


@router.callback_query(F.data.startswith("confirm_del_mb:"))
@_admin_check
async def cb_confirm_delete_mailbox(callback: CallbackQuery) -> None:
    email_addr = callback.data.split(":", 1)[1]
    try:
        await ispmanager.delete_mailbox(email_addr)
        await db.remove_mailbox(email_addr)
        await _safe_edit(callback, f"✅ Ящик {email_addr} удалён.", reply_markup=back_to_main())
    except Exception as e:
        logger.exception("Delete mailbox error")
        await _safe_edit(callback, f"❌ Ошибка: {e}", reply_markup=back_to_main())
    await _safe_answer(callback)


# ── Change Password ──


@router.callback_query(F.data.startswith("randpass:"))
@_admin_check
async def cb_random_password(callback: CallbackQuery) -> None:
    email_addr = callback.data.split(":", 1)[1]
    new_pass = generate_password()
    try:
        await ispmanager.change_password(email_addr, new_pass)
        await db.update_mailbox_password(email_addr, new_pass)
        text = (
            f"✅ Новый пароль для <b>{html.escape(email_addr)}</b>:\n\n"
            f"<code>{html.escape(new_pass)}</code>"
        )
        await _safe_edit(callback, text, reply_markup=back_to_main(), parse_mode="HTML")
    except Exception as e:
        logger.exception("Random password error")
        await _safe_edit(callback, f"❌ Ошибка: {e}", reply_markup=back_to_main())
    await _safe_answer(callback)


@router.callback_query(F.data.startswith("chpass:"))
@_admin_check
async def cb_change_password(callback: CallbackQuery, state: FSMContext) -> None:
    email_addr = callback.data.split(":", 1)[1]
    await state.set_state(ChangePasswordState.waiting_password)
    await state.update_data(email=email_addr)
    await _safe_edit(
        callback,
        f"🔑 Введите новый пароль для <b>{html.escape(email_addr)}</b>:",
        parse_mode="HTML",
    )
    await _safe_answer(callback)


@router.message(ChangePasswordState.waiting_password)
@_admin_check
async def on_new_password(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    email_addr = data["email"]
    new_pass = (message.text or "").strip()
    if not new_pass:
        await message.answer("❌ Пустой пароль. Попробуйте снова или /menu для выхода.")
        return
    try:
        await ispmanager.change_password(email_addr, new_pass)
        await db.update_mailbox_password(email_addr, new_pass)
        await message.answer(
            f"✅ Пароль для <b>{html.escape(email_addr)}</b> изменён.",
            reply_markup=back_to_main(),
            parse_mode="HTML",
        )
    except Exception as e:
        logger.exception("Change password error")
        await message.answer(f"❌ Ошибка: {e}", reply_markup=back_to_main())
    await state.clear()


# ── Toggle Notifications ──


@router.callback_query(F.data.startswith("notify:"))
@_admin_check
async def cb_toggle_notify(callback: CallbackQuery) -> None:
    email_addr = callback.data.split(":", 1)[1]
    new_state = await db.toggle_notify(email_addr)
    status = "включены" if new_state else "выключены"
    await _safe_answer(callback, f"🔔 Уведомления {status}", show_alert=True)
    mb = await db.get_mailbox(email_addr)
    if mb:
        text = (
            f"📧 <b>{html.escape(email_addr)}</b>\n"
            f"🔑 Пароль: <code>{html.escape(mb['password'])}</code>\n"
            f"🔔 Уведомления: {'Вкл' if new_state else 'Выкл'}"
        )
        await _safe_edit(
            callback,
            text,
            reply_markup=mailbox_actions(email_addr, new_state),
            parse_mode="HTML",
        )


# ── Inbox ──


@router.callback_query(F.data == "inbox_select")
@_admin_check
async def cb_inbox_select(callback: CallbackQuery) -> None:
    mailboxes = await db.get_mailboxes()
    if not mailboxes:
        await _safe_edit(callback, "📭 Нет ящиков.", reply_markup=back_to_main())
        await _safe_answer(callback)
        return
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"📧 {mb['email']}",
                    callback_data=f"inbox:{mb['email']}:0",
                )
            ]
            for mb in mailboxes
        ]
        + [[InlineKeyboardButton(text="◀️ Назад", callback_data="main_menu")]]
    )
    await _safe_edit(callback, "Выберите ящик:", reply_markup=kb)
    await _safe_answer(callback)


@router.callback_query(F.data.startswith("inbox:"))
@_admin_check
async def cb_inbox(callback: CallbackQuery) -> None:
    parts = callback.data.split(":")
    email_addr = parts[1]
    offset = int(parts[2]) if len(parts) > 2 else 0

    mb = await db.get_mailbox(email_addr)
    if not mb:
        await _safe_edit(callback, "❌ Ящик не найден.", reply_markup=back_to_main())
        await _safe_answer(callback)
        return

    await _safe_edit(callback, f"⏳ Загружаю входящие {email_addr}...")
    # Acknowledge the callback early so Telegram doesn't expire the token
    # while we wait on IMAP. We answer again later only as a no-op.
    await _safe_answer(callback)
    try:
        messages, total = await asyncio.to_thread(
            imap_client.fetch_inbox, email_addr, mb["password"], "INBOX", 20, offset
        )
        if not messages:
            await _safe_edit(
                callback,
                f"📭 Нет писем в {email_addr}.",
                reply_markup=back_to_main(),
            )
        else:
            text = (
                f"📥 <b>{html.escape(email_addr)}</b>\n"
                f"Писем: {total} | Показано: "
                f"{offset + 1}-{min(offset + 20, total)}"
            )
            await _safe_edit(
                callback,
                text,
                reply_markup=inbox_messages(email_addr, messages, offset, total),
                parse_mode="HTML",
            )
    except Exception as e:
        logger.exception("Inbox error for %s", email_addr)
        await _safe_edit(
            callback,
            _format_imap_error(e),
            reply_markup=back_to_main(),
            parse_mode="HTML",
        )


# ── View Message ──


@router.callback_query(F.data.startswith("msg:"))
@_admin_check
async def cb_view_message(callback: CallbackQuery) -> None:
    parts = callback.data.split(":")
    email_addr = parts[1]
    uid = parts[2]

    mb = await db.get_mailbox(email_addr)
    if not mb:
        await _safe_edit(callback, "❌ Ящик не найден.", reply_markup=back_to_main())
        await _safe_answer(callback)
        return

    await _safe_answer(callback)
    try:
        msg = await asyncio.to_thread(
            imap_client.fetch_message, email_addr, mb["password"], uid
        )
        if not msg:
            await _safe_edit(callback, "❌ Письмо не найдено.", reply_markup=back_to_main())
            return

        body = msg.body_text or "(HTML-письмо без текстовой версии)"
        body = truncate(body, 3500)

        attachments_info = ""
        if msg.attachments:
            attachments_info = "\n📎 Вложения: " + ", ".join(
                html.escape(a) for a in msg.attachments
            )

        text = (
            f"📧 <b>{html.escape(msg.subject)}</b>\n"
            f"👤 От: {html.escape(msg.from_addr)}\n"
            f"📅 {html.escape(msg.date)}\n"
            f"{'📌 Прочитано' if msg.seen else '📨 Непрочитано'}"
            f"{attachments_info}\n\n"
            f"{html.escape(body)}"
        )
        await _safe_edit(
            callback,
            text,
            reply_markup=message_actions(email_addr, uid),
            parse_mode="HTML",
        )
    except Exception as e:
        logger.exception("Message view error")
        await _safe_edit(
            callback,
            _format_imap_error(e),
            reply_markup=back_to_main(),
            parse_mode="HTML",
        )


# ── Message Actions ──


@router.callback_query(F.data.startswith("mark_read:"))
@_admin_check
async def cb_mark_read(callback: CallbackQuery) -> None:
    parts = callback.data.split(":")
    email_addr = parts[1]
    uid = parts[2]
    mb = await db.get_mailbox(email_addr)
    if mb:
        with suppress(Exception):
            await asyncio.to_thread(imap_client.mark_seen, email_addr, mb["password"], uid)
    await _safe_answer(callback, "📌 Отмечено как прочитанное", show_alert=True)


@router.callback_query(F.data.startswith("del_msg:"))
@_admin_check
async def cb_delete_message(callback: CallbackQuery) -> None:
    parts = callback.data.split(":")
    email_addr = parts[1]
    uid = parts[2]
    await _safe_edit(
        callback,
        "⚠️ Удалить это письмо?",
        reply_markup=confirm_delete_message(email_addr, uid),
    )
    await _safe_answer(callback)


@router.callback_query(F.data.startswith("confirm_del_msg:"))
@_admin_check
async def cb_confirm_delete_message(callback: CallbackQuery) -> None:
    parts = callback.data.split(":")
    email_addr = parts[1]
    uid = parts[2]
    mb = await db.get_mailbox(email_addr)
    if mb:
        await _safe_answer(callback)
        try:
            await asyncio.to_thread(
                imap_client.delete_message, email_addr, mb["password"], uid
            )
            await _safe_edit(callback, "✅ Письмо удалено.", reply_markup=back_to_main())
        except Exception as e:
            logger.exception("Delete message error")
            await _safe_edit(
                callback,
                _format_imap_error(e),
                reply_markup=back_to_main(),
                parse_mode="HTML",
            )
    else:
        await _safe_answer(callback)


# ── Forward ──


@router.callback_query(F.data.startswith("forward:"))
@_admin_check
async def cb_forward(callback: CallbackQuery, state: FSMContext) -> None:
    email_addr = callback.data.split(":", 1)[1]
    await state.set_state(ForwardState.waiting_address)
    await state.update_data(email=email_addr)
    await _safe_edit(
        callback,
        f"📨 Введите адрес для пересылки писем с <b>{html.escape(email_addr)}</b>:\n\n"
        "Отправьте <code>off</code> чтобы отключить пересылку.",
        parse_mode="HTML",
    )
    await _safe_answer(callback)


@router.message(ForwardState.waiting_address)
@_admin_check
async def on_forward_address(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    email_addr = data["email"]
    fwd = (message.text or "").strip()
    try:
        if fwd.lower() == "off":
            await ispmanager.set_forward(email_addr, "")
            await message.answer("✅ Пересылка отключена.", reply_markup=back_to_main())
        else:
            await ispmanager.set_forward(email_addr, fwd)
            await message.answer(
                f"✅ Пересылка на {fwd} настроена.", reply_markup=back_to_main()
            )
    except Exception as e:
        logger.exception("Forward error")
        await message.answer(f"❌ Ошибка: {e}", reply_markup=back_to_main())
    await state.clear()


# ── Autoresponder ──


@router.callback_query(F.data.startswith("autoreply:"))
@_admin_check
async def cb_autoreply(callback: CallbackQuery, state: FSMContext) -> None:
    email_addr = callback.data.split(":", 1)[1]
    await state.set_state(AutoreplyState.waiting_subject)
    await state.update_data(email=email_addr)
    await _safe_edit(
        callback,
        f"💬 Настройка автоответчика для <b>{html.escape(email_addr)}</b>\n\n"
        "Введите тему автоответа (или <code>off</code> чтобы отключить):",
        parse_mode="HTML",
    )
    await _safe_answer(callback)


@router.message(AutoreplyState.waiting_subject)
@_admin_check
async def on_autoreply_subject(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if text.lower() == "off":
        data = await state.get_data()
        try:
            await ispmanager.set_autoresponder(data["email"], False)
            await message.answer("✅ Автоответчик отключён.", reply_markup=back_to_main())
        except Exception as e:
            logger.exception("Autoreply off error")
            await message.answer(f"❌ Ошибка: {e}", reply_markup=back_to_main())
        await state.clear()
        return
    await state.update_data(subject=text)
    await state.set_state(AutoreplyState.waiting_text)
    await message.answer("Теперь введите текст автоответа:")


@router.message(AutoreplyState.waiting_text)
@_admin_check
async def on_autoreply_text(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    body = (message.text or "").strip()
    try:
        await ispmanager.set_autoresponder(
            data["email"], True, data["subject"], body
        )
        await message.answer("✅ Автоответчик настроен.", reply_markup=back_to_main())
    except Exception as e:
        logger.exception("Autoreply error")
        await message.answer(f"❌ Ошибка: {e}", reply_markup=back_to_main())
    await state.clear()


# ── Settings ──


@router.callback_query(F.data == "settings")
@_admin_check
async def cb_settings(callback: CallbackQuery) -> None:
    interval_raw = await db.get_setting("check_interval", str(config.check_interval))
    try:
        interval_sec = int(interval_raw)
    except ValueError:
        interval_sec = config.check_interval
    if interval_sec > 0:
        interval_min = interval_sec // 60
        text = f"⚙️ <b>Настройки</b>\n\n🔔 Интервал проверки: {interval_min} мин"
    else:
        text = "⚙️ <b>Настройки</b>\n\n🔔 Уведомления выключены"
    await _safe_edit(callback, text, reply_markup=settings_menu(), parse_mode="HTML")
    await _safe_answer(callback)


@router.callback_query(F.data == "set_interval")
@_admin_check
async def cb_set_interval(callback: CallbackQuery) -> None:
    await _safe_edit(
        callback,
        "Выберите интервал проверки новых писем:",
        reply_markup=interval_options(),
    )
    await _safe_answer(callback)


@router.callback_query(F.data.startswith("interval:"))
@_admin_check
async def cb_interval(callback: CallbackQuery) -> None:
    val_str = callback.data.split(":")[1]
    try:
        val = int(val_str)
    except ValueError:
        await _safe_answer(callback, "❌ Некорректное значение", show_alert=True)
        return
    await db.set_setting("check_interval", str(val))
    if val > 0:
        await _safe_answer(callback, f"✅ Интервал: {val // 60} мин", show_alert=True)
    else:
        await _safe_answer(callback, "✅ Уведомления выключены", show_alert=True)
    await cb_settings(callback)


@router.callback_query(F.data == "stats")
@_admin_check
async def cb_stats(callback: CallbackQuery) -> None:
    mailboxes = await db.get_mailboxes()
    notify_count = sum(1 for m in mailboxes if m.get("notify"))
    text = (
        f"📊 <b>Статистика</b>\n\n"
        f"📧 Ящиков в боте: {len(mailboxes)}\n"
        f"🔔 С уведомлениями: {notify_count}\n"
    )
    try:
        isp_mailboxes = await ispmanager.list_mailboxes()
        text += f"📬 Ящиков на сервере: {len(isp_mailboxes)}"
    except Exception:
        text += "📬 Ящиков на сервере: (нет доступа)"
    await _safe_edit(callback, text, reply_markup=back_to_main(), parse_mode="HTML")
    await _safe_answer(callback)


# ── Mass Create ──


@router.callback_query(F.data == "mass_create")
@_admin_check
async def cb_mass_create(callback: CallbackQuery) -> None:
    await _safe_edit(
        callback,
        "📦 Массовое создание ящиков\n\nВыберите количество:",
        reply_markup=mass_create_options(),
    )
    await _safe_answer(callback)


@router.callback_query(F.data.startswith("mass_count:"))
@_admin_check
async def cb_mass_count(callback: CallbackQuery) -> None:
    count = int(callback.data.split(":")[1])
    domains = await _resolve_email_domains(callback)
    if domains is None:
        return
    if not domains:
        await _safe_edit(
            callback,
            "❌ Нет доступных доменов для создания почты.",
            reply_markup=back_to_main(),
        )
        await _safe_answer(callback)
        return
    if len(domains) == 1:
        await _do_mass_create(callback, domains[0], count)
    else:
        buttons = []
        for d in domains:
            cb_data = f"mass_domain:{count}:{d}"
            # Telegram allows up to 64 bytes in callback_data; skip too-long
            # domains rather than crashing the whole keyboard.
            if len(cb_data.encode("utf-8")) > 64:
                logger.warning("Skipping domain %r in mass picker (callback_data too long)", d)
                continue
            buttons.append([InlineKeyboardButton(text=f"🌐 {d}", callback_data=cb_data)])
        buttons.append([InlineKeyboardButton(text="◀️ Назад", callback_data="main_menu")])
        kb = InlineKeyboardMarkup(inline_keyboard=buttons)
        await _safe_edit(callback, "Выберите домен:", reply_markup=kb)
    await _safe_answer(callback)


@router.callback_query(F.data.startswith("mass_domain:"))
@_admin_check
async def cb_mass_domain(callback: CallbackQuery) -> None:
    parts = callback.data.split(":")
    count = int(parts[1])
    domain = parts[2]
    await _do_mass_create(callback, domain, count)
    await _safe_answer(callback)


async def _do_mass_create(callback: CallbackQuery, domain: str, count: int) -> None:
    await _safe_edit(callback, f"⏳ Создаю {count} ящиков на {domain}...")
    created: list[str] = []
    errors = 0
    for _ in range(count):
        username = generate_username()
        password = generate_password()
        email_addr = f"{username}@{domain}"
        try:
            await ispmanager.create_mailbox(username, domain, password)
            await db.add_mailbox(email_addr, password, domain)
            created.append(f"{email_addr}:{password}")
        except Exception:
            logger.exception("Mass create error for %s", email_addr)
            errors += 1

    if created:
        text = (
            f"✅ Создано {len(created)} ящиков"
            + (f" (ошибок: {errors})" if errors else "")
            + ":\n\n"
        )
        text += "\n".join(f"<code>{html.escape(c)}</code>" for c in created)
        await _safe_edit(callback, text, reply_markup=back_to_main(), parse_mode="HTML")
    else:
        await _safe_edit(
            callback, "❌ Не удалось создать ящики.", reply_markup=back_to_main()
        )


# ── Export ──


@router.callback_query(F.data == "export")
@_admin_check
async def cb_export(callback: CallbackQuery) -> None:
    mailboxes = await db.get_mailboxes()
    if not mailboxes:
        await _safe_edit(
            callback, "📭 Нет ящиков для экспорта.", reply_markup=back_to_main()
        )
        await _safe_answer(callback)
        return
    lines = [f"{m['email']}:{m['password']}" for m in mailboxes]
    content = "\n".join(lines)
    file = BufferedInputFile(content.encode("utf-8"), filename="mailboxes.txt")
    target = callback.message if callback.message else None
    if target is not None:
        await target.answer_document(
            file, caption=f"📤 Экспорт: {len(mailboxes)} ящиков"
        )
    else:
        await callback.bot.send_document(
            callback.from_user.id,
            file,
            caption=f"📤 Экспорт: {len(mailboxes)} ящиков",
        )
    await _safe_answer(callback)
