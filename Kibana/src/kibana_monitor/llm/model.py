"""ChatOpenAI wrapper configured for DashScope (qwen3.5-flash)."""

import os
import re
from langchain_openai import ChatOpenAI

from ..config import DASHSCOPE_BASE_URL, LLM_MODEL, LLM_TIMEOUT


def _load_dashscope_api_key() -> str:
    """Load DASHSCOPE_API_KEY from /root/.hermes/.env, env, or ~/.bashrc."""
    # 1. Try /root/.hermes/.env
    env_file = "/root/.hermes/.env"
    if os.path.exists(env_file):
        with open(env_file) as f:
            for line in f:
                if line.startswith("DASHSCOPE_API_KEY="):
                    key = line.split("=", 1)[1].strip()
                    if key:
                        return key
    
    # 2. Try environment
    key = os.getenv("DASHSCOPE_API_KEY")
    if key:
        return key
    
    # 3. Try ~/.bashrc
    bashrc = os.path.expanduser("~/.bashrc")
    if os.path.exists(bashrc):
        with open(bashrc, "r") as f:
            for line in f:
                m = re.search(
                    r"""export\s+DASHSCOPE_API_KEY=["']?([^"'\s]+)["']?""",
                    line,
                )
                if m:
                    return m.group(1)
    
    # 4. Fall back to DASHSCOPE2_API_KEY (international endpoint)
    key2 = os.getenv("DASHSCOPE2_API_KEY")
    if key2:
        return key2
    
    if os.path.exists(bashrc):
        with open(bashrc, "r") as f:
            for line in f:
                m = re.search(
                    r"""export\s+DASHSCOPE2_API_KEY=["']?([^"'\s]+)["']?""",
                    line,
                )
                if m:
                    return m.group(1)

    raise ValueError(
        "DASHSCOPE_API_KEY not found in /root/.hermes/.env, environment, or ~/.bashrc"
    )


def get_chat_model(
    model: str | None = None,
    temperature: float = 0.0,
    timeout: int | None = None,
) -> ChatOpenAI:
    """Return a ChatOpenAI instance pointed at DashScope international endpoint."""
    return ChatOpenAI(
        model=model or LLM_MODEL,
        openai_api_key=_load_dashscope_api_key(),
        openai_api_base=DASHSCOPE_BASE_URL,
        temperature=temperature,
        request_timeout=timeout or LLM_TIMEOUT,
    )
