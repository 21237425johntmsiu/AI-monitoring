"""Centralized configuration for Prometheus monitoring automation."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
REPORTS_DIR = BASE_DIR / "reports"
REPORTS_DIR.mkdir(exist_ok=True)

PROMETHEUS_HOST = "https://prometheus001.sscp.mtr.com.hk"
PROMETHEUS_URL = f"{PROMETHEUS_HOST}/"
PROMETHEUS_API = f"{PROMETHEUS_URL}api/v1/"

PROMETHEUS_USERNAME = os.getenv("PROMETHEUS_USERNAME", "")
PROMETHEUS_PASSWORD = os.getenv("PROMETHEUS_PASSWORD", "")

DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")

DINGTALK_SCRIPT = BASE_DIR / "dingtalk_send.py"

THRESHOLDS = {
    "critical_alerts": 1,
    "warning_alerts": 3,
    "down_targets": 1,
    "scrape_duration_seconds": 30,
}

VERIFY_SSL = False
CONNECT_TIMEOUT = 10
READ_TIMEOUT = 30
