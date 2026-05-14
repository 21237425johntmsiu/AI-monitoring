"""Centralized configuration for 3PAR SSMC automation."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MEDIA_DIR = BASE_DIR / "media"
MEDIA_DIR.mkdir(exist_ok=True)
LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(exist_ok=True)

# =============================================================================
# Three 3PAR systems — PROD, DR, UAT
# =============================================================================
SYSTEMS = {
    "PROD": {
        "name": "HQSSSCP3PAR01",
        "host": "https://10.252.224.67:8443",
        "model": "HPE_3PAR 8200",
        "system_id": "2FF70002AC02298A",
        "session_file": BASE_DIR / "threepar_session.json",
    },
    "DR": {
        "name": "TWDSSCP3PAR01",
        "host": "https://10.247.64.46:8443",
        "model": "HPE_3PAR 8200",
        "system_id": None,  # Auto-discovered on first fetch
        "session_file": BASE_DIR / "threepar_session_dr.json",
    },
    "UAT": {
        "name": "TWDSSCP3PAR02",
        "host": "https://10.247.64.92:8443",
        "model": "HPE_3PAR 8200",
        "system_id": None,  # Auto-discovered on first fetch
        "session_file": BASE_DIR / "threepar_session_uat.json",
    },
}

# Backwards-compatible defaults (point to PROD for existing monitor)
THREEPAR_HOST = SYSTEMS["PROD"]["host"]
THREEPAR_URL = f"{THREEPAR_HOST}/"
THREEPAR_LOGIN = f"{THREEPAR_HOST}/#/login"
THREEPAR_DASHBOARD = f"{THREEPAR_HOST}/#/dashboard"
THREEPAR_ALERTS = (
    f"{THREEPAR_HOST}/#/activity/r/activity/REST/activityviewservice/"
    f"systems/{SYSTEMS['PROD']['system_id']}/alerts/dccc7c718a2bde7c00c60b91f4f1e8db"
    f"?f_q=activityState%3ANew%20activityState%3ARunning%20activityState%3AFailed%20status%3AWarning"
    f"&f_sort=created%3Adesc"
)

SYSTEM_ID = SYSTEMS["PROD"]["system_id"]
SYSTEM_NAME = SYSTEMS["PROD"]["name"]
ALERT_ID = "dccc7c718a2bde7c00c60b91f4f1e8db"

DEFAULT_USERNAME = os.getenv("THREEPAR_USERNAME", "opropr")
DEFAULT_PASSWORD = os.getenv("THREEPAR_PASSWORD")
if not DEFAULT_PASSWORD:
    raise RuntimeError("THREEPAR_PASSWORD environment variable is not set")

SESSION_FILE = SYSTEMS["PROD"]["session_file"]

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
