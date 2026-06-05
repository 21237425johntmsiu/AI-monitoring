"""Centralized settings - env vars, paths, browser config."""

import os
from pathlib import Path

# -- Paths --
BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
MEDIA_DIR = BASE_DIR / "media"
LOG_DIR = BASE_DIR / "logs"
MEMORY_DIR = BASE_DIR / "memory"
CHAT_HISTORY_DIR = MEMORY_DIR / "chat_history"
TRENDS_DIR = MEMORY_DIR / "trends"
TOKEN_FILE = BASE_DIR / "kibana_auth_tokens.json"

MEDIA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)
MEMORY_DIR.mkdir(parents=True, exist_ok=True)
CHAT_HISTORY_DIR.mkdir(parents=True, exist_ok=True)
TRENDS_DIR.mkdir(parents=True, exist_ok=True)

# -- Kibana --
KIBANA_HOST = "https://kibana001.sscp.mtr.com.hk"
KIBANA_LOGIN = f"{KIBANA_HOST}/login.php"
TIME_RANGE_SUFFIX = "?_g=(refreshInterval:(pause:!t,value:0),time:(from:now-1d%2Fd,to:now))"

# -- Credentials --
USERNAME = os.getenv("KIBANA_USERNAME", "aliops1")
PASSWORD = os.getenv("KIBANA_PASSWORD", "Kibana001")

# -- Browser --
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
NAVIGATION_TIMEOUT = 120_000
SPA_RENDER_WAIT = 25
AUTH_WAIT = 40

# -- DingTalk --
DINGTALK_WEBHOOK_URL = os.getenv("DINGTALK_WEBHOOK_URL", "")

# -- Logging --
LOG_FILENAME_FMT = "ding_send_{hour:02d}.txt"
MEDIA_RETENTION_DAYS = 1

# -- LLM / DashScope --
# Load from /root/.hermes/.env or environment
def _load_from_hermes_env(key: str, default: str = "") -> str:
    """Load env var from /root/.hermes/.env file."""
    env_file = "/root/.hermes/.env"
    if os.path.exists(env_file):
        with open(env_file) as f:
            for line in f:
                if line.startswith(f"{key}="):
                    return line.split("=", 1)[1].strip()
    return os.getenv(key, default)

DASHSCOPE_BASE_URL = _load_from_hermes_env(
    "DASHSCOPE_BASE_URL",
    "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
)
LLM_MODEL = "qwen-vl-plus"
LLM_TIMEOUT = 170

# -- Chat Memory --
MEMORY_WINDOW_SIZE = 7
