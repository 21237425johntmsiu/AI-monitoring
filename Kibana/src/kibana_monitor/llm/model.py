"""ChatOpenAI wrapper configured for DashScope (qwen3.5-flash)."""

import os
import re
from langchain_openai import ChatOpenAI

from ..config import DASHSCOPE_BASE_URL, LLM_MODEL, LLM_TIMEOUT


def _load_dashscope_api_key() -> str:
    """Load DASHSCOPE2_API_KEY from env or ~/.bashrc."""
    key = os.getenv("DASHSCOPE2_API_KEY")
    if key:
        return key

    bashrc = os.path.expanduser("~/.bashrc")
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
        "DASHSCOPE2_API_KEY not found in environment or ~/.bashrc"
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
