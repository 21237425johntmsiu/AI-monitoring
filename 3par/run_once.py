#!/usr/bin/env python3
"""
3PAR SSMC Monitor + DingTalk Alert - Run Once

Quick single execution: capture, analyze, send report, exit.
"""

import asyncio
import json
import datetime
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from threepar_monitor import capture_all
from dingtalk_sender import send_via_webhook
from config import SYSTEM_NAME, MEDIA_DIR


def build_report(capture_result):
    """Build formatted report dict from capture results."""
    dashboard = capture_result.get("dashboard", {})
    alerts = capture_result.get("alerts", {})

    severities = []
    for section in [dashboard, alerts]:
        sev = section.get("severity", "UNKNOWN")
        if sev != "UNKNOWN":
            severities.append(sev)

    severity_order = {"NORMAL": 0, "WARNING": 1, "CRITICAL": 2, "SYSTEM_ERROR": 3}
    overall_severity = max(severities, key=lambda s: severity_order.get(s, 0)) if severities else "UNKNOWN"

    abnormality_messages = []
    if dashboard.get("abnormality_messages"):
        abnormality_messages.extend([f"[Dashboard] {m}" for m in dashboard["abnormality_messages"]])
    if alerts.get("abnormality_messages"):
        abnormality_messages.extend([f"[Alerts] {m}" for m in alerts["abnormality_messages"]])

    metrics = {}
    if dashboard.get("values"):
        dv = dashboard["values"]
        metrics["total_capacity_pct"] = dv.get("total_capacity_pct", "N/A")
        metrics["ssd_capacity_pct"] = dv.get("ssd_capacity_pct", "N/A")
        metrics["fc_capacity_pct"] = dv.get("fc_capacity_pct", "N/A")
        metrics["unprotected_volumes"] = dv.get("unprotected_volumes", "N/A")
        metrics["rmc_configured"] = dv.get("rmc_configured", "N/A")
        metrics["compaction_ratio"] = dv.get("compaction_ratio", "N/A")

    if alerts.get("values"):
        av = alerts["values"]
        metrics["total_alerts"] = av.get("total_alerts", "N/A")
        metrics["sqlite_db_errors"] = av.get("sqlite_db_errors", "N/A")

    report = {
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
        "system_name": SYSTEM_NAME,
        "severity": overall_severity,
        "metrics": metrics,
        "abnormality_messages": abnormality_messages,
        "dashboard_screenshot": dashboard.get("screenshot_path", ""),
        "alerts_screenshot": alerts.get("screenshot_path", ""),
    }

    ai_notes = []
    if dashboard.get("ai_notes"):
        ai_notes.append(f"Dashboard AI: {dashboard['ai_notes']}")
    if alerts.get("ai_notes"):
        ai_notes.append(f"Alerts AI: {alerts['ai_notes']}")
    if ai_notes:
        report["ai_notes"] = "\n".join(ai_notes)

    return report


def send_dingtalk(report):
    """Send report to DingTalk with hardcoded short format."""
    severity = report.get("severity", "UNKNOWN")
    message_content = f"[06:00] Check 3PAR Status — Severity: {severity}"

    result = send_via_webhook(message_content, at_all=False)
    print(f"Log saved: {message_content}")
    print(f"Response: {json.dumps(result, ensure_ascii=False)}")

    return result


def save_ai_responses(report):
    """Save AI analysis responses to project logs/ directory."""
    log_dir = Path(__file__).parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    now = datetime.datetime.now()
    log_file = log_dir / f"3par_ai_analysis_{now:%Y%m%d_%H%M%S}.txt"

    lines = [
        "=" * 60,
        "3PAR SSMC Monitor",
        f"Time: {report.get('timestamp', 'N/A')}",
        f"System: {report.get('system_name', 'N/A')}",
        f"Severity: {report.get('severity', 'UNKNOWN')}",
        "=" * 60,
    ]

    # AI notes
    ai_notes = report.get("ai_notes", "")
    if ai_notes:
        lines.append(f"\nAI Analysis:\n{ai_notes}\n")
    else:
        lines.append("\nAI Analysis: No AI notes generated.\n")

    # Metrics
    metrics = report.get("metrics", {})
    if metrics:
        lines.append("\nKey Metrics:")
        for k, v in metrics.items():
            lines.append(f"  {k}: {v}")
        lines.append("")

    # Abnormality messages
    abns = report.get("abnormality_messages", [])
    if abns:
        lines.append("\nAbnormalities:")
        for a in abns:
            lines.append(f"  - {a}")
        lines.append("")
    else:
        lines.append("\nNo abnormalities detected.\n")

    with open(log_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"AI responses saved to {log_file}")
    return str(log_file)


async def main():
    print("=" * 60)
    print("3PAR SSMC MONITOR + DINGTALK ALERT - Run Once")
    print("=" * 60)
    print(f"Start time: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"System: {SYSTEM_NAME}")

    try:
        capture_result = await capture_all()

        if capture_result:
            report = build_report(capture_result)
            result = await asyncio.to_thread(send_dingtalk, report)
            print(f"\nReport sent - Severity: {report.get('severity', 'UNKNOWN')}")

            # Save AI responses
            try:
                await asyncio.to_thread(save_ai_responses, report)
            except Exception as e:
                print(f"  Warning: Failed to save AI responses: {e}")

            if report.get("abnormality_messages"):
                print(f"Alerts: {report['abnormality_messages']}")
        else:
            print("Capture failed, sending error notification")
            error_report = {
                "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
                "system_name": SYSTEM_NAME,
                "severity": "SYSTEM_ERROR",
                "metrics": {},
                "abnormality_messages": ["Failed to capture 3PAR SSMC data"],
            }
            await asyncio.to_thread(send_dingtalk, error_report)

    except Exception as e:
        print(f"Error: {str(e)}")
        error_report = {
            "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
            "system_name": SYSTEM_NAME,
            "severity": "SYSTEM_ERROR",
            "metrics": {},
            "abnormality_messages": [f"Exception: {str(e)}"],
        }
        await asyncio.to_thread(send_dingtalk, error_report)
        sys.exit(1)

    print("\n" + "=" * 60)
    print("DONE")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
