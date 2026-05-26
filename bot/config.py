import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_PROJECT_ROOT / ".env")


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "y"}


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass
class Config:
    bot_token: str = ""
    admin_ids: list[int] = field(default_factory=list)
    isp_url: str = ""
    isp_user: str = ""
    isp_password: str = ""
    isp_ssl_verify: bool = True
    isp_timeout: int = 30
    mail_server: str = ""
    imap_port: int = 993
    imap_ssl_verify: bool = True
    imap_timeout: int = 15
    domains: list[str] = field(default_factory=list)
    check_interval: int = 300

    @classmethod
    def from_env(cls) -> "Config":
        admin_ids_raw = os.getenv("ADMIN_IDS", "")
        admin_ids = [int(x.strip()) for x in admin_ids_raw.split(",") if x.strip()]

        domains_raw = os.getenv("DOMAINS", "")
        domains = [x.strip() for x in domains_raw.split(",") if x.strip()]

        return cls(
            bot_token=os.getenv("BOT_TOKEN", ""),
            admin_ids=admin_ids,
            isp_url=os.getenv("ISP_URL", "").rstrip("/"),
            isp_user=os.getenv("ISP_USER", ""),
            isp_password=os.getenv("ISP_PASSWORD", ""),
            isp_ssl_verify=_bool_env("ISP_SSL_VERIFY", True),
            isp_timeout=_int_env("ISP_TIMEOUT", 30),
            mail_server=os.getenv("MAIL_SERVER", ""),
            imap_port=_int_env("IMAP_PORT", 993),
            imap_ssl_verify=_bool_env("IMAP_SSL_VERIFY", True),
            imap_timeout=_int_env("IMAP_TIMEOUT", 15),
            domains=domains,
            check_interval=_int_env("CHECK_INTERVAL", 300),
        )


config = Config.from_env()
