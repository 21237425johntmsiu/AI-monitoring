#!/usr/bin/env python3
"""
3PAR SSMC Monitor + DingTalk Alert - Combined Script

1. Login to 3PAR SSMC and capture fresh session
2. Access dashboard and alerts pages
3. Analyze data with AI
4. Send report to DingTalk group
"""

import asyncio
import json
import datetime
import time
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from threepar_monitor import capture_all
from dingtalk_sender import send_via_webhook
from config import SYSTEM_NAME, MEDIA_DIR


async def wait_until_next_hour(offset_minutes=0):
    """Sleep until the next hourly boundary with offset (default XX:15:00)."""
    now = datetime.datetime.now()
    next_run = now.replace(minute=offset_minutes, second=0, microsecond=0)
    if now >= next_run:
        next_run = next_run + datetime.timedelta(hours=1)
    sleep_seconds = (next_run - now).total_seconds()

    print(f"  Sleeping {sleep_seconds:.0f}s until {next_run.strftime('%Y-%m-%d %H:%M:%S')}")

    remaining = sleep_seconds
    while remaining > 0:
        hours, remainder = divmod(int(remaining), 3600)
        minutes, seconds = divmod(remainder, 60)
        print(f"  Countdown: {hours:02d}:{minutes:02d}:{seconds:02d}", end="\r", flush=True)
        await asyncio.sleep(min(1, remaining))
        remaining = (next_run - datetime.datetime.now()).total_seconds()

    print()


def cleanup_old_media(media_dir, days_to_keep=1):
    """Clean up media files older than specified days."""
    print(f"\nCleaning up media files older than {days_to_keep} day(s)...")
    current_time = datetime.datetime.now()
    deleted_count = 0

    for filename in os.listdir(media_dir):
        file_path = os.path.join(media_dir, filename)
        file_time = datetime.datetime.fromtimestamp(os.path.getmtime(file_path))
        age_in_days = (current_time - file_time).days

        if age_in_days >= days_to_keep and os.path.isfile(file_path):
            try:
                os.remove(file_path)
                print(f"  Deleted: {filename}")
                deleted_count += 1
            except Exception as e:
                print(f"  Error deleting {filename}: {e}")

    print(f"Cleanup complete: {deleted_count} files deleted")
    return deleted_count


def build_report(capture_result):
    """Build formatted report dict from capture results."""
    dashboard = capture_result.get("dashboard", {})
    alerts = capture_result.get("alerts", {})

    # Determine overall severity
    severities = []
    for section in [dashboard, alerts]:
        sev = section.get("severity", "UNKNOWN")
        if sev != "UNKNOWN":
            severities.append(sev)

    severity_order = {"NORMAL": 0, "WARNING": 1, "CRITICAL": 2, "SYSTEM_ERROR": 3}
    overall_severity = max(severities, key=lambda s: severity_order.get(s, 0)) if severities else "UNKNOWN"

    # Collect all abnormality messages
    abnormality_messages = []
    if dashboard.get("abnormality_messages"):
        abnormality_messages.extend([f"[Dashboard] {m}" for m in dashboard["abnormality_messages"]])
    if alerts.get("abnormality_messages"):
        abnormality_messages.extend([f"[Alerts] {m}" for m in alerts["abnormality_messages"]])

    # Build metrics summary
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
    """Save report to /log/ding_send_{MM}_{DD}_{HH}.txt with hardcoded format."""
    print("\n" + "=" * 60)
    print("SAVING REPORT")
    print("=" * 60)

    now = datetime.datetime.now()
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
        f"3PAR SSMC Monitor",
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
    print("3PAR SSMC MONITOR + DINGTALK ALERT - Continuous (Ctrl+C to stop)")
    print("=" * 60)
    print(f"Start time: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"System: {SYSTEM_NAME}")

    iteration = 0
    while True:
        iteration += 1
        print(f"\n{'=' * 60}")
        print(f"REPORT {iteration} - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'=' * 60}")

        try:
            capture_result = await capture_all()

            if capture_result:
                report = build_report(capture_result)
                result = await asyncio.to_thread(send_dingtalk, report)
                print(f"Report {iteration} sent - Severity: {report.get('severity', 'UNKNOWN')}")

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

        except KeyboardInterrupt:
            print("\nInterrupted by user. Exiting...")
            break
        except Exception as e:
            print(f"Error during report {iteration}: {str(e)}")
            error_report = {
                "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
                "system_name": SYSTEM_NAME,
                "severity": "SYSTEM_ERROR",
                "metrics": {},
                "abnormality_messages": [f"Exception: {str(e)}"],
            }
            await asyncio.to_thread(send_dingtalk, error_report)

        if iteration % 10 == 0:
            cleanup_old_media(MEDIA_DIR, days_to_keep=1)

        await wait_until_next_hour()

    print("\n" + "=" * 60)
    print(f"TOTAL REPORTS SENT: {iteration}")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
