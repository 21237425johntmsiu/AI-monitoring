"""Batch Job Monitoring pipeline — end-to-end for sscp_job_monitoring.

Flow: login -> capture -> analyze -> report -> send -> cleanup
"""

from __future__ import annotations

import logging
from typing import Any

from ..capture.login import login_and_capture_tokens
from ..capture.dashboard import capture_single_dashboard
from ..auth.token_manager import ensure_fresh_kibana_token
from ..reporting.builder import build_single_report
from ..reporting.dingtalk import send_via_webhook, send_via_webhook_markdown
from ..reporting.formatter import build_dingtalk_message, build_simple_message
from ..storage.log_writer import LogWriter, save_ai_responses
from ..storage.media_manager import cleanup_old_media

logger = logging.getLogger(__name__)

DASHBOARD_KEY = "sscp_job_monitoring"


async def run_batch_job_monitor() -> dict[str, Any]:
    """Execute the batch job monitoring pipeline.

    Steps:
        1. Login to Kibana and capture auth tokens.
        2. Ensure fresh token via token manager.
        3. Capture the sscp_job_monitoring dashboard (screenshot + DOM).
        4. Build report (LLM analysis + severity).
        5. Send to DingTalk.
        6. Save AI responses to log.
        7. Clean up old media.

    Returns
    -------
    dict
        ``{"report": report_dict, "send_result": dict, "success": bool}``
    """
    logger.info("=== Batch Job Monitor Pipeline START ===")

    # Step 1: Login
    login_ok, login_url = await login_and_capture_tokens()
    if not login_ok:
        logger.error("Login failed (url=%s). Aborting pipeline.", login_url)
        return {"success": False, "error": f"Login failed: {login_url}"}

    # Step 2: Fresh token
    auth_data = await ensure_fresh_kibana_token()
    if auth_data is None:
        logger.error("Could not obtain fresh auth token. Aborting.")
        return {"success": False, "error": "Token refresh failed"}

    # Step 3: Capture dashboard
    logger.info("Capturing dashboard: %s", DASHBOARD_KEY)
    capture_result = await capture_single_dashboard(DASHBOARD_KEY, auth_data)

    # Step 4: Build report
    report = await build_single_report(DASHBOARD_KEY, capture_result)

    # Step 5: Send to DingTalk (markdown)
    content, msg_title = build_dingtalk_message(report)
    log_writer = LogWriter()
    log_writer.write_report_log(content, msg_title, write_mode="w")

    send_result = send_via_webhook_markdown(title=msg_title, text=content, at_all=False)
    severity = report.get("severity", "UNKNOWN")
    logger.info("[OK] Batch Job Monitor — Severity: %s", severity)

    if report.get("abnormality_messages"):
        logger.info("  Alerts: %s", report["abnormality_messages"])

    # Step 6: Save AI responses
    try:
        save_ai_responses({DASHBOARD_KEY: report})
    except Exception as exc:
        logger.warning("Failed to save AI responses: %s", exc)

    # Step 7: Cleanup
    try:
        cleanup_old_media()
    except Exception as exc:
        logger.warning("Media cleanup failed: %s", exc)

    logger.info("=== Batch Job Monitor Pipeline DONE ===")
    return {
        "success": True,
        "report": report,
        "send_result": send_result,
        "dashboard_key": DASHBOARD_KEY,
    }
