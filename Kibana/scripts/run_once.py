#!/usr/bin/env python3
"""Cron entry point — auto-detect dashboard by hour or accept --choice.

Usage:
    python scripts/run_once.py                  # auto-detect by hour
    python scripts/run_once.py --choice 1       # batch job monitoring (04:00)
    python scripts/run_once.py --choice 2       # CPP payment dashboard (06:00)

Hour-based auto-detection:
    00:00 - 05:00  -> choice 1 (batch job)
    05:00 - 23:59  -> choice 2 (CPP payment)
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import logging
import sys

# Ensure the src/ package is importable
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent / "src"))

from kibana_monitor.pipelines import run_batch_job_monitor, run_cpp_payment_monitor


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def _auto_detect_choice() -> int:
    """Choose pipeline based on current hour.

    Returns 1 for batch job (00-04), 2 for CPP payment (05-23).
    """
    hour = datetime.datetime.now().hour
    if hour < 5:
        return 1
    return 2


async def main(choice: int) -> None:
    """Run the selected pipeline."""
    if choice == 1:
        result = await run_batch_job_monitor()
    elif choice == 2:
        result = await run_cpp_payment_monitor()
    else:
        print(f"ERROR: Invalid choice {choice}. Use 1 or 2.")
        sys.exit(1)

    success = result.get("success", False)
    severity = result.get("report", {}).get("severity", "UNKNOWN")
    print(f"Pipeline {'succeeded' if success else 'FAILED'} — Severity: {severity}")

    if not success:
        sys.exit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Kibana monitor cron entry")
    parser.add_argument(
        "--choice",
        type=int,
        choices=[1, 2],
        default=None,
        help="1=batch job monitoring, 2=CPP payment dashboard (default: auto-detect by hour)",
    )
    args = parser.parse_args()

    _setup_logging()

    choice = args.choice if args.choice is not None else _auto_detect_choice()
    print(f"Running pipeline choice={choice} at {datetime.datetime.now():%Y-%m-%d %H:%M:%S}")

    asyncio.run(main(choice))
