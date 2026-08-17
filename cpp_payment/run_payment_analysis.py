#!/usr/bin/env python3
"""CPP Payment Analysis — main entry point.

Collects payment metrics from Kibana/ES, runs AI analysis,
and optionally sends a DingTalk report.

Usage:
    python3 run_payment_analysis.py              # collect + AI + log
    python3 run_payment_analysis.py --send       # also send to DingTalk
    python3 run_payment_analysis.py --json       # output raw JSON to stdout
    python3 run_payment_analysis.py --no-ai      # skip AI analysis
"""

import argparse
import json
import logging
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from collector import collect_metrics
from analyzer import analyze_with_ai
from reporter import format_report, save_report, send_dingtalk
from db_storage import save_snapshot, query_history, compare_with_previous, get_trend_data

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("cpp_payment")


def main():
    parser = argparse.ArgumentParser(description="CPP Payment Analysis")
    parser.add_argument(
        "--send", action="store_true",
        help="Send report to DingTalk after analysis",
    )
    parser.add_argument(
        "--json", action="store_true", dest="output_json",
        help="Output raw metrics + AI result as JSON to stdout",
    )
    parser.add_argument(
        "--no-ai", action="store_true",
        help="Skip AI analysis (metrics only)",
    )
    parser.add_argument(
        "--no-db", action="store_true",
        help="Skip saving to PostgreSQL",
    )
    parser.add_argument(
        "--history", type=int, nargs="?", const=24,
        help="Show recent snapshot history (default: last 24h)",
    )
    parser.add_argument(
        "--trend", type=str,
        help="Show trend data for a metric (e.g. --trend err_12005124)",
    )
    args = parser.parse_args()

    # Handle --history flag (query mode, no collection)
    if args.history is not None:
        print(f"\n{'='*60}")
        print(f"  Recent Snapshot History (last {args.history}h)")
        print(f"{'='*60}")
        history = query_history(hours=args.history)
        if not history:
            print("  No snapshots found.")
        else:
            print(f"  {'Time':<20} {'OrderPay':>8} {'Comp':>8} {'Rej':>5} "
                  f"{'Pend':>6} {'12005':>7} {'00901':>7} {'CompT':>6} "
                  f"{'Errors':>7} {'Severity':<8}")
            print(f"  {'-'*96}")
            for row in history:
                rt = str(row['run_time'])[:19]
                print(f"  {rt:<20} {row['orderpay']:>8} {row['completed']:>8} "
                      f"{row['rejected']:>5} {row['pending']:>6} "
                      f"{row['err_12005124']:>7} {row['err_00000901']:>7} "
                      f"{row['compensate_total']:>6} {row['payment_errors']:>7} "
                      f"{row['ai_severity'] or 'N/A':<8}")
        return

    # Handle --trend flag (query mode, no collection)
    if args.trend:
        print(f"\n{'='*60}")
        print(f"  Trend: {args.trend} (last 24h)")
        print(f"{'='*60}")
        trend = get_trend_data(metric=args.trend, hours=24)
        if not trend:
            print("  No data found.")
        else:
            for t in trend:
                bar = '#' * min(t['value'] // 10, 60)
                print(f"  {t['run_time'][:19]}  {t['value']:>6}  {bar}")
        return

    logger.info("=" * 60)
    logger.info("CPP Payment Analysis — START")
    logger.info("=" * 60)

    # Step 1: Collect metrics
    logger.info("Step 1: Collecting metrics from Elasticsearch...")
    try:
        metrics = collect_metrics()
    except Exception as e:
        logger.error("Failed to collect metrics: %s", e, exc_info=True)
        sys.exit(1)

    logger.info(
        "  orderpay=%d, completed=%d, rejected=%d, pending=%d (%.1f%%)",
        metrics["orderpay"],
        metrics["completed"],
        metrics["rejected"],
        metrics["pending"],
        metrics["pending_ratio"] * 100,
    )
    logger.info(
        "  errors: 12005124=%d, 00000901=%d, eod=%d",
        metrics["errors"]["12005124"],
        metrics["errors"]["00000901"],
        metrics["errors"]["eod_limit_reached"],
    )
    logger.info(
        "  compensate: total=%d, final=%d",
        metrics["compensate"]["total"],
        metrics["compensate"]["final_state"],
    )
    logger.info(
        "  stuck_orders=%d, payment_errors=%d",
        metrics["stuck_orders"],
        metrics["payment_errors"]["total"],
    )

    # Step 2: AI analysis
    ai_result = {"severity": "unknown", "summary": "AI analysis skipped"}
    if not args.no_ai:
        logger.info("Step 2: Running AI analysis...")
        try:
            ai_result = analyze_with_ai(metrics)
            logger.info("  AI severity: %s", ai_result.get("severity", "?"))
            logger.info("  AI summary: %s", ai_result.get("summary", "N/A")[:100])
        except Exception as e:
            logger.error("AI analysis failed: %s", e, exc_info=True)
            ai_result = {"error": str(e), "severity": "unknown"}
    else:
        logger.info("Step 2: AI analysis skipped (--no-ai)")

    # Step 3: JSON output mode
    if args.output_json:
        output = {"metrics": metrics, "ai_analysis": ai_result}
        print(json.dumps(output, indent=2, ensure_ascii=False))
        logger.info("JSON output complete. Exiting.")
        return

    # Step 4: Compare with previous snapshot
    comparison = None
    try:
        comparison = compare_with_previous(metrics)
        if comparison.get("has_previous"):
            deltas = comparison["deltas"]
            logger.info(
                "  vs previous (%s): 12005124 %+d, compensate %+d, errors %+d",
                comparison["previous_time"][:19],
                deltas.get("err_12005124", 0),
                deltas.get("compensate_total", 0),
                deltas.get("payment_errors", 0),
            )
    except Exception as e:
        logger.warning("Comparison failed: %s", e)

    # Step 5: Save to PostgreSQL
    snapshot_id = None
    if not args.no_db:
        logger.info("Step 4: Saving to PostgreSQL...")
        try:
            snapshot_id = save_snapshot(metrics, ai_result)
            logger.info("  Saved snapshot id=%d", snapshot_id)
        except Exception as e:
            logger.warning("DB save failed: %s", e)

    # Step 6: Format and save report
    logger.info("Step 5: Formatting report...")
    report_text = format_report(metrics, ai_result)
    log_path = save_report(report_text, metrics, ai_result)
    logger.info("Report saved: %s", log_path)

    # Print report to stdout
    print()
    print(report_text)
    print()

    # Step 5: Send to DingTalk
    if args.send:
        logger.info("Step 4: Sending to DingTalk...")
        severity = ai_result.get("severity", "unknown")
        sent = send_dingtalk(report_text, severity=severity)
        if sent:
            logger.info("DingTalk report sent successfully")
        else:
            logger.warning("DingTalk report send failed or not configured")

    logger.info("=" * 60)
    logger.info("CPP Payment Analysis — DONE")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
