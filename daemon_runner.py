#!/usr/bin/env python3
"""Generic monitor daemon -- wraps any single-run script with datetime-based scheduling.

Usage:
    python3 daemon_runner.py --cmd "cd /path && python3 run_once.py" --hour 6 --minute 0 --name "MyMonitor"

Env overrides: SCHEDULE_HOUR, SCHEDULE_MINUTE
"""

import argparse
import datetime
import logging
import os
import subprocess
import sys
import time

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


def wait_until(hour, minute):
    """Sleep until the next hour:minute occurrence."""
    now = datetime.datetime.now()
    next_run = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if next_run <= now:
        next_run += datetime.timedelta(days=1)
    sleep_seconds = (next_run - now).total_seconds()
    logging.info("Next run at %s (in %.0fs)", next_run.strftime("%Y-%m-%d %H:%M:%S"), sleep_seconds)
    time.sleep(sleep_seconds)


def main():
    parser = argparse.ArgumentParser(description="Monitor daemon runner")
    parser.add_argument("--cmd", required=True, help="Shell command to run each cycle")
    parser.add_argument("--hour", type=int, default=int(os.environ.get("SCHEDULE_HOUR", "6")))
    parser.add_argument("--minute", type=int, default=int(os.environ.get("SCHEDULE_MINUTE", "0")))
    parser.add_argument("--name", default="Monitor", help="Display name for logs")
    args = parser.parse_args()

    name = args.name
    logging.info("=" * 60)
    logging.info("%s -- Daily at %02d:%02d (Ctrl+C to stop)", name, args.hour, args.minute)
    logging.info("Command: %s", args.cmd)
    logging.info("=" * 60)

    iteration = 0
    while True:
        wait_until(args.hour, args.minute)
        iteration += 1
        logging.info("--- %s cycle %d ---", name, iteration)

        result = subprocess.run(args.cmd, shell=True, capture_output=False)
        if result.returncode == 0:
            logging.info("%s cycle %d completed successfully", name, iteration)
        else:
            logging.warning("%s cycle %d exited with code %d", name, iteration, result.returncode)

    logging.info("Daemon stopped. Total cycles: %d", iteration)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
