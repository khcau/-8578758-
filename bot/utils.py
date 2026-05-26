"""Utility functions."""

import secrets
import string


_USERNAME_CHARS = string.ascii_lowercase + string.digits
_PASSWORD_SPECIAL = "!@#$%"
_PASSWORD_ALL = string.ascii_letters + string.digits + _PASSWORD_SPECIAL


def generate_username(length: int = 8) -> str:
    return "".join(secrets.choice(_USERNAME_CHARS) for _ in range(length))


def generate_password(length: int = 16) -> str:
    if length < 4:
        raise ValueError("password length must be >= 4")
    pwd = [
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.digits),
        secrets.choice(_PASSWORD_SPECIAL),
    ]
    pwd += [secrets.choice(_PASSWORD_ALL) for _ in range(length - 4)]
    secrets.SystemRandom().shuffle(pwd)
    return "".join(pwd)


def truncate(text: str, max_len: int = 4000) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


def escape_md(text: str) -> str:
    special = r"_*[]()~`>#+-=|{}.!"
    result = []
    for ch in text:
        if ch in special:
            result.append(f"\\{ch}")
        else:
            result.append(ch)
    return "".join(result)


def format_email_preview(subject: str, from_addr: str, date: str, seen: bool) -> str:
    icon = "📨" if not seen else "📧"
    subj = truncate(subject, 50)
    sender = truncate(from_addr, 40)
    return f"{icon} {subj}\n   От: {sender}\n   {date}"
