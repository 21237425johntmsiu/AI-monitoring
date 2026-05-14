"""DingTalk webhook sender for Kibana alerts.

Sends messages to DingTalk webhook + saves to /log/ding_send_{MM}_{DD}_{HH}.txt.
"""

import os
import requests

LOG_DIR = "/log"
WEBHOOK_URL = os.getenv("DINGTALK_WEBHOOK_URL", "")


def _write_log(content):
    """Save message to /log/ding_send_{MM}_{DD}_{HH}.txt"""
    os.makedirs(LOG_DIR, exist_ok=True)
    import datetime
    now = datetime.datetime.now()
    filename = f"ding_send_{now.strftime('%m_%d_%H')}.txt"
    filepath = os.path.join(LOG_DIR, filename)
    with open(filepath, "a", encoding="utf-8") as f:
        f.write(content + "\n")


def send_via_webhook(content, at_all=False, at_mobiles=None):
    """Send plain-text message to DingTalk webhook + save to log."""
    _write_log(content)
    if not WEBHOOK_URL:
        print("[dingtalk_sender] WARNING: DINGTALK_WEBHOOK_URL not set")
        return {"errcode": 0, "errmsg": "ok (logged only)"}

    payload = {"msgtype": "text", "text": {"content": content}}
    if at_all:
        payload["at"] = {"isAtAll": True}
    elif at_mobiles:
        payload["at"] = {"atMobiles": at_mobiles}
    resp = requests.post(WEBHOOK_URL, json=payload)
    return resp.json()


def send_via_webhook_markdown(title, text, at_all=False, at_mobiles=None):
    """Send markdown message to DingTalk webhook + save to log."""
    _write_log(text)
    if not WEBHOOK_URL:
        return {"errcode": 0, "errmsg": "ok (logged only)"}

    payload = {"msgtype": "markdown", "markdown": {"title": title, "text": text}}
    if at_all:
        payload["at"] = {"isAtAll": True}
    elif at_mobiles:
        payload["at"] = {"atMobiles": at_mobiles}
    resp = requests.post(WEBHOOK_URL, json=payload)
    return resp.json()
