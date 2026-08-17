"""CPP Payment Analysis - centralised configuration."""

import os, json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)


def _env_or_file(key, default=""):
    """Load from env first, then /root/.hermes/.env."""
    val = os.getenv(key)
    if val:
        return val
    env_file = "/root/.hermes/.env"
    if os.path.exists(env_file):
        with open(env_file) as f:
            for line in f:
                line = line.strip()
                if line.startswith(key + "="):
                    return line.split('=', 1)[1].strip().strip('"').strip("'")
    return default


# -- Kibana / Elasticsearch --
KIBANA_HOST = "https://kibana001.sscp.mtr.com.hk"
KIBANA_PROXY = f"{KIBANA_HOST}/api/console/proxy"
KIBANA_USERNAME = _env_or_file("KIBANA_USERNAME", "aliops1")
KIBANA_PASSWORD = _env_or_file("KIBANA_PASSWORD", "Kibana001")
TOKEN_FILE = os.getenv("KIBANA_TOKEN_FILE",
    str(BASE_DIR.parent / "Kibana" / "kibana_auth_tokens.json"),
)
ES_INDEX = "filebeat-7.2.1-*"
DEFAULT_TIME_FROM = "now-24h"
DEFAULT_TIME_TO = "now"

# -- DashScope / LLM --
DASHSCOPE_API_KEY = _env_or_file("DASHSCOPE_API_KEY")
DASHSCOPE_BASE_URL = _env_or_file(
    "DASHSCOPE_BASE_URL",
    "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
)
LLM_MODEL = os.getenv("CPP_LLM_MODEL", "qwen-plus")
LLM_TIMEOUT = 120

# -- DingTalk --
DINGTALK_WEBHOOK_URL = _env_or_file("DINGTALK_WEBHOOK_URL")

# -- Logging --
LOG_RETENTION_DAYS = 7

# -- Thresholds --
THRESHOLDS = {
    "error_12005124_warn": 100,
    "error_12005124_crit": 500,
    "error_00000901_warn": 10,
    "error_00000901_crit": 50,
    "compensate_warn": 200,
    "compensate_crit": 1000,
    "payment_err_warn": 500,
    "payment_err_crit": 2000,
    "pending_ratio_warn": 0.02,
    "pending_ratio_crit": 0.05,
}
