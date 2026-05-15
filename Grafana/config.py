"""Centralized configuration for Grafana monitoring automation."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MEDIA_DIR = BASE_DIR / "media"
LOG_DIR = BASE_DIR / "logs"
PROMPTS_DIR = BASE_DIR / "prompts"
COOKIE_FILE = BASE_DIR / "grafana_auth_cookies.json"

MEDIA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

# ── Grafana ─────────────────────────────────────────────────────────────
GRAFANA_HOST = "https://grafana001.sscp.mtr.com.hk"
GRAFANA_LOGIN = f"{GRAFANA_HOST}/login"

# Dashboard configuration — Kubernetes Compute Resources / Namespace (Pods)
DASHBOARD_URL = (
    f"{GRAFANA_HOST}/d/85a562078cdf77779eaa1add43ccec1e/"
    f"kubernetes-compute-resources-namespace-pods"
    f"?orgId=1&refresh=10s&from=now-24h&to=now"
)

# Individual chart capture definitions — scroll positions for the .view container
# Panel layout (verified on Grafana v6.4.2):
#   scroll=0:     CPU Usage (top=156), CPU Quota (top=476)
#   scroll=300:   Memory Usage (w/o cache) (top=496), Memory Quota (top=816)
#   scroll=1500:  Receive Bandwidth (top=256), Transmit Bandwidth (top=576)
#   scroll=2500:  Rate of Received Packets Dropped (top=536), Rate of Transmitted Packets Dropped (top=856)
CAPTURES = [
    {"name": "CPU Usage", "scroll_top": 0},
    {"name": "Memory Usage", "scroll_top": 300},
    {"name": "Receive Bandwidth & Transmit Bandwidth", "scroll_top": 1500},
    {"name": "Rate of Received Packets Dropped & Rate of Transmitted Packets Dropped", "scroll_top": 2500},
]

# ── Credentials ─────────────────────────────────────────────────────────
USERNAME = os.getenv("GRAFANA_USERNAME", "aliops4")
PASSWORD = os.getenv("GRAFANA_PASSWORD")
if not PASSWORD:
    raise RuntimeError("GRAFANA_PASSWORD environment variable is not set")

# ── Auth ────────────────────────────────────────────────────────────────
AUTH_EXPIRY_SECONDS = 24 * 3600  # 24 hours

# ── Alert thresholds ────────────────────────────────────────────────────
THRESHOLDS = {
    "capture_error_any": True,  # Any chart capture failure → SYSTEM_ERROR
}

# ── Browser ─────────────────────────────────────────────────────────────
BROWSER_CONFIG = {
    "headless": True,
    "ignore_https_errors": True,
    "viewport": {"width": 1920, "height": 1080},
}
NAVIGATION_TIMEOUT = 120_000  # ms
SPA_RENDER_WAIT = 15          # seconds for dashboard to settle
AUTH_WAIT = 10                # seconds to wait after login

# ── DingTalk ────────────────────────────────────────────────────────────
DINGTALK_WEBHOOK_URL = os.getenv("DINGTALK_WEBHOOK_URL", "")

# ── Logging ─────────────────────────────────────────────────────────────
LOG_FILENAME_FMT = "ding_send_{hour:02d}.txt"
