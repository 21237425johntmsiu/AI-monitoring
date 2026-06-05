"""Dashboard analysis orchestrator.

Coordinates: screenshot capture data -> LLM chain -> severity evaluation.
Optionally injects historical context from ``DashboardMemory``.
"""

from __future__ import annotations

import logging
from typing import Any

from ..config import DASHBOARDS
from ..llm.chains.analysis_chain import analyze_screenshot  # type: ignore[import-untyped]
from ..llm.memory.chat_memory import ChatMemory  # type: ignore[import-untyped]
from .severity import Severity, SeverityResult, calculate_severity

logger = logging.getLogger(__name__)


async def analyze_dashboard(
    dashboard_key: str,
    screenshot_path: str,
    dom_analysis: dict[str, Any],
    *,
    use_memory: bool = True,
) -> dict[str, Any]:
    """Run full analysis on a single captured dashboard.

    Steps:
        1. Optionally load historical context from ``DashboardMemory``.
        2. Invoke ``run_analysis_chain`` (LLM) with the screenshot + DOM data.
        3. Merge LLM output with DOM-extracted metrics.
        4. Calculate severity via threshold logic.
        5. Return a unified analysis dict.

    Parameters
    ----------
    dashboard_key : str
        Key into ``DASHBOARDS`` (e.g. ``"sscp_job_monitoring"``).
    screenshot_path : str
        Path to the screenshot PNG file.
    dom_analysis : dict
        DOM-extracted metrics from the capture module.
    use_memory : bool
        Whether to inject historical context (default ``True``).

    Returns
    -------
    dict
        Analysis result with keys: ``severity``, ``metrics``, ``abnormalities``,
        ``ai_notes``, ``ai_error`` (if any).
    """
    cfg = DASHBOARDS.get(dashboard_key, {})
    analysis_type = cfg.get("analysis_type", "standard")
    dashboard_name = cfg.get("name", dashboard_key)

    # --- Historical context ---
    historical_context: str | None = None
    chat_memory: ChatMemory | None = None
    if use_memory:
        try:
            chat_memory = ChatMemory()
            historical_context = chat_memory.get_context_string(dashboard_name)
        except Exception:
            logger.warning("Could not load memory for %s", dashboard_key, exc_info=True)

    # --- LLM analysis ---
    ai_result: dict[str, Any] = {}
    try:
        logger.info("LLM analysis: %s (type=%s)", dashboard_name, analysis_type)
        parsed = analyze_screenshot(
            screenshot_path=screenshot_path,
            analysis_type=analysis_type,
        )
        # Convert pydantic model to dict
        ai_result = parsed.model_dump() if hasattr(parsed, "model_dump") else dict(parsed)
        logger.info("  LLM severity=%s", ai_result.get("severity", "UNKNOWN"))
    except Exception as exc:
        logger.error("LLM analysis failed: %s", exc, exc_info=True)
        ai_result = {"error": str(exc)}

    # --- Merge AI + DOM metrics ---
    if "error" not in ai_result:
        merged_values = {**dom_analysis.get("values", {}), **_extract_ai_values(ai_result)}
    else:
        merged_values = dom_analysis.get("values", {})

    # --- Severity calculation ---
    sev_result: SeverityResult = calculate_severity(merged_values)

    # Let AI override severity if it detected something more urgent
    ai_severity = ai_result.get("severity")
    if ai_severity and ai_severity in {s.value for s in Severity}:
        ai_sev = Severity(ai_severity)
        # Only escalate, never downgrade
        if _severity_rank(ai_sev) > _severity_rank(sev_result.severity):
            sev_result.severity = ai_sev

    # --- Collect AI-detected abnormalities ---
    if isinstance(ai_result.get("abnormalities"), list):
        for msg in ai_result["abnormalities"]:
            from .severity import Abnormality
            sev_result.abnormalities.append(
                Abnormality(type="AI_DETECTED", value=0, threshold=0, message=msg)
            )

    # --- Persist to memory (use full merged values, not just severity-normalised ones) ---
    if chat_memory is not None:
        try:
            chat_memory.save_run(
                dashboard_name=dashboard_name,
                metrics=merged_values,
                severity=sev_result.severity.value,
                ai_summary=ai_result.get("notes", ""),
            )
        except Exception:
            logger.warning("Could not save memory for %s", dashboard_key, exc_info=True)

    return {
        "severity": sev_result.severity.value,
        "metrics": sev_result.values,
        "abnormalities": [
            {
                "type": a.type,
                "value": a.value,
                "threshold": a.threshold,
                "message": a.message,
            }
            for a in sev_result.abnormalities
        ],
        "abnormality_messages": sev_result.abnormality_messages,
        "ai_notes": ai_result.get("notes", ""),
        "ai_error": ai_result.get("error"),
        "ai_raw": ai_result,
    }


# ── helpers ───────────────────────────────────────────────────────────


def _parse_fail_rate(rate_str: Any) -> float:
    """Parse '98.87%' -> 98.87."""
    if isinstance(rate_str, (int, float)):
        return float(rate_str)
    if isinstance(rate_str, str):
        return float(rate_str.replace("%", "").strip() or "0")
    return 0.0


def _extract_ai_values(ai: dict[str, Any]) -> dict[str, Any]:
    """Pull numeric values from the AI result dict.

    Handles both batch job metrics (JobAnalysis) and CPP dashboard
    metrics (DashboardAnalysis with key_metrics + api_endpoints).
    """
    values: dict[str, Any] = {}
    # Batch job metrics
    for key in (
        "batch_failed",
        "batch_timeout",
        "batch_not_execute",
        "schedule_success_count",
        "total_abnormal_jobs",
        "top_failed_job",
        "top_failed_job_count",
        "timeout_job",
        "timeout_count",
    ):
        if key in ai:
            values[key] = ai[key]
    # CPP dashboard key_metrics (flat dict of panel -> value)
    km = ai.get("key_metrics", {})
    if isinstance(km, dict):
        values.update(km)
    # CPP API endpoint summary
    api_eps = ai.get("api_endpoints", [])
    if isinstance(api_eps, list) and api_eps:
        values["api_endpoint_count"] = len(api_eps)
        high_fail = [e for e in api_eps if _parse_fail_rate(e.get("fail_rate", "0%")) > 5]
        values["high_fail_rate_count"] = len(high_fail)
    # No-results panels
    nr = ai.get("no_results_panels", [])
    if isinstance(nr, list):
        values["no_results_panels"] = len(nr)
    return values


def _severity_rank(sev: Severity) -> int:
    """Higher = more severe."""
    return {
        Severity.NORMAL: 0,
        Severity.UNKNOWN: 1,
        Severity.WARNING: 2,
        Severity.CRITICAL: 3,
        Severity.SYSTEM_ERROR: 4,
    }.get(sev, 0)
