"""DingTalk Message Sender Module for Zabbix.

Sends hardcoded short format messages to DingTalk webhook.
Also saves full message to /log/ding_send_{MM}_{DD}_{HH}.txt.
"""

import os
import datetime
import requests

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


def send_via_webhook(content, at_all=False, at_mobiles=None):
    """Send plain-text message to DingTalk webhook + save to log."""
    _write_log(content)
    if not WEBHOOK_URL:
        print("[dingtalk_sender] WARNING: DINGTALK_WEBHOOK_URL not set")
        return {"errcode": 0, "errmsg": "ok (logged only, no webhook)"}

    payload = {
        "msgtype": "text",
        "text": {"content": content},
    }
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
        return {"errcode": 0, "errmsg": "ok (logged only, no webhook)"}

    payload = {
        "msgtype": "markdown",
        "markdown": {"title": title, "text": text},
    }
    if at_all:
        payload["at"] = {"isAtAll": True}
    elif at_mobiles:
        payload["at"] = {"atMobiles": at_mobiles}
    resp = requests.post(WEBHOOK_URL, json=payload)
    return resp.json()


def send_alert_with_analysis(alert_title, file_path):
    content = f"🚨 {alert_title}"
    if os.path.exists(file_path):
        with open(file_path, "r", encoding="utf-8") as f:
            content += f"\n\n{f.read()[:5000]}"
    return send_via_webhook(content)


def upload_txt_via_webhook(file_path):
    content = f"📄 {os.path.basename(file_path)}"
    if os.path.exists(file_path):
        with open(file_path, "r", encoding="utf-8") as f:
            content += f"\n\n{f.read()[:5000]}"
    return send_via_webhook(content)


def send_message(content, method="webhook", title=None, at_all=False, at_mobiles=None):
    if title:
        return send_via_webhook_markdown(title, content, at_all, at_mobiles)
    return send_via_webhook(content, at_all, at_mobiles)


def send_zabbix_alert(alert_title, file_path=None, screenshot_path=None, analysis_result=None):
    alert_msg = f"🚨 {alert_title}"
    if analysis_result:
        alert_msg += f"\n\nSeverity: {analysis_result.get('severity', 'UNKNOWN')}"
    return send_via_webhook(alert_msg)


def send_detailed_report(report_data):
    severity = report_data.get("severity", "UNKNOWN")
    msg_lines = [
        f"Zabbix Report - {report_data.get('datetime', 'Unknown')}",
        f"Severity: {severity}",
    ]
    return send_via_webhook("\n".join(msg_lines))
