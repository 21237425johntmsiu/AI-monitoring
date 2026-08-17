"""Elasticsearch query client via Kibana proxy API."""

import json
import logging
import subprocess
from typing import Any

from config import (
    ES_INDEX,
    KIBANA_PASSWORD,
    KIBANA_PROXY,
    KIBANA_USERNAME,
    TOKEN_FILE,
)

logger = logging.getLogger(__name__)


def _load_cookie() -> str:
    """Load Kibana session cookie from token file."""
    import os
    if not os.path.exists(TOKEN_FILE):
        raise FileNotFoundError(f"Token file not found: {TOKEN_FILE}")
    with open(TOKEN_FILE) as f:
        data = json.load(f)
    cookies = data.get("cookies", [])
    for c in cookies:
        if c.get("name") == "sid":
            return f"sid={c['value']}"
    raise ValueError("No 'sid' cookie found in token file")


def es_query(
    query_body: dict[str, Any],
    index: str | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
    """Send an Elasticsearch query through the Kibana proxy.

    Parameters
    ----------
    query_body : dict
        The ES query DSL body.
    index : str, optional
        Index pattern. Defaults to ``config.ES_INDEX``.
    timeout : int
        curl timeout in seconds.

    Returns
    -------
    dict
        Parsed Elasticsearch JSON response.
    """
    idx = index or ES_INDEX
    cookie = _load_cookie()
    url = f"{KIBANA_PROXY}?path={idx}/_search&method=POST"

    cmd = [
        "curl", "-sk", "-b", cookie,
        "-H", "kbn-xsrf: true",
        "-H", "Content-Type: application/json",
        url,
        "-d", json.dumps(query_body),
    ]

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout
        )
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        logger.error("ES query timed out after %ds", timeout)
        return {"error": f"timeout after {timeout}s", "hits": {"total": {"value": 0}}}
    except json.JSONDecodeError:
        logger.error("ES query returned invalid JSON")
        return {"error": "invalid JSON", "hits": {"total": {"value": 0}}}


def count_query(
    query_body: dict[str, Any],
    index: str | None = None,
) -> int:
    """Return only the total hit count for a query."""
    body = dict(query_body)
    body["size"] = 0
    body.pop("aggs", None)
    r = es_query(body, index=index)
    total = r.get("hits", {}).get("total", {})
    if isinstance(total, dict):
        return total.get("value", 0)
    return int(total)


def agg_query(
    query_body: dict[str, Any],
    index: str | None = None,
) -> dict[str, Any]:
    """Run a query with aggregations and return the full response."""
    body = dict(query_body)
    body["size"] = 0
    return es_query(body, index=index)
