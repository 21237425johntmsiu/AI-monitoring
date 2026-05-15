#!/usr/bin/env python3
"""
Prometheus Monitor + DingTalk Alert - Combined Script
1. Query Prometheus API (alerts, metrics, targets)
2. Send alert details to DashScope for AI analysis
3. Generate report and send to DingTalk group
"""

import asyncio
import json
import datetime
import time
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE_DIR, ".."))

from prometheus.prometheus_client import PrometheusClient, PrometheusAPIError
from prometheus.alert_checker import check_alerts
from prometheus.metrics_query import query_predefined_metrics
from prometheus.target_checker import check_targets
from prometheus.ai_analyzer import analyze_alerts
from prometheus.report_generator import generate_report, format_dingtalk_message, save_report_json, save_dingtalk_message
from dingtalk_send import send_dingtalk_alert


def send_dingtalk(message, at_mobiles=None):
    """Send message to DingTalk."""
    return send_dingtalk_alert(message, at_mobiles=at_mobiles)


def wait_until_next_quarter_5min():
    """Sleep until the next 4-minute interval (XX:00, XX:04, XX:08, ... XX:56)."""
    now = datetime.datetime.now()
    current_minute = now.minute
    next_run_minute = ((current_minute // 4) + 1) * 4
    if next_run_minute >= 60:
        next_run = now.replace(minute=0, second=0, microsecond=0) + datetime.timedelta(hours=1)
    else:
        next_run = now.replace(minute=next_run_minute, second=0, microsecond=0)
    sleep_seconds = (next_run - now).total_seconds()
    print(f"  Sleeping {sleep_seconds:.0f}s until {next_run.strftime('%Y-%m-%d %H:%M:%S')} (4-minute interval)")
    time.sleep(sleep_seconds)


def wait_until_next_quarter_15min():
    """Sleep until the next quarter hour (XX:00, XX:15, XX:30, XX:45)."""
    now = datetime.datetime.now()
    current_minute = now.minute
    if current_minute < 15:
        next_run_minute = 15
    elif current_minute < 30:
        next_run_minute = 30
    elif current_minute < 45:
        next_run_minute = 45
    else:
        next_run = now.replace(minute=0, second=0, microsecond=0) + datetime.timedelta(hours=1)
        sleep_seconds = (next_run - now).total_seconds()
        print(f"  Sleeping {sleep_seconds:.0f}s until {next_run.strftime('%Y-%m-%d %H:%M:%S')} (next hour at :00)")
        time.sleep(sleep_seconds)
        return
    next_run = now.replace(minute=next_run_minute, second=0, microsecond=0)
    sleep_seconds = (next_run - now).total_seconds()
    print(f"  Sleeping {sleep_seconds:.0f}s until {next_run.strftime('%Y-%m-%d %H:%M:%S')} (quarter hour)")
    time.sleep(sleep_seconds)


def wait_until_next_quarter_1hour():
    """Sleep until the next hour at :30."""
    now = datetime.datetime.now()
    next_run = now.replace(minute=30, second=0, microsecond=0)
    if now >= next_run:
        next_run = next_run + datetime.timedelta(hours=1)
    sleep_seconds = (next_run - now).total_seconds()
    print(f"  Sleeping {sleep_seconds:.0f}s until {next_run.strftime('%Y-%m-%d %H:%M:%S')} (next hour at :30)")
    time.sleep(sleep_seconds)


async def wait_until_next_5min_boundary():
    """Sleep until time.time() % 300 == 0 (next 5-minute boundary)."""
    now_ts = time.time()
    next_boundary = (int(now_ts) // 300 + 1) * 300
    sleep_seconds = next_boundary - now_ts
    next_dt = datetime.datetime.fromtimestamp(next_boundary)
    print(f"  Sleeping {sleep_seconds:.0f}s until {next_dt.strftime('%Y-%m-%d %H:%M:%S')} (5-min boundary)")
    await asyncio.sleep(sleep_seconds)


async def run_monitor_cycle(at_mobiles=None):
    """Run one complete monitoring cycle: query, analyze, report, send."""
    print("\n" + "=" * 60)
    print(f"PROMETHEUS MONITOR CYCLE - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    try:
        # Step 1: Initialize client
        print("[1/6] Connecting to Prometheus...")
        client = PrometheusClient()

        # Step 2: Check alerts
        print("[2/6] Fetching alerts...")
        alerts_response = client.get_alerts()
        alert_report = check_alerts(alerts_response)
        print(f"  Active alerts: {alert_report['total_active']} (severity: {alert_report['severity']})")

        # Step 3: Query metrics
        print("[3/6] Running metric queries...")
        metrics = query_predefined_metrics(client)
        successful = sum(1 for v in metrics.values() if not isinstance(v, dict) or "error" not in v)
        print(f"  Queries completed: {successful}/{len(metrics)}")

        # Step 4: Check targets
        print("[4/6] Checking target health...")
        targets_response = client.get_targets()
        target_report = check_targets(targets_response)
        print(f"  Targets: {target_report['healthy_targets']} healthy, {target_report['unhealthy_targets']} down")

        # Step 5: AI analysis
        print("[5/6] Running AI analysis...")
        ai_analysis = analyze_alerts(alert_report, target_report, metrics)
        print(f"  AI severity: {ai_analysis.get('severity', 'N/A')}, risk: {ai_analysis.get('risk_level', 'N/A')}")
        print(f"  Summary: {ai_analysis.get('summary', 'N/A')}")

        # Step 6: Generate report and send
        print("[6/6] Generating report and sending to DingTalk...")
        report = generate_report(alert_report, target_report, metrics, ai_analysis)
        filepath = save_report_json(report)

        print(f"  Report saved: {filepath}")

        now = datetime.datetime.now()
        severity = report["severity"]
        message = f"[04:30] Check the K8s Status via Prometheus — Severity: {severity}"

        saved_msg_file = save_dingtalk_message(message)
        print(f"  DingTalk message saved: {saved_msg_file}")

        print(f"\n--- DingTalk Message ---\n{message}\n--- End Message ---\n")

        result = send_dingtalk(message, at_mobiles=at_mobiles)
        print(f"DingTalk response: {json.dumps(result, ensure_ascii=False)}")

        if result.get("errcode") == 0:
            print(f"\nSUCCESS - Severity: {severity}")
        else:
            print(f"\nDINGTALK SEND FAILED: {result.get('errmsg', result)}")

        return report

    except PrometheusAPIError as e:
        print(f"\nPROMETHEUS API ERROR: {e}")
        error_msg = (
            f"[SYSTEM_ERROR] Prometheus Monitor - API Connection Failed\n"
            f"Error: {e}"
        )
        try:
            send_dingtalk(error_msg)
        except Exception:
            print(f"Also failed to send error notification to DingTalk")
        return {"status": "ERROR", "error": str(e)}

    except Exception as e:
        print(f"\nUNEXPECTED ERROR: {e}")
        error_msg = (
            f"[SYSTEM_ERROR] Prometheus Monitor - Unexpected Error\n"
            f"Error: {e}"
        )
        try:
            send_dingtalk(error_msg)
        except Exception:
            pass
        return {"status": "ERROR", "error": str(e)}


async def main(cycles=1, mode="once", interval="15min", at_mobiles=None):
    """Run monitoring cycles.

    Args:
        cycles: Number of reports to generate (default 1)
        mode: "once" for single run, "continuous" for loop
        interval: "5min", "15min", or "1hour" for continuous mode
        at_mobiles: List of phone numbers to @mention
    """
    wait_funcs = {
        "5min": wait_until_next_quarter_5min,
        "15min": wait_until_next_quarter_15min,
        "1hour": wait_until_next_quarter_1hour,
    }
    wait_fn = wait_funcs.get(interval, wait_until_next_quarter_1hour)

    print("=" * 60)
    if mode == "continuous":
        print(f"PROMETHEUS MONITOR + DINGTALK ALERT - Continuous ({interval})")
    else:
        print(f"PROMETHEUS MONITOR + DINGTALK ALERT - {cycles} Report(s)")
    print("=" * 60)
    print(f"Start time: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    iteration = 0
    while True:
        iteration += 1
        result = await run_monitor_cycle(at_mobiles=at_mobiles)

        if result.get("status") == "ERROR":
            print(f"Cycle {iteration} encountered an error")
        else:
            print(f"Cycle {iteration} completed successfully")

        if mode == "once":
            if iteration >= cycles:
                break
        else:
            wait_fn()

    print("\n" + "=" * 60)
    print(f"TOTAL REPORTS: {iteration}")
    print("=" * 60)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Prometheus Monitor + DingTalk Alert")
    parser.add_argument("--cycles", type=int, default=1, help="Number of monitoring cycles")
    parser.add_argument("--mode", choices=["once", "continuous"], default="continuous", help="Run mode")
    parser.add_argument("--interval", choices=["5min", "15min", "1hour"], default="1hour", help="Interval for continuous mode")
    parser.add_argument("--at-mobiles", nargs="+", help="@mention by phone numbers")
    parser.add_argument("--at-john", action="store_true", help="@John (+852 91422926)")
    args = parser.parse_args()

    at_mobiles = list(args.at_mobiles or [])
    if args.at_john and "+85291422926" not in at_mobiles and "91422926" not in at_mobiles:
        at_mobiles.append("+85291422926")

    asyncio.run(main(cycles=args.cycles, mode=args.mode, interval=args.interval, at_mobiles=at_mobiles if at_mobiles else None))
