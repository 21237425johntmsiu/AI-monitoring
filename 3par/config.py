"""Centralized configuration for 3PAR SSMC automation."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MEDIA_DIR = BASE_DIR / "media"
MEDIA_DIR.mkdir(exist_ok=True)
LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(exist_ok=True)

THREEPAR_HOST = "https://10.252.224.67:8443"
THREEPAR_URL = f"{THREEPAR_HOST}/"
THREEPAR_LOGIN = f"{THREEPAR_HOST}/#/login"
THREEPAR_DASHBOARD = f"{THREEPAR_HOST}/#/dashboard"
THREEPAR_ALERTS = (
    f"{THREEPAR_HOST}/#/activity/r/activity/REST/activityviewservice/"
    "systems/2FF70002AC02298A/alerts/dccc7c718a2bde7c00c60b91f4f1e8db"
    "?f_q=activityState%3ANew%20activityState%3ARunning%20activityState%3AFailed%20status%3AWarning"
    "&f_sort=created%3Adesc"
)

SYSTEM_ID = "2FF70002AC02298A"
SYSTEM_NAME = "HQSSSCP3PAR01"
ALERT_ID = "dccc7c718a2bde7c00c60b91f4f1e8db"

DEFAULT_USERNAME = os.getenv("THREEPAR_USERNAME", "opropr")
DEFAULT_PASSWORD = os.getenv("THREEPAR_PASSWORD")
if not DEFAULT_PASSWORD:
    raise RuntimeError("THREEPAR_PASSWORD environment variable is not set")

SESSION_FILE = BASE_DIR / "threepar_session.json"

DINGTALK_DIR = BASE_DIR.parent / "dingTalk"
DINGTALK_SCRIPT = DINGTALK_DIR / "dingtalk_send.py"

THRESHOLDS = {
    "total_capacity_pct": 80,
    "ssd_capacity_pct": 80,
    "fc_capacity_pct": 80,
    "unprotected_volumes": 0,
    "rmc_not_configured": True,
    "new_alerts_warning": 10,
    "new_alerts_critical": 50,
}

BROWSER_CONFIG = {
    "headless": True,
    "ignore_https_errors": True,
    "viewport": {"width": 1920, "height": 1080},
}

NAVIGATION_TIMEOUT = 120000
SPA_RENDER_WAIT = 15
AUTH_WAIT = 15
