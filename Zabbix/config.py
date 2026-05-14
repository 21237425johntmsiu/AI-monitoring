"""Centralized configuration for Zabbix automation."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MEDIA_DIR = BASE_DIR / "media"

ZABBIX_HOST = "https://zabbix001.sscp.mtr.com.hk"
ZABBIX_LOGIN = f"{ZABBIX_HOST}/index.php"
ZABBIX_DASHBOARD = f"{ZABBIX_HOST}/zabbix.php?action=dashboard.view&ddreset=1"

DEFAULT_USERNAME = os.getenv("ZABBIX_USERNAME")
DEFAULT_PASSWORD = os.getenv("ZABBIX_PASSWORD")
if not DEFAULT_USERNAME or not DEFAULT_PASSWORD:
    raise RuntimeError("ZABBIX_USERNAME and ZABBIX_PASSWORD environment variables are not set")

AUTH_COOKIE_FILE = BASE_DIR / "zabbix_auth_cookies.json"
AUTH_EXPIRY_SECONDS = 24 * 3600

THRESHOLDS = {
    "disaster": 1,
    "high": 3,
    "average": 5,
    "warning": 10,
    "problem_hosts_any": True,
}

BROWSER_CONFIG = {
    "headless": True,
    "ignore_https_errors": True,
    "viewport": {"width": 1920, "height": 1080},
}

NAVIGATION_TIMEOUT = 120000
SPA_RENDER_WAIT = 25
AUTH_WAIT = 40
