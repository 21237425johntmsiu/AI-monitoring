"""Report builder — transforms capture + analysis data into report dicts."""

from __future__ import annotations

import datetime
import logging
from typing import Any

from ..config import DASHBOARDS
from ..analysis.analyzer import analyze_dashboard

logger = logging.getLogger(__name__)


def _parse_fail_rate(rate_str: Any) -> float:
    """Parse '98.87%' -> 98.87."""
    if isinstance(rate_str, (int, float)):
        return float(rate_str)
    if isinstance(rate_str, str):
        return float(rate_str.replace("%", "").strip())
    return 0.0


def _build_metrics_for_key(key: str, ai: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    """Build the metrics sub-dict based on dashboard key."""
    if key == "sscp_dashboard":
        key_metrics = ai.get("key_metrics", {})
        api_eps = ai.get("api_endpoints", [])
        m: dict[str, Any] = {
            "api_endpoint_count": len(api_eps),
            "no_results_panels": len(ai.get("no_results_panels", [])),
        }
        if api_eps:
            high_fail = [e for e in api_eps if _parse_fail_rate(e.get("fail_rate", "0%")) > 5]
            m["high_fail_rate_count"] = len(high_fail)
            worst = max(api_eps, key=lambda e: _parse_fail_rate(e.get("fail_rate", "0%")))
            m["worst_api"] = worst["path"]
            m["worst_api_fail_rate"] = worst.get("fail_rate", "0%")
        m.update(key_metrics)
    else:
        m = {
            "schedule_success_count": values.get("schedule_success_count", ai.get("schedule_success_count", 0)),
            "batch_failed": values.get("batch_failed", ai.get("batch_failed", 0)),
            "batch_timeout": values.get("batch_timeout", ai.get("batch_timeout", 0)),
            "batch_not_execute": values.get("batch_not_execute", ai.get("batch_not_execute", 0)),
            "total_abnormal_jobs": values.get("total_abnormal_jobs", ai.get("total_abnormal_jobs", 0)),
        }
        if ai.get("top_failed_job"):
            m["top_failed_job"] = ai["top_failed_job"]
            m["top_failed_job_count"] = ai.get("top_failed_job_count", 0)
        if ai.get("timeout_job"):
            m["timeout_job"] = ai["timeout_job"]
            m["timeout_count"] = ai.get("timeout_count", 0)
    return m


async def build_single_report(
    dashboard_key: str,
    dashboard_data: dict[str, Any],
) -> dict[str, Any]:
    """Run AI analysis on a single dashboard capture and build a report dict.

    Parameters
    ----------
    dashboard_key : str
        Key into ``DASHBOARDS``.
    dashboard_data : dict
        Output from capture module — contains ``screenshot_path``,
        ``dom_analysis``, ``timestamp``, ``dashboard_config``, and
        optionally ``error``.

    Returns
    -------
    dict
        Report dict with ``severity``, ``metrics``, ``abnormality_messages``, etc.
    """
    cfg = dashboard_data["dashboard_config"]

    if "error" in dashboard_data:
        return {
            "status": "ERROR",
            "error": dashboard_data["error"],
            "timestamp": dashboard_data["timestamp"],
            "severity": "SYSTEM_ERROR",
            "dashboard_name": cfg["name"],
            "report_title": cfg.get("report_title", "SSCP Monitor Report"),
            "metrics": {},
            "abnormality_messages": [],
        }

    ss_path: str = dashboard_data["screenshot_path"]
    dom: dict[str, Any] = dashboard_data["dom_analysis"]
    ts: str = dashboard_data["timestamp"]

    # Run full analysis (LLM + severity)
    analysis = await analyze_dashboard(dashboard_key, ss_path, dom)

    ai_raw = analysis.get("ai_raw", {})
    values = analysis.get("metrics", {})
    severity = analysis.get("severity", "UNKNOWN")

    m = _build_metrics_for_key(dashboard_key, ai_raw, values)

    report = {
        "timestamp": ts,
        "datetime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
        "dashboard_name": cfg["name"],
        "report_title": cfg.get("report_title", "SSCP Monitor Report"),
        "severity": severity,
        "metrics": m,
        "abnormality_messages": analysis.get("abnormality_messages", []),
        "ai_notes": analysis.get("ai_notes", ""),
        "screenshot_path": ss_path,
    }
    if analysis.get("ai_error"):
        report["ai_error"] = analysis["ai_error"]

    return report


async def build_reports(
    dashboard_data: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Build report dicts for all captured dashboards.

    Parameters
    ----------
    dashboard_data : dict
        ``{key: capture_result_dict}``

    Returns
    -------
    dict
        ``{key: report_dict}``
    """
    reports: dict[str, dict[str, Any]] = {}
    for key, data in dashboard_data.items():
        reports[key] = await build_single_report(key, data)
    return reports
