#!/usr/bin/env python3
"""Kibana Monitor -- Single Run.

Auto-selects dashboard based on current hour:
  04:xx → sscp_job_monitoring  (Batch Job Status)
  06:xx → sscp_dashboard       (CPP Payment Success)

Override with --choice 1 (job monitoring) or --choice 2 (CPP dashboard).

Usage:
    python3 run_once.py
    python3 run_once.py --choice 1
    python3 run_once.py --choice 2
"""

import argparse
import asyncio
import datetime
import logging
import sys

from kibana_monitor import run_single_cycle, cleanup_old_media

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

# choice -> dashboard key mapping
DASHBOARD_KEYS = {
    1: "sscp_job_monitoring",
    2: "sscp_dashboard",
}


def auto_detect_choice() -> int | None:
    """Detect dashboard choice from current hour. Returns None if no match."""
    hour = datetime.datetime.now().hour
    if 4 <= hour < 5:
        return 1
    if 6 <= hour < 7:
        return 2
    return None


async def main():
    parser = argparse.ArgumentParser(description="Kibana Monitor -- Single Run")
    parser.add_argument("--choice", type=int, choices=[1, 2], help="Dashboard: 1=Batch Jobs (04:00), 2=CPP Dashboard (06:00)")
    args = parser.parse_args()

    # Determine which dashboard to run
    if args.choice:
        choice = args.choice
    else:
        choice = auto_detect_choice()

    dashboard_key = DASHBOARD_KEYS.get(choice) if choice else None

    logging.info("=" * 60)
    if dashboard_key:
        logging.info("SSCP KIBANA MONITOR -- Single Run (dashboard=%s)", dashboard_key)
    else:
        logging.info("SSCP KIBANA MONITOR -- Single Run (all dashboards)")
    logging.info("=" * 60)

    try:
        reports, results = await run_single_cycle(dashboard_filter=dashboard_key)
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
