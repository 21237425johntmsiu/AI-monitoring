"""Shared DashScope configuration for all monitoring projects.

Loads API key and endpoint from /root/.hermes/.env, environment variables, or ~/.bashrc.
Provides a factory function to create OpenAI-compatible clients.
"""

import os
import re
from openai import OpenAI


def _load_from_hermes_env(key: str, default: str = "") -> str:
    """Load environment variable from /root/.hermes/.env file."""
    env_file = "/root/.hermes/.env"
    if os.path.exists(env_file):
        with open(env_file) as f:
            for line in f:
                if line.startswith(f"{key}="):
                    return line.split("=", 1)[1].strip()
    return os.getenv(key, default)


def _load_from_bashrc(key: str) -> str | None:
    """Load environment variable from ~/.bashrc."""
    bashrc = os.path.expanduser("~/.bashrc")
    if os.path.exists(bashrc):
        with open(bashrc, "r") as f:
            for line in f:
                m = re.search(rf'export\s+{key}=["\']?([^"\'\s]+)["\']?', line)
                if m:
                    return m.group(1)
    return None


def load_dashscope_api_key() -> str:
    """Load DASHSCOPE_API_KEY from multiple sources.
    
    Priority order:
    1. /root/.hermes/.env -> DASHSCOPE_API_KEY
    2. Environment variable DASHSCOPE_API_KEY
    3. ~/.bashrc -> DASHSCOPE_API_KEY
    4. Fallback to DASHSCOPE2_API_KEY (international endpoint)
    
    Returns:
        API key string
        
    Raises:
        ValueError: If no API key found in any source
    """
    # 1. Try /root/.hermes/.env
    key = _load_from_hermes_env("DASHSCOPE_API_KEY")
    if key:
        return key
    
    # 2. Try environment
    key = os.getenv("DASHSCOPE_API_KEY")
    if key:
        return key
    
    # 3. Try ~/.bashrc
    key = _load_from_bashrc("DASHSCOPE_API_KEY")
    if key:
        return key
    
    # 4. Fall back to DASHSCOPE2_API_KEY (international endpoint)
    key = _load_from_hermes_env("DASHSCOPE2_API_KEY")
    if key:
        return key
    key = os.getenv("DASHSCOPE2_API_KEY")
    if key:
        return key
    key = _load_from_bashrc("DASHSCOPE2_API_KEY")
    if key:
        return key
    
    raise ValueError(
        "DASHSCOPE_API_KEY not found in /root/.hermes/.env, environment, or ~/.bashrc"
    )


def load_dashscope_base_url() -> str:
    """Load DASHSCOPE_BASE_URL from multiple sources.
    
    Priority order:
    1. /root/.hermes/.env -> DASHSCOPE_BASE_URL
    2. Environment variable DASHSCOPE_BASE_URL
    3. ~/.bashrc -> DASHSCOPE_Base_Url (note: different case)
    4. Default to international endpoint
    
    Returns:
        Base URL string
    """
    # 1. Try /root/.hermes/.env
    url = _load_from_hermes_env("DASHSCOPE_BASE_URL")
    if url:
        return url
    
    # 2. Try environment
    url = os.getenv("DASHSCOPE_BASE_URL")
    if url:
        return url
    
    # 3. Try ~/.bashrc (note: DASHSCOPE_Base_Url with different case)
    url = _load_from_bashrc("DASHSCOPE_Base_Url")
    if url:
        return url
    
    # 4. Default to international endpoint
    return "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"


def get_dashscope_client() -> OpenAI:
    """Create OpenAI-compatible client for DashScope.
    
    Loads API key and base URL from configuration sources.
    
    Returns:
        OpenAI client instance
        
    Raises:
        ValueError: If API key not found
    """
    api_key = load_dashscope_api_key()
    base_url = load_dashscope_base_url()
    
    return OpenAI(
        api_key=api_key,
        base_url=base_url,
    )


# Convenience constants (loaded once at import time)
try:
    DASHSCOPE_API_KEY = load_dashscope_api_key()
    DASHSCOPE_BASE_URL = load_dashscope_base_url()
except ValueError:
    DASHSCOPE_API_KEY = ""
    DASHSCOPE_BASE_URL = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"

# Default vision model (works on cn-hongkong MaaS)
DASHSCOPE_VISION_MODEL = "qwen-vl-plus"
