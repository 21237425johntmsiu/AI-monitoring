"""Generate formatted reports from monitoring data."""

import json
import datetime
from pathlib import Path

from prometheus.config import REPORTS_DIR

LOGS_DIR = Path(__file__).resolve().parent / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)


def generate_report(alert_report, target_report, metrics, ai_analysis):
    """Combine all data sources into a structured report dict."""
    return {
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
        "severity": ai_analysis.get("severity", alert_report.get("severity", "UNKNOWN")),
        "active_alerts_count": alert_report.get("total_active", 0),
        "down_targets_count": target_report.get("unhealthy_targets", 0),
        "ai_summary": ai_analysis.get("summary", ""),
        "ai_risk_level": ai_analysis.get("risk_level", "UNKNOWN"),
        "ai_root_cause": ai_analysis.get("root_cause", ""),
        "ai_recommendations": ai_analysis.get("recommendations", []),
        "alert_details": alert_report.get("active_alerts", []),
        "target_details": target_report.get("down_targets", []),
        "alert_by_severity": alert_report.get("by_severity", {}),
        "metrics_summary": {
            k: len(v) if isinstance(v, list) else str(v)
            for k, v in metrics.items()
        },
    }


def _format_active_since(active_since_str):
    """Convert ISO activeAt to human-readable duration."""
    if not active_since_str:
        return ""
    try:
        from datetime import timezone
        ts = active_since_str.replace("Z", "+00:00")
        dt = datetime.datetime.fromisoformat(ts)
        # Convert to CST (UTC+8)
        from datetime import timedelta
        dt_cst = dt.astimezone(datetime.timezone(timedelta(hours=8)))
        return dt_cst.strftime("%m-%d %H:%M")
    except Exception:
        return active_since_str[:19] if active_since_str else ""


def format_dingtalk_message(report):
    """Format a report into a DingTalk markdown message (3PAR-style)."""
    severity = report.get("severity", "UNKNOWN")
    emoji_map = {
        "CRITICAL": "🔴",
        "HIGH": "🟠",
        "WARNING": "🟡",
        "NORMAL": "✅",
        "UNKNOWN": "❓",
    }
    emoji = emoji_map.get(severity, "❓")
    now_str = report.get("timestamp", "N/A")

    lines = []
    lines.append(f"## {emoji} Prometheus Daily Report")
    lines.append(f"\n**Time:** {now_str}")
    lines.append(f"**Severity:** {severity}")

    by_sev = report.get("alert_by_severity", {})
    total = report.get("active_alerts_count", 0)
    critical = by_sev.get("critical", 0)
    warning = by_sev.get("warning", 0)
    info = by_sev.get("none", 0)

    lines.append(f"\n**Alerts:** {total} total")
    if critical > 0:
        lines.append(f"- **Critical:** {critical}")
    if warning > 0:
        lines.append(f"- **Warning:** {warning}")
    if info > 0:
        lines.append(f"- **Info:** {info}")

    down_count = report.get("down_targets_count", 0)
    if down_count > 0:
        lines.append(f"**Down Targets:** {down_count}")
    lines.append("")

    # ─── Active Alerts ───
    alerts = report.get("alert_details", [])
    if alerts:
        lines.append("### 🚨 Active Alerts")
        for a in alerts:
            icon = {"critical": "🔴", "warning": "🟡", "none": "🔵"}.get(
                a.get("severity", "none"), "🔵"
            )
            name = a.get("name", "Unknown")
            sev = a.get("severity", "").upper()

            # Build location context
            parts = []
            ns = a.get("namespace", "")
            pod = a.get("pod", "")
            job = a.get("job", "")
            instance = a.get("instance", "")
            if ns:
                parts.append(f"ns={ns}")
            if pod:
                parts.append(f"pod={pod}")
            if job and job != instance:
                parts.append(f"job={job}")
            location = " | ".join(parts) if parts else ""

            # Value
            value = a.get("value", "")
            value_str = f" = {value}" if value else ""

            lines.append(f"- {icon} **{name}** ({sev}){value_str}")
            if location:
                lines.append(f"  - {location}")

            # Description / message (prefer description, then summary)
            desc = a.get("description", "") or a.get("summary", "") or a.get("message", "")
            if desc:
                # Truncate very long descriptions
                if len(desc) > 300:
                    desc = desc[:297] + "..."
                lines.append(f"  - {desc}")

            # Active since
            active_since = a.get("active_since", "")
            if active_since:
                ts = _format_active_since(active_since)
                lines.append(f"  - Since: {ts}")

            # Runbook URL
            runbook = a.get("runbook_url", "")
            if runbook:
                lines.append(f"  - [Runbook]({runbook})")

            lines.append("")

    # ─── Down Targets ───
    if down_count > 0:
        lines.append("### ❌ Down Targets")
        for t in report.get("target_details", []):
            job = t.get("job", "?")
            instance = t.get("instance", "?")
            last_err = t.get("last_error", "")
            lines.append(f"- **{job}** @ {instance}")
            if last_err:
                err_short = last_err[:200]
                lines.append(f"  - Error: {err_short}")
            lines.append("")

    # ─── AI Analysis ───
    ai_summary = report.get("ai_summary", "")
    if ai_summary:
        lines.append(f"**AI Summary:** {ai_summary}")
        lines.append("")

    ai_risk = report.get("ai_risk_level", "")
    if ai_risk and ai_risk != "LOW":
        lines.append(f"**Risk Level:** {ai_risk}")

    ai_root = report.get("ai_root_cause", "")
    if ai_root:
        lines.append(f"**Root Cause:** {ai_root}")

    ai_recs = report.get("ai_recommendations", [])
    if ai_recs:
        lines.append("\n**Recommendations:**")
        for i, rec in enumerate(ai_recs, 1):
            lines.append(f"{i}. {rec}")

    lines.append("\n---")
    lines.append("Generated by Prometheus Automated Monitor (AI-powered)")

    return "\n".join(lines)


def format_dingtalk_text_message(report):
    """Format a report into a plain text message (fallback for DingTalk text type)."""
    return format_dingtalk_message(report).replace("**", "").replace("## ", "")


def save_dingtalk_message(message):
    """Save DingTalk message to a text file named by current hour."""
    now = datetime.datetime.now()
    hour = now.hour
    filepath = LOGS_DIR / f"ding_send_{hour:02d}.txt"
    with open(filepath, "a", encoding="utf-8") as f:
        f.write(f"\n{'='*60}\n")
        f.write(f"Sent at: {now.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"{'='*60}\n")
        f.write(message)
        f.write("\n")
    return str(filepath)


def save_report_json(report):
    """Save the raw report dict to a JSON file in the reports directory."""
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = REPORTS_DIR / f"prometheus_report_{ts}.json"
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    return str(filepath)
