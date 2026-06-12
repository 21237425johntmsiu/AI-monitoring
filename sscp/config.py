"""Centralized configuration for SSCP automation."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MEDIA_DIR = BASE_DIR / "media"
LOG_DIR = BASE_DIR / "logs"

SSCP_HOST = "https://boss001.sscp.mtr.com.hk"
SSCP_LOGIN = f"{SSCP_HOST}/"
SSCP_DASHBOARD = f"{SSCP_HOST}/#/BusinessDaySwitchQuery?groupName=&jobName=&jobState=&pageSize=10&pageNum=1&orderMap=%5Bobject%20Object%5D&tranCode=115000"

DEFAULT_USERNAME = os.getenv("SSCP_USERNAME")
DEFAULT_PASSWORD = os.getenv("SSCP_PASSWORD")
if not DEFAULT_USERNAME or not DEFAULT_PASSWORD:
    raise RuntimeError("SSCP_USERNAME and SSCP_PASSWORD environment variables are not set")

AUTH_COOKIE_FILE = BASE_DIR / "sscp_auth_cookies.json"
AUTH_EXPIRY_SECONDS = 24 * 3600

BROWSER_CONFIG = {
    "headless": True,
    "ignore_https_errors": True,
    "viewport": {"width": 1920, "height": 1080},
}

NAVIGATION_TIMEOUT = 120000
SPA_RENDER_WAIT = 30  # SPA pages need extra render time
AUTH_WAIT = 40
