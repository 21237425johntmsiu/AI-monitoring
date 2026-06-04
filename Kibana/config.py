"""Centralized configuration for Kibana automation."""

import os
from pathlib import Path

# ── Paths ──────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent
MEDIA_DIR = BASE_DIR / "media"
LOG_DIR = BASE_DIR / "logs"
PROMPTS_DIR = BASE_DIR / "prompts"
TOKEN_FILE = BASE_DIR / "kibana_auth_tokens.json"

MEDIA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

# ── Kibana ─────────────────────────────────────────────────────────────
KIBANA_HOST = "https://kibana001.sscp.mtr.com.hk"
KIBANA_LOGIN = f"{KIBANA_HOST}/login.php"

# Dashboard configurations
# Time range: last 1 day, aligned to midnight
TIME_RANGE_SUFFIX = "?_g=(refreshInterval:(pause:!t,value:0),time:(from:now-1d%2Fd,to:now))"

DASHBOARDS = {
    "sscp_job_monitoring": {
        "id": "d8540070-3248-11eb-8c35-f79b32ad9029",
        "url": f"{KIBANA_HOST}/app/kibana#/dashboard/d8540070-3248-11eb-8c35-f79b32ad9029{TIME_RANGE_SUFFIX}",
        "name": "SSCP Scheduled Job Monitoring",
        "report_title": "SSCP Scheduled Job Monitor Report",
        "render_wait": 300,
        "analysis_type": "scheduled_job",
    },
    "sscp_dashboard": {
        "id": "357c0e30-f8d0-11ea-8778-5f227723dc55",
        "url": f"{KIBANA_HOST}/app/kibana#/dashboard/357c0e30-f8d0-11ea-8778-5f227723dc55{TIME_RANGE_SUFFIX}",
        "name": "SSCP Dashboard",
        "report_title": "SSCP Dashboard Report",
        "render_wait": 300,
        "analysis_type": "app_dashboard",
    },
}

# ── Credentials ────────────────────────────────────────────────────────
USERNAME = os.getenv("KIBANA_USERNAME", "aliops1")
PASSWORD = os.getenv("KIBANA_PASSWORD", "Kibana001")

# ── Alert thresholds ───────────────────────────────────────────────────
THRESHOLDS = {
    "failed_jobs": 50,
    "timeout_jobs": 5,
    "not_execute_on_time": 0,
    "success_count_drop": 1000,
}

# ── Browser ────────────────────────────────────────────────────────────
BROWSER_ARGS = [
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--no-first-run",
    "--no-zygote",
]
BROWSER_CONFIG = {
    "headless": True,
    "ignore_https_errors": True,
    "viewport": {"width": 1920, "height": 1080},
}
NAVIGATION_TIMEOUT = 120_000  # ms
SPA_RENDER_WAIT = 25          # seconds for login page
AUTH_WAIT = 40                # seconds to wait for auth to settle

# ── DingTalk ───────────────────────────────────────────────────────────
DINGTALK_WEBHOOK_URL = os.getenv("DINGTALK_WEBHOOK_URL", "")

# ── Logging ────────────────────────────────────────────────────────────
# Log filename: ding_send_{HH}.txt (hourly rotation)
LOG_FILENAME_FMT = "ding_send_{hour:02d}.txt"
MEDIA_RETENTION_DAYS = 1  # delete screenshots/analysis older than this
