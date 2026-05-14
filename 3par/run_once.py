#!/usr/bin/env python3
"""
3PAR SSMC Monitor + DingTalk Alert - Run Once

Unified flow: fetch system spec (REST API) + capture dashboard/alerts (Playwright),
combine for AI analysis, send report to DingTalk, save to logs/.

This is the main entry point — single execution: spec + capture, analyze, send, exit.
"""

import asyncio
import json
import datetime
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from threepar_monitor import capture_all
from fetch_system_spec import fetch_system_specs
from dingtalk_sender import send_via_webhook
from config import SYSTEMS, SYSTEM_NAME, MEDIA_DIR


def fetch_spec_for_prod():
    """Fetch system spec data for PROD only and save to system_spec.json."""
    print("\n" + "=" * 60)
    print("FETCHING SYSTEM SPEC (REST API)")
    print("=" * 60)
    key = "PROD"
    cfg = SYSTEMS[key]
    specs = fetch_system_specs(key, cfg)

    # Save as single-system JSON for prompt_manager context
    json_path = Path(__file__).parent / "system_spec.json"
    with open(json_path, "w") as f:
        json.dump(specs, f, indent=2, ensure_ascii=False)

    # Also save as text
    txt_path = Path(__file__).parent / "system_spec.txt"
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(_format_spec_text(specs))

    print(f"  System: {specs.get('system', {}).get('name', 'N/A')}")
    print(f"  Nodes:  {specs.get('control_nodes', {}).get('total', 0)}")
    print(f"  Hosts:  {specs.get('hosts', {}).get('total', 0)}")
    print(f"  CPGs:   {specs.get('cpgs', {}).get('total', 0)}")
    print(f"  Alerts 1h: {specs.get('recent_alerts', {}).get('count', 0)}")

    return specs


def _format_spec_text(specs):
    """Minimal text summary for human review."""
    lines = [
        "=" * 60,
        f"3PAR System Spec — {specs.get('name', 'N/A')}",
        f"Fetch Time: {specs.get('fetch_time', 'N/A')}",
        "=" * 60,
    ]
    sys_info = specs.get("system", {})
    if sys_info:
        lines.append(f"System:  {sys_info.get('name')} ({sys_info.get('model')})")
        lines.append(f"State:   {sys_info.get('state')}")
        lines.append(f"WWN:     {sys_info.get('systemWWN')}")
    cn = specs.get("control_nodes", {})
    if cn:
        lines.append(f"Nodes:   {cn.get('total')} total, "
                      f"{sum(1 for n in cn.get('nodes', []) if n.get('online'))} online")
    hosts = specs.get("hosts", {})
    if hosts:
        lines.append(f"Hosts:   {hosts.get('total')}")
    cpgs = specs.get("cpgs", {})
    if cpgs:
        lines.append(f"CPGs:    {cpgs.get('total')} total")
        for c in cpgs.get("cpgs", []):
            if c.get("max_gib", 0) > 0:
                flag = " **CRITICAL**" if c.get("usage_pct", 0) > 95 else (" **WARNING**" if c.get("usage_pct", 0) > 85 else "")
                lines.append(f"         {c['name']}: {c['usage_pct']}% ({c['online_gib']:.0f}/{c['max_gib']:.0f} GiB){flag}")
    ports = specs.get("ports", {})
    if ports:
        offline = [p["name"] for p in ports.get("ports", []) if p.get("state") == "Offline"]
        lines.append(f"Ports:   {ports.get('total')} total" + (f" | Offline: {', '.join(offline)}" if offline else ""))
    recent = specs.get("recent_alerts", {})
    if recent:
        lines.append(f"Alerts:  {recent.get('count', 0)} in last 1 hour")
    lines.append("=" * 60)
    return "\n".join(lines)


def build_report(capture_result, spec_data=None):
    """Build formatted report dict from capture results + system spec."""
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

    # Add system spec summary to metrics
    if spec_data:
        sys_info = spec_data.get("system", {})
        cn = spec_data.get("control_nodes", {})
        cpgs = spec_data.get("cpgs", {})
        metrics["spec_system"] = f"{sys_info.get('name', '?')} ({sys_info.get('model', '?')})"
        metrics["spec_nodes"] = f"{cn.get('total', 0)} total, {sum(1 for n in cn.get('nodes', []) if n.get('online'))} online"
        metrics["spec_hosts"] = cpgs.get("total", 0)  # placeholder
        metrics["spec_hosts_count"] = spec_data.get("hosts", {}).get("total", 0)
        # Critical CPGs (>95%)
        critical_cpgs = [c["name"] for c in cpgs.get("cpgs", []) if c.get("max_gib", 0) > 0 and c.get("usage_pct", 0) > 95]
        metrics["spec_critical_cpgs"] = critical_cpgs if critical_cpgs else "None"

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

    # Capture dashboard + alerts (Playwright) — AI analysis reads system_spec.json
    # which was populated by fetch_spec_for_prod() called before asyncio.run().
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
    # Step 1: Fetch system spec (REST API) — runs before asyncio to avoid event loop conflicts
    try:
        fetch_spec_for_prod()
    except Exception as e:
        print(f"Warning: System spec fetch failed: {e}")

    # Step 2: Capture dashboard + alerts, analyze, send DingTalk
    asyncio.run(main())
