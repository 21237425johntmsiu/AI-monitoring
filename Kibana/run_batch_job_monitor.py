#!/usr/bin/env python3
"""Kibana Monitor -- Batch Job Status (SSCP Scheduled Job Monitoring).

Performs one monitoring cycle for the Batch Job dashboard only and exits.

Usage:
    python3 run_batch_job_monitor.py
"""

import asyncio
import logging
import sys

from kibana_monitor import (
    login_and_capture_tokens,
    capture_single_dashboard,
    build_single_report,
    send_single_dingtalk_report,
    cleanup_old_media,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

DASHBOARD_KEY = "sscp_job_monitoring"


async def main():
    logging.info("=" * 60)
    logging.info("SSCP KIBANA MONITOR -- Batch Job Status")
    logging.info("=" * 60)

    try:
        # Step 1: Login
        success, url = await login_and_capture_tokens()
        if not success:
            logging.error("Login failed. Exiting.")
            sys.exit(1)

        # Step 2: Capture single dashboard
        dashboard_data = await capture_single_dashboard(DASHBOARD_KEY)

        # Step 3: Build report
        report = build_single_report(dashboard_data)

        # Step 4: Send to DingTalk
        send_single_dingtalk_report(DASHBOARD_KEY, report)

    except SystemExit:
        raise
    except Exception as e:
        logging.error("Fatal error: %s", e, exc_info=True)
        sys.exit(1)

    # Clean up old media files
    try:
        cleanup_old_media()
    except Exception as e:
        logging.warning("Media cleanup failed: %s", e)

    logging.info("DONE")


if __name__ == "__main__":
    asyncio.run(main())
