#!/usr/bin/env python3
"""Send DingTalk alerts via webhook or OAuth API.

Sends hardcoded short format messages to DingTalk webhook.
Also saves full message to /log/ding_send_{MM}_{DD}_{HH}.txt.
"""

import datetime
import os

try:
    import requests
except ImportError:
    requests = None

LOG_DIR = "/log"
WEBHOOK_URL = os.getenv("DINGTALK_WEBHOOK_URL", "")


def _write_log(content):
    """Save message to /log/ding_send_{MM}_{DD}_{HH}.txt"""
    os.makedirs(LOG_DIR, exist_ok=True)
    now = datetime.datetime.now()
    filename = f"ding_send_{now.strftime('%m_%d_%H')}.txt"
    filepath = os.path.join(LOG_DIR, filename)
    with open(filepath, "a", encoding="utf-8") as f:
        f.write(content + "\n")


def send_via_webhook(message, at_all=False, at_mobiles=None):
    """Send message to DingTalk webhook + save to log."""
    _write_log(message)
    if not WEBHOOK_URL or not requests:
        print("[dingtalk_send] WARNING: webhook URL not set or requests unavailable")
        return {"errcode": 0, "errmsg": "ok (logged only)"}

    payload = {"msgtype": "text", "text": {"content": message}}
    if at_all:
        payload["at"] = {"isAtAll": True}
    elif at_mobiles:
        payload["at"] = {"atMobiles": at_mobiles}

    resp = requests.post(WEBHOOK_URL, json=payload, headers={"Content-Type": "application/json"})
    return resp.json()


def send_via_webhook_markdown(title, text, at_all=False, at_mobiles=None):
    """Send markdown message to DingTalk webhook + save to log."""
    _write_log(text)
    if not WEBHOOK_URL or not requests:
        return {"errcode": 0, "errmsg": "ok (logged only)"}

    payload = {"msgtype": "markdown", "markdown": {"title": title, "text": text}}
    if at_all:
        payload["at"] = {"isAtAll": True}
    elif at_mobiles:
        payload["at"] = {"atMobiles": at_mobiles}

    resp = requests.post(WEBHOOK_URL, json=payload, headers={"Content-Type": "application/json"})
    return resp.json()


def get_oauth_token():
    """Disabled - logging mode only."""
    raise NotImplementedError("OAuth disabled in logging mode")


def upload_file_to_dingtalk(token, file_path):
    """Disabled - logging mode only."""
    return None


def send_via_robot_api(token, content, at_mobiles=None):
    """Disabled - logging mode only."""
    raise NotImplementedError("OAuth API disabled in logging mode")


def send_file_via_robot_api(token, media_id, file_name):
    """Disabled - logging mode only."""
    return {"errcode": 0, "errmsg": "ok"}


def send_alert_with_oauth(alert_title, file_path, at_mobiles=None):
    """Disabled - logging mode only."""
    return _write_log(alert_title)


def send_dingtalk_alert(message, at_mobiles=None):
    """Single entry point for monitoring scripts."""
    _write_log(message)
    if not WEBHOOK_URL or not requests:
        return {"errcode": 0, "errmsg": "ok (logged only)"}
    return send_via_webhook(message, at_all=False, at_mobiles=at_mobiles)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Send DingTalk alerts")
    parser.add_argument("--message", required=True, help="Alert message to send")
    parser.add_argument("--title", default="Monitoring Alert", help="Alert title")
    args = parser.parse_args()
    send_via_webhook(args.message)
