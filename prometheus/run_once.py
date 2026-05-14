#!/usr/bin/env python3
"""
Prometheus Quick Run - Single monitoring cycle, no loop, optional DingTalk.
"""

import asyncio
import json
import datetime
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

# /log directory for AI responses
LOG_DIR = os.path.join(BASE_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)


def save_ai_responses(ai_analysis, alert_report, target_report, metrics):
    """Save AI analysis responses to project logs/ directory."""
    now = datetime.datetime.now()
    log_file = os.path.join(LOG_DIR, f"prometheus_ai_analysis_{now:%Y%m%d_%H%M%S}.txt")

    lines = [
        "=" * 60,
        "Prometheus K8s Monitor",
        f"Time: {now:%Y-%m-%d %H:%M:%S}",
        f"Severity: {ai_analysis.get('severity', 'UNKNOWN')}",
        f"Risk Level: {ai_analysis.get('risk_level', 'UNKNOWN')}",
        f"Source: {ai_analysis.get('source', 'unknown')}",
        "=" * 60,
    ]

    # AI summary and root cause
    summary = ai_analysis.get("summary", "")
    root_cause = ai_analysis.get("root_cause", "")
    if summary:
        lines.append(f"\nAI Summary:\n{summary}\n")
    if root_cause:
        lines.append(f"\nRoot Cause:\n{root_cause}\n")

    # Recommendations
    recs = ai_analysis.get("recommendations", [])
    if recs:
        lines.append("\nRecommendations:")
        for i, r in enumerate(recs, 1):
            lines.append(f"  {i}. {r}")
        lines.append("")

    # Affected services
    affected = ai_analysis.get("affected_services", [])
    if affected:
        lines.append(f"\nAffected Services: {', '.join(affected)}")

    # Offline targets
    offline = target_report.get("unhealthy_targets", 0)
    total = target_report.get("total_targets", 0)
    lines.append(f"\nTargets: {offline} offline out of {total}")
    down = target_report.get("down_targets", [])
    if down:
        for t in down:
            lines.append(f"  OFFLINE: {t['job']} @ {t['instance']} — {t.get('last_error', '')[:100]}")
        lines.append("")

    with open(log_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"  AI responses saved to {log_file}")
    return log_file


async def run_once(send_dingtalk=False, at_mobiles=None):
    """Run one monitoring cycle and print results."""
    print(f"\nPrometheus Quick Run - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    try:
        client = PrometheusClient()

        print("[1/4] Fetching alerts (REST /api/v1/alerts)...")
        alerts_response = client.get_alerts()
        alert_report = check_alerts(alerts_response)
        print(f"  Active: {alert_report['total_active']} | Severity: {alert_report['severity']}")
        if alert_report['active_alerts']:
            for a in alert_report['active_alerts'][:10]:
                print(f"    - {a.get('name', '?')} [{a.get('severity', '?')}] {a.get('instance', '')}")

        print("[2/4] Fetching targets (REST /api/v1/targets)...")
        targets_response = client.get_targets()
        target_report = check_targets(targets_response)
        offline = target_report['unhealthy_targets']
        print(f"  Total: {target_report['total_targets']} | Online: {target_report['healthy_targets']} | Offline: {offline}")
        if target_report.get('down_targets'):
            for t in target_report['down_targets']:
                print(f"    OFFLINE: {t['job']} @ {t['instance']} — {t.get('last_error', '')}")

        print("[3/4] Querying metrics...")
        metrics = query_predefined_metrics(client)
        ok = sum(1 for v in metrics.values() if not isinstance(v, dict) or "error" not in v)
        print(f"  Success: {ok}/{len(metrics)}")

        print("[4/4] AI analysis...")
        ai_analysis = analyze_alerts(alert_report, target_report, metrics)
        print(f"  Severity: {ai_analysis.get('severity', 'N/A')} | Risk: {ai_analysis.get('risk_level', 'N/A')}")
        print(f"  Summary: {ai_analysis.get('summary', 'N/A')}")

        # Save AI responses
        save_ai_responses(ai_analysis, alert_report, target_report, metrics)

        # Generate report
        report = generate_report(alert_report, target_report, metrics, ai_analysis)
        filepath = save_report_json(report)
        print(f"  Report saved: {filepath}")

        # Save targets data separately
        targets_file = os.path.join(os.path.join(BASE_DIR, "reports"), "targets_data.json")
        with open(targets_file, "w", encoding="utf-8") as f:
            json.dump(target_report, f, indent=2, ensure_ascii=False, default=str)
        print(f"  Targets data saved: {targets_file} ({target_report['unhealthy_targets']} offline)")

        if send_dingtalk:
            severity = report["severity"]
            message = f"[04:30] Check the K8s Status via Prometheus — Severity: {severity}"
            saved_file = save_dingtalk_message(message)
            print(f"  DingTalk message saved: {saved_file}")
            from prometheus.dingtalk_send import send_via_webhook
            result = send_via_webhook(message)
            if result.get("errcode") == 0:
                print("  DingTalk: sent OK")
            else:
                print(f"  DingTalk FAILED: {result.get('errmsg', result)}")

        print(f"\nOverall severity: {report['severity']}")
        return report

    except PrometheusAPIError as e:
        print(f"\nAPI ERROR: {e}")
        return {"status": "ERROR", "error": str(e)}
    except Exception as e:
        print(f"\nERROR: {e}")
        return {"status": "ERROR", "error": str(e)}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Quick single Prometheus monitoring run")
    parser.add_argument("--dingtalk", action="store_true", help="Also send to DingTalk")
    parser.add_argument("--at-mobiles", nargs="+", help="@mention by phone numbers")
    parser.add_argument("--at-john", action="store_true", help="@John (+852 91422926)")
    args = parser.parse_args()

    at_mobiles = list(args.at_mobiles or [])
    if args.at_john and "+85291422926" not in at_mobiles and "91422926" not in at_mobiles:
        at_mobiles.append("+85291422926")

    result = asyncio.run(run_once(send_dingtalk=args.dingtalk, at_mobiles=at_mobiles if at_mobiles else None))
    sys.exit(0 if result.get("status") != "ERROR" else 1)
