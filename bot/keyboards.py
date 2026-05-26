"""Inline keyboards for the bot."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📧 Мои ящики", callback_data="mailboxes"),
            InlineKeyboardButton(text="➕ Создать ящик", callback_data="create_mailbox"),
        ],
        [
            InlineKeyboardButton(text="📥 Входящие", callback_data="inbox_select"),
            InlineKeyboardButton(text="⚙️ Настройки", callback_data="settings"),
        ],
        [
            InlineKeyboardButton(text="📦 Массовое создание", callback_data="mass_create"),
            InlineKeyboardButton(text="📤 Экспорт", callback_data="export"),
        ],
    ])


def domain_select(domains: list[str], action: str = "create") -> InlineKeyboardMarkup:
    buttons = []
    prefix = f"domain_{action}:"
    for domain in domains:
        callback_data = f"{prefix}{domain}"
        # Telegram requires callback_data <= 64 bytes. Skip domains whose
        # button would exceed the limit instead of crashing the keyboard.
        if len(callback_data.encode("utf-8")) > 64:
            continue
        buttons.append([InlineKeyboardButton(
            text=f"🌐 {domain}",
            callback_data=callback_data,
        )])
    buttons.append([InlineKeyboardButton(text="◀️ Назад", callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def mailbox_actions(email_addr: str, notify_on: bool) -> InlineKeyboardMarkup:
    notify_text = "🔕 Выкл уведомления" if notify_on else "🔔 Вкл уведомления"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📥 Входящие", callback_data=f"inbox:{email_addr}:0")],
        [
            InlineKeyboardButton(text="🔑 Сменить пароль", callback_data=f"chpass:{email_addr}"),
            InlineKeyboardButton(text="🔄 Рандомный пароль", callback_data=f"randpass:{email_addr}"),
        ],
        [InlineKeyboardButton(text=notify_text, callback_data=f"notify:{email_addr}")],
        [
            InlineKeyboardButton(text="📨 Пересылка", callback_data=f"forward:{email_addr}"),
            InlineKeyboardButton(text="💬 Автоответчик", callback_data=f"autoreply:{email_addr}"),
        ],
        [InlineKeyboardButton(text="❌ Удалить ящик", callback_data=f"delete_mb:{email_addr}")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="mailboxes")],
    ])


def mailbox_list(mailboxes: list[dict]) -> InlineKeyboardMarkup:
    buttons = []
    for mb in mailboxes:
        email_addr = mb["email"]
        buttons.append([InlineKeyboardButton(text=f"📧 {email_addr}", callback_data=f"mb:{email_addr}")])
    buttons.append([InlineKeyboardButton(text="◀️ Назад", callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def inbox_messages(email_addr: str, messages: list, offset: int, total: int, page_size: int = 20) -> InlineKeyboardMarkup:
    buttons = []
    for msg in messages:
        icon = "📨" if not msg.seen else "📧"
        subj = msg.subject[:40] if len(msg.subject) > 40 else msg.subject
        buttons.append([InlineKeyboardButton(
            text=f"{icon} {subj}",
            callback_data=f"msg:{email_addr}:{msg.uid}",
        )])
    nav_buttons = []
    if offset > 0:
        nav_buttons.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"inbox:{email_addr}:{offset - page_size}"))
    if offset + page_size < total:
        nav_buttons.append(InlineKeyboardButton(text="➡️ Далее", callback_data=f"inbox:{email_addr}:{offset + page_size}"))
    if nav_buttons:
        buttons.append(nav_buttons)
    buttons.append([InlineKeyboardButton(text="🔄 Обновить", callback_data=f"inbox:{email_addr}:{offset}")])
    buttons.append([InlineKeyboardButton(text="◀️ К ящикам", callback_data="mailboxes")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def message_actions(email_addr: str, uid: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📌 Прочитано", callback_data=f"mark_read:{email_addr}:{uid}"),
            InlineKeyboardButton(text="🗑 Удалить", callback_data=f"del_msg:{email_addr}:{uid}"),
        ],
        [InlineKeyboardButton(text="◀️ К списку", callback_data=f"inbox:{email_addr}:0")],
    ])


def confirm_delete_mailbox(email_addr: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Да, удалить", callback_data=f"confirm_del_mb:{email_addr}"),
            InlineKeyboardButton(text="❌ Отмена", callback_data=f"mb:{email_addr}"),
        ],
    ])


def confirm_delete_message(email_addr: str, uid: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Да, удалить", callback_data=f"confirm_del_msg:{email_addr}:{uid}"),
            InlineKeyboardButton(text="❌ Отмена", callback_data=f"msg:{email_addr}:{uid}"),
        ],
    ])


def settings_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔔 Интервал уведомлений", callback_data="set_interval")],
        [InlineKeyboardButton(text="📊 Статистика", callback_data="stats")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="main_menu")],
    ])


def interval_options() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="1 мин", callback_data="interval:60"),
            InlineKeyboardButton(text="5 мин", callback_data="interval:300"),
            InlineKeyboardButton(text="15 мин", callback_data="interval:900"),
        ],
        [
            InlineKeyboardButton(text="30 мин", callback_data="interval:1800"),
            InlineKeyboardButton(text="Выкл", callback_data="interval:0"),
        ],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="settings")],
    ])


def back_to_main() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Главное меню", callback_data="main_menu")],
    ])


def mass_create_options() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="5 ящиков", callback_data="mass_count:5"),
            InlineKeyboardButton(text="10 ящиков", callback_data="mass_count:10"),
            InlineKeyboardButton(text="20 ящиков", callback_data="mass_count:20"),
        ],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="main_menu")],
    ])
