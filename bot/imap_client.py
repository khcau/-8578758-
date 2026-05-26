"""IMAP client for reading emails."""

from __future__ import annotations

import email
import email.header
import email.message
import email.utils
import imaplib
import ssl
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Iterator

from bot.config import config


@dataclass
class EmailMessage:
    uid: str
    subject: str
    from_addr: str
    date: str
    seen: bool
    body_text: str = ""
    body_html: str = ""
    attachments: list[str] = field(default_factory=list)


def _decode_header(header: str | None) -> str:
    if not header:
        return ""
    parts = email.header.decode_header(header)
    decoded = []
    for data, charset in parts:
        if isinstance(data, bytes):
            decoded.append(data.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(data)
    return "".join(decoded)


def _decode_subject(header: str | None) -> str:
    return _decode_header(header) or "(нет темы)"


def _decode_addr(header: str | None) -> str:
    if not header:
        return "unknown"
    name, addr = email.utils.parseaddr(header)
    decoded_name = _decode_header(name)
    if decoded_name and addr:
        return f"{decoded_name} <{addr}>"
    return addr or decoded_name or header


def _get_text(msg: email.message.Message) -> tuple[str, str]:
    text_body = ""
    html_body = ""
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            disposition = str(part.get("Content-Disposition", ""))
            if "attachment" in disposition:
                continue
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            charset = part.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if content_type == "text/plain" and not text_body:
                text_body = decoded
            elif content_type == "text/html" and not html_body:
                html_body = decoded
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if msg.get_content_type() == "text/html":
                html_body = decoded
            else:
                text_body = decoded
    return text_body, html_body


def _get_attachments(msg: email.message.Message) -> list[str]:
    attachments = []
    if msg.is_multipart():
        for part in msg.walk():
            disposition = str(part.get("Content-Disposition", ""))
            if "attachment" in disposition:
                filename = part.get_filename()
                if filename:
                    attachments.append(_decode_header(filename) or filename)
    return attachments


def _ssl_context() -> ssl.SSLContext:
    if config.imap_ssl_verify:
        return ssl.create_default_context()
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _check_uid(uid: str) -> str:
    """Validate UID string is a positive integer (IMAP UIDs are uint32)."""
    if not uid or not uid.isdigit():
        raise ValueError(f"Invalid UID: {uid!r}")
    return uid


def _parse_uid_from_meta(meta: str) -> str:
    """Pull NNN out of a FETCH response metadata line like '1 (UID 42 FLAGS ...'."""
    idx = meta.find("UID ")
    if idx == -1:
        return ""
    digits = []
    for ch in meta[idx + 4 :]:
        if ch.isdigit():
            digits.append(ch)
        else:
            break
    return "".join(digits)


@contextmanager
def imap_session(
    email_addr: str,
    password: str,
    folder: str | None = "INBOX",
    readonly: bool = True,
) -> Iterator[imaplib.IMAP4_SSL]:
    """Open a single IMAP session with timeout, ensure proper teardown.

    Raises whatever the IMAP layer raises (socket.timeout, OSError, IMAP4.error).
    """
    conn = imaplib.IMAP4_SSL(
        config.mail_server,
        config.imap_port,
        ssl_context=_ssl_context(),
        timeout=config.imap_timeout,
    )
    selected = False
    logged_in = False
    try:
        conn.login(email_addr, password)
        logged_in = True
        if folder:
            conn.select(folder, readonly=readonly)
            selected = True
        yield conn
    finally:
        try:
            if selected and not readonly:
                try:
                    conn.close()
                except Exception:
                    pass
            if logged_in:
                try:
                    conn.logout()
                except Exception:
                    pass
        finally:
            try:
                conn.shutdown()
            except Exception:
                pass


def fetch_inbox(
    email_addr: str,
    password: str,
    folder: str = "INBOX",
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[EmailMessage], int]:
    with imap_session(email_addr, password, folder, readonly=True) as conn:
        _, data = conn.uid("SEARCH", "ALL")
        all_uids = data[0].split() if data and data[0] else []
        total = len(all_uids)
        all_uids.reverse()
        selected = all_uids[offset : offset + limit]
        if not selected:
            return [], total

        parsed: dict[str, EmailMessage] = {}
        for uid_b in selected:
            uid_str = uid_b.decode("ascii") if isinstance(uid_b, bytes) else str(uid_b)
            _, msg_data = conn.uid(
                "FETCH",
                uid_str,
                "(FLAGS BODY.PEEK[HEADER.FIELDS (SUBJECT FROM DATE)])",
            )
            if not msg_data or not msg_data[0]:
                continue
            raw = msg_data[0]
            if not isinstance(raw, tuple):
                continue
            meta = (
                raw[0].decode("utf-8", errors="replace")
                if isinstance(raw[0], bytes)
                else str(raw[0])
            )
            header_bytes = raw[1] if isinstance(raw[1], bytes) else raw[1].encode()
            seen = "\\Seen" in meta
            msg = email.message_from_bytes(header_bytes)
            parsed[uid_str] = EmailMessage(
                uid=uid_str,
                subject=_decode_subject(msg.get("Subject")),
                from_addr=_decode_addr(msg.get("From")),
                date=msg.get("Date", ""),
                seen=seen,
            )

        ordered = []
        for uid_b in selected:
            uid_str = uid_b.decode("ascii") if isinstance(uid_b, bytes) else str(uid_b)
            if uid_str in parsed:
                ordered.append(parsed[uid_str])
        return ordered, total


def fetch_message(
    email_addr: str, password: str, uid: str, folder: str = "INBOX"
) -> EmailMessage | None:
    uid = _check_uid(uid)
    with imap_session(email_addr, password, folder, readonly=False) as conn:
        _, msg_data = conn.uid("FETCH", uid, "(RFC822)")
        if not msg_data or not msg_data[0]:
            return None
        raw = msg_data[0]
        if not isinstance(raw, tuple):
            return None
        raw_email = raw[1] if isinstance(raw[1], bytes) else raw[1].encode()
        msg = email.message_from_bytes(raw_email)
        text_body, html_body = _get_text(msg)
        attachments = _get_attachments(msg)

        _, flags_data = conn.uid("FETCH", uid, "(FLAGS)")
        seen = False
        if flags_data and flags_data[0]:
            flags_raw = flags_data[0]
            flags_str = (
                flags_raw.decode("utf-8", errors="replace")
                if isinstance(flags_raw, bytes)
                else str(flags_raw)
            )
            seen = "\\Seen" in flags_str

        return EmailMessage(
            uid=uid,
            subject=_decode_subject(msg.get("Subject")),
            from_addr=_decode_addr(msg.get("From")),
            date=msg.get("Date", ""),
            seen=seen,
            body_text=text_body,
            body_html=html_body,
            attachments=attachments,
        )


def delete_message(
    email_addr: str, password: str, uid: str, folder: str = "INBOX"
) -> None:
    uid = _check_uid(uid)
    with imap_session(email_addr, password, folder, readonly=False) as conn:
        conn.uid("STORE", uid, "+FLAGS", "(\\Deleted)")
        conn.expunge()


def mark_seen(
    email_addr: str, password: str, uid: str, folder: str = "INBOX"
) -> None:
    uid = _check_uid(uid)
    with imap_session(email_addr, password, folder, readonly=False) as conn:
        conn.uid("STORE", uid, "+FLAGS", "(\\Seen)")


def get_unseen_count(email_addr: str, password: str, folder: str = "INBOX") -> int:
    with imap_session(email_addr, password, folder, readonly=True) as conn:
        _, data = conn.uid("SEARCH", "UNSEEN")
        uids = data[0].split() if data and data[0] else []
        return len(uids)


def check_server_reachable() -> tuple[bool, str]:
    """Lightweight diagnostic: try opening the IMAP TLS socket.

    Returns (ok, message). Used by startup checks; no login attempted.
    """
    import socket

    try:
        sock = socket.create_connection(
            (config.mail_server, config.imap_port),
            timeout=config.imap_timeout,
        )
        sock.close()
        return True, f"IMAP {config.mail_server}:{config.imap_port} reachable"
    except OSError as e:
        return False, f"IMAP {config.mail_server}:{config.imap_port} unreachable: {e}"
