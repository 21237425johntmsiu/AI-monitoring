#!/usr/bin/env python3
"""Dedicated entry point for the CPP Payment Monitoring pipeline.

Usage:
    python scripts/run_cpp_payment_monitor.py
"""

from __future__ import annotations

import asyncio
import logging
import sys

# Ensure the src/ package is importable
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent / "src"))

from kibana_monitor.pipelines import run_cpp_payment_monitor


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


async def main() -> None:
    result = await run_cpp_payment_monitor()
    success = result.get("success", False)
    severity = result.get("report", {}).get("severity", "UNKNOWN")
    print(f"CPP Payment Monitor — {'OK' if success else 'FAILED'} — Severity: {severity}")

    if not success:
        error = result.get("error", "unknown")
        print(f"Error: {error}")
        sys.exit(1)


if __name__ == "__main__":
    _setup_logging()
    asyncio.run(main())
