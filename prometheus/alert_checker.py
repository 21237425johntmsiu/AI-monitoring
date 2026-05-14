"""Parse Prometheus alerts and classify severity."""

from prometheus.config import THRESHOLDS


def classify_severity(alerts):
    """Classify overall severity from a list of alert dicts.

    Any alert with severity=critical -> CRITICAL
    Any alert with severity=warning -> WARNING
    Otherwise -> NORMAL
    """
    if not alerts:
        return "NORMAL"

    has_warning = False
    for alert in alerts:
        labels = alert.get("labels", {})
        sev = labels.get("severity", "none")
        if sev == "critical":
            return "CRITICAL"
        if sev == "warning":
            has_warning = True

    if has_warning:
        return "WARNING"

    return "NORMAL"


def check_alerts(alerts_response):
    """Parse alert API response into a structured AlertReport.

    Args:
        alerts_response: Raw JSON from GET /api/v1/alerts

    Returns:
        dict with keys: timestamp, active_alerts, total_active, by_severity, severity
    """
    alerts = alerts_response.get("data", {}).get("alerts", [])

    active_alerts = []
    by_severity = {"critical": 0, "warning": 0, "none": 0}

    for alert in alerts:
        labels = alert.get("labels", {})
        annotations = alert.get("annotations", {})
        severity = labels.get("severity", "none")
        if severity in by_severity:
            by_severity[severity] += 1

        # Build a rich display message: prefer description, fall back to summary/message
        description = annotations.get("description", "")
        summary = annotations.get("summary", "")
        message = annotations.get("message", "")
        display_message = description or summary or message or ""

        active_alerts.append({
            "name": labels.get("alertname", "Unknown"),
            "state": alert.get("state", "unknown"),
            "severity": severity,
            "instance": labels.get("instance", ""),
            "job": labels.get("job", ""),
            "namespace": labels.get("namespace", ""),
            "pod": labels.get("pod", ""),
            "node": labels.get("node", "") or labels.get("instance", ""),
            "value": alert.get("value", ""),
            "active_since": alert.get("activeAt", ""),
            # Raw annotations for full detail
            "summary": summary,
            "description": description,
            "message": message,
            "runbook_url": annotations.get("runbook_url", ""),
            "annotations": annotations,
            "labels": labels,
            "generator_url": alert.get("generatorURL", ""),
        })

    severity = classify_severity(alerts)

    return {
        "timestamp": alerts_response.get("data", {}).get("alerts", [{}])[0].get("activeAt", "") if alerts else "",
        "active_alerts": active_alerts,
        "total_active": len(active_alerts),
        "by_severity": by_severity,
        "severity": severity,
    }
