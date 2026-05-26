"""ISPmanager API client for email management."""

import ssl
import xml.etree.ElementTree as ET

import aiohttp

from bot.config import config


def _ssl_context() -> ssl.SSLContext:
    if config.isp_ssl_verify:
        return ssl.create_default_context()
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


async def _request(func: str, **params: str) -> ET.Element:
    """POST to ISPmanager. Credentials go in the body, not the URL query string."""
    url = f"{config.isp_url}/ispmgr"
    data = {
        "authinfo": f"{config.isp_user}:{config.isp_password}",
        "out": "xml",
        "func": func,
        **params,
    }
    connector = aiohttp.TCPConnector(ssl=_ssl_context())
    timeout = aiohttp.ClientTimeout(total=config.isp_timeout, connect=10)
    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
        async with session.post(url, data=data) as resp:
            text = await resp.text()
            root = ET.fromstring(text)
            error = root.find(".//error")
            if error is not None:
                code = error.get("code", "unknown")
                msg = error.text or error.get("msg", "Unknown error")
                raise RuntimeError(f"ISPmanager error [{code}]: {msg}")
            return root


async def list_mailboxes() -> list[dict]:
    root = await _request("email")
    result = []
    for elem in root.findall(".//elem"):
        name_el = elem.find("name")
        if name_el is None or not name_el.text:
            continue
        entry: dict[str, str | bool] = {"name": name_el.text}
        for child in elem:
            if child.tag != "name" and child.text:
                entry[child.tag] = child.text
        disabled_el = elem.find("disabled")
        entry["disabled"] = disabled_el is not None and disabled_el.text == "on"
        result.append(entry)
    return result


async def create_mailbox(name: str, domain: str, password: str) -> None:
    # IMPORTANT: ISPmanager 6 (dragon theme) expects the field to be called
    # `domainname`, not `domain`. If we send `domain`, ISPmanager silently
    # ignores it and falls back to the first available email domain
    # (typically the oldest one), which is the bug that caused every mailbox
    # to land on the same domain regardless of user choice.
    # We send `domainname` as the canonical name and also pass `domain` for
    # backwards compatibility with other ISPmanager builds.
    await _request(
        "email.edit",
        sok="yes",
        name=name,
        domainname=domain,
        domain=domain,
        passwd=password,
        confirm=password,
    )


async def delete_mailbox(email: str) -> None:
    await _request("email.delete", elid=email)


async def change_password(email: str, new_password: str) -> None:
    await _request(
        "email.edit",
        sok="yes",
        elid=email,
        passwd=new_password,
        confirm=new_password,
    )


async def get_mailbox_info(email: str) -> dict:
    root = await _request("email.edit", elid=email)
    result = {}
    for child in root:
        if child.text:
            result[child.tag] = child.text
    return result


async def list_email_domains() -> list[str]:
    """List domains for which mailboxes can be created.

    Uses the ISPmanager `emaildomain` function (mail-enabled domains),
    NOT `domain` (web/DNS domains). Mailboxes can only be created on
    domains that have the mail service enabled in the panel.
    """
    root = await _request("emaildomain")
    domains: list[str] = []
    for elem in root.findall(".//elem"):
        # Different ISPmanager versions return the domain name under
        # different tags. Try the most common ones in priority order.
        for tag in ("name", "domain", "elid"):
            el = elem.find(tag)
            if el is not None and el.text and el.text.strip():
                domains.append(el.text.strip())
                break
    # Dedup while preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for d in domains:
        key = d.lower()
        if key not in seen:
            seen.add(key)
            unique.append(d)
    return unique


# Backwards-compatible alias.
async def list_domains() -> list[str]:
    return await list_email_domains()


async def set_autoresponder(
    email: str, enabled: bool, subject: str = "", text: str = ""
) -> None:
    params: dict[str, str] = {"sok": "yes", "elid": email}
    if enabled:
        params["vacation"] = "on"
        params["vacation_subj"] = subject
        params["vacation_msg"] = text
    else:
        params["vacation"] = "off"
    await _request("email.edit", **params)


async def set_forward(email: str, forward_to: str, save_local: bool = True) -> None:
    params: dict[str, str] = {
        "sok": "yes",
        "elid": email,
        "fwd": forward_to,
    }
    if not save_local:
        params["fwd_nodel"] = "on"
    await _request("email.edit", **params)
