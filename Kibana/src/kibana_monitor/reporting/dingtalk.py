"""DingTalk webhook sender — unified log path + HTTP dispatch."""

from __future__ import annotations

import datetime
import logging
import os
from typing import Any

import requests

from ..config import DINGTALK_WEBHOOK_URL, LOG_DIR, LOG_FILENAME_FMT

logger = logging.getLogger(__name__)


def _write_send_log(content: str) -> str:
    """Append message content to the hourly log file in LOG_DIR.

    Returns the log file path.
    """
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    hour = datetime.datetime.now().hour
    log_file = LOG_DIR / LOG_FILENAME_FMT.format(hour=hour)
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(content + "\n")
    return str(log_file)


def send_via_webhook(
    content: str,
    at_all: bool = False,
    at_mobiles: list[str] | None = None,
) -> dict[str, Any]:
    """Send a plain-text message to DingTalk webhook.

    Always logs the content to ``LOG_DIR`` first.

    Parameters
    ----------
    content : str
        Plain-text message body.
    at_all : bool
        Whether to @all in the DingTalk group.
    at_mobiles : list[str], optional
        List of mobile numbers to @.

    Returns
    -------
    dict
        DingTalk API response JSON, or a stub if webhook is not configured.
    """
    if not DINGTALK_WEBHOOK_URL:
        _write_send_log(content)
        logger.warning("DINGTALK_WEBHOOK_URL not set — message logged only")
        return {"errcode": 0, "errmsg": "ok (logged only)"}

    payload: dict[str, Any] = {"msgtype": "text", "text": {"content": content}}
    if at_all:
        payload["at"] = {"isAtAll": True}
    elif at_mobiles:
        payload["at"] = {"atMobiles": at_mobiles}

    try:
        resp = requests.post(DINGTALK_WEBHOOK_URL, json=payload, timeout=30)
        resp.raise_for_status()
        return resp.json()
    except Exception as exc:
        logger.error("DingTalk webhook POST failed: %s", exc)
        return {"errcode": -1, "errmsg": str(exc)}


def send_via_webhook_markdown(
    title: str,
    text: str,
    at_all: bool = False,
    at_mobiles: list[str] | None = None,
) -> dict[str, Any]:
    """Send a markdown message to DingTalk webhook.

    Always logs the content to ``LOG_DIR`` first.

    Parameters
    ----------
    title : str
        Message title (shown in notification preview).
    text : str
        Markdown-formatted message body.
    at_all : bool
        Whether to @all.
    at_mobiles : list[str], optional
        Mobile numbers to @.

    Returns
    -------
    dict
        DingTalk API response JSON, or a stub if webhook is not configured.
    """
    if not DINGTALK_WEBHOOK_URL:
        _write_send_log(text)
        logger.warning("DINGTALK_WEBHOOK_URL not set — message logged only")
        return {"errcode": 0, "errmsg": "ok (logged only)"}

    payload: dict[str, Any] = {
        "msgtype": "markdown",
        "markdown": {"title": title, "text": text},
    }
    if at_all:
        payload["at"] = {"isAtAll": True}
    elif at_mobiles:
        payload["at"] = {"atMobiles": at_mobiles}

    try:
        resp = requests.post(DINGTALK_WEBHOOK_URL, json=payload, timeout=30)
        resp.raise_for_status()
        return resp.json()
    except Exception as exc:
        logger.error("DingTalk webhook POST failed: %s", exc)
        return {"errcode": -1, "errmsg": str(exc)}
