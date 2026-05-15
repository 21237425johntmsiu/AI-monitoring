#!/usr/bin/env python3
"""Kibana Monitor -- Daily scheduled run.

Runs one monitoring cycle daily at SCHEDULE_TIME (default 06:00 HKT).
Sleeps between runs using pure datetime arithmetic (no cron needed).

Usage:
    python3 run_monitor_and_alert.py
    # Optional: override schedule time
    SCHEDULE_HOUR=8 SCHEDULE_MINUTE=30 python3 run_monitor_and_alert.py
"""

import asyncio
import datetime
import logging
import os
import sys
import time

from kibana_monitor import (
    run_single_cycle,
    cleanup_old_media,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

SCHEDULE_HOUR = int(os.environ.get("SCHEDULE_HOUR", "6"))
SCHEDULE_MINUTE = int(os.environ.get("SCHEDULE_MINUTE", "0"))


def wait_until_scheduled():
    """Sleep until the next SCHEDULE_HOUR:SCHEDULE_MINUTE occurrence."""
    now = datetime.datetime.now()
    next_run = now.replace(hour=SCHEDULE_HOUR, minute=SCHEDULE_MINUTE, second=0, microsecond=0)
    if next_run <= now:
        next_run += datetime.timedelta(days=1)
    sleep_seconds = (next_run - now).total_seconds()
    logging.info("Next run at %s (in %.0f seconds)", next_run.strftime("%Y-%m-%d %H:%M:%S"), sleep_seconds)
    time.sleep(sleep_seconds)


async def main():
    logging.info("=" * 60)
    logging.info("SSCP KIBANA MONITOR -- Daily at %02d:%02d (Ctrl+C to stop)", SCHEDULE_HOUR, SCHEDULE_MINUTE)
    logging.info("=" * 60)

    iteration = 0
    while True:
        wait_until_scheduled()
        iteration += 1
        logging.info("--- Cycle %d ---", iteration)

        try:
            await run_single_cycle()
        except KeyboardInterrupt:
            logging.info("Interrupted by user. Exiting after %d cycles.", iteration)
            break
        except SystemExit:
            logging.warning("Cycle %d exited (login failure). Will retry tomorrow.", iteration)
        except Exception as e:
            logging.error("Cycle %d fatal error: %s", iteration, e, exc_info=True)

        # Cleanup every 6 cycles
        if iteration % 6 == 0:
            try:
                cleanup_old_media()
            except Exception as e:
                logging.warning("Media cleanup failed: %s", e)

    logging.info("Daemon stopped. Total cycles: %d", iteration)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
