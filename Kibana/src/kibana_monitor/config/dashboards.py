"""Dashboard definitions and alert thresholds."""

from .settings import KIBANA_HOST, TIME_RANGE_SUFFIX

# ── Alert thresholds ───────────────────────────────────────────────────
THRESHOLDS = {
    "failed_jobs": 50,
    "timeout_jobs": 5,
    "not_execute_on_time": 0,
    "success_count_drop": 1000,
}

# ── Dashboard configurations ──────────────────────────────────────────
DASHBOARDS = {
    "sscp_job_monitoring": {
        "id": "d8540070-3248-11eb-8c35-f79b32ad9029",
        "url": f"{KIBANA_HOST}/app/kibana#/dashboard/d8540070-3248-11eb-8c35-f79b32ad9029{TIME_RANGE_SUFFIX}",
        "name": "SSCP Scheduled Job Monitoring",
        "report_title": "SSCP Scheduled Job Monitor Report",
        "render_wait": 300,
        "analysis_type": "scheduled_job",
    },
    "sscp_dashboard": {
        "id": "357c0e30-f8d0-11ea-8778-5f227723dc55",
        "url": f"{KIBANA_HOST}/app/kibana#/dashboard/357c0e30-f8d0-11ea-8778-5f227723dc55{TIME_RANGE_SUFFIX}",
        "name": "SSCP Dashboard",
        "report_title": "SSCP Dashboard Report",
        "render_wait": 300,
        "analysis_type": "app_dashboard",
    },
}
