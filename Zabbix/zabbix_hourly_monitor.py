#!/usr/bin/env python3
"""
Zabbix Hourly Monitor - Automated Problem Detection and Alerting

This script:
1. Logs into Zabbix using saved authentication cookies
2. Captures the Zabbix dashboard screenshot
3. Analyzes the dashboard data for abnormal situations (problem table, severity counts, problem hosts)
4. Sends formatted alert report to DingTalk via webhook
"""

import asyncio
from playwright.async_api import async_playwright
import json
import datetime
import os
import sys
from pathlib import Path

# Add the Zabbix directory to the path to import our modules
sys.path.insert(0, str(Path(__file__).parent))

from zabbix_auth_manager import ZabbixAuthManager

# Configuration
ZABBIX_URL = "https://zabbix001.sscp.mtr.com.hk/"
BASE_DIR = str(Path(__file__).resolve().parent.parent)
ZABBIX_DIR = f"{BASE_DIR}/Zabbix"
AUTH_COOKIE_FILE = f"{ZABBIX_DIR}/zabbix_auth_cookies.json"
SCREENSHOT_DIR = f"{ZABBIX_DIR}/media"
DINGTALK_SENDER = f"{ZABBIX_DIR}/dingtalk_sender.py"

# Thresholds for anomaly detection
THRESHOLDS = {
    "disaster": 1,
    "high": 3,
    "average": 5,
}


async def load_or_refresh_auth():
    """Load authentication cookies, refreshing if needed"""
    try:
        manager = ZabbixAuthManager()
        return await manager.ensure_fresh_auth()
    except Exception as e:
        print(f"Error: {e}")
        print(f"Please ensure Zabbix authentication cookies are available (run auth refresh service)")
        sys.exit(1)


async def analyze_dashboard_data(page):
    """Extract and analyze dashboard metrics from Zabbix page DOM (async)"""
    analysis = {
        "timestamp": datetime.datetime.now().isoformat(),
        "metrics": {},
        "abnormalities": [],
        "severity": "NORMAL",
        "details": []
    }

    try:
        dom_data = await page.evaluate('''() => {
            const data = {
                problem_rows: [],
                severity_counts: {
                    disaster: 0,
                    high: 0,
                    average: 0,
                    warning: 0
                },
                problem_hosts: [],
                red_hosts: []
            };

            // Extract problem table rows
            document.querySelectorAll('.problem-table tbody tr').forEach(row => {
                const cells = Array.from(row.querySelectorAll('td')).map(td => td.innerText.trim());
                data.problem_rows.push(cells);
            });

            // Count severity indicators by CSS class
            document.querySelectorAll('.status-disaster-bg').forEach(el => {
                data.severity_counts.disaster++;
            });
            document.querySelectorAll('.status-high-bg').forEach(el => {
                data.severity_counts.high++;
            });
            document.querySelectorAll('.status-average-bg').forEach(el => {
                data.severity_counts.average++;
            });
            document.querySelectorAll('.status-warning-bg').forEach(el => {
                data.severity_counts.warning++;
            });

            // Extract problem hosts
            document.querySelectorAll('.problem-hosts tbody tr').forEach(row => {
                const cells = Array.from(row.querySelectorAll('td')).map(td => td.innerText.trim());
                data.problem_hosts.push(cells);
            });

            // Extract red hosts from select options
            document.querySelectorAll('select option.red').forEach(option => {
                data.red_hosts.push(option.innerText.trim());
            });

            return data;
        }''')

        severity = dom_data.get("severity_counts", {})
        disaster_count = severity.get("disaster", 0)
        high_count = severity.get("high", 0)
        average_count = severity.get("average", 0)
        warning_count = severity.get("warning", 0)

        problem_row_count = len(dom_data.get("problem_rows", []))
        problem_host_count = len(dom_data.get("problem_hosts", []))
        red_host_count = len(dom_data.get("red_hosts", []))

        analysis["metrics"] = {
            "disaster_count": disaster_count,
            "high_count": high_count,
            "average_count": average_count,
            "warning_count": warning_count,
            "total_problem_rows": problem_row_count,
            "total_problem_hosts": problem_host_count,
            "red_hosts_count": red_host_count,
        }

        # Check for abnormalities against thresholds
        if disaster_count >= THRESHOLDS["disaster"]:
            analysis["abnormalities"].append({
                "type": "DISASTER_ALERTS",
                "metric": "Disaster Severity Problems",
                "value": disaster_count,
                "threshold": THRESHOLDS["disaster"],
                "message": f"DISASTER ALERTS: {disaster_count} disaster-level problems detected (threshold: {THRESHOLDS['disaster']})"
            })
            analysis["severity"] = "CRITICAL"

        if high_count >= THRESHOLDS["high"]:
            analysis["abnormalities"].append({
                "type": "HIGH_ALERTS",
                "metric": "High Severity Problems",
                "value": high_count,
                "threshold": THRESHOLDS["high"],
                "message": f"HIGH ALERTS: {high_count} high-severity problems detected (threshold: {THRESHOLDS['high']})"
            })
            if analysis["severity"] != "CRITICAL":
                analysis["severity"] = "WARNING"

        if average_count >= THRESHOLDS["average"]:
            analysis["abnormalities"].append({
                "type": "AVERAGE_ALERTS",
                "metric": "Average Severity Problems",
                "value": average_count,
                "threshold": THRESHOLDS["average"],
                "message": f"AVERAGE ALERTS: {average_count} average-severity problems detected (threshold: {THRESHOLDS['average']})"
            })
            if analysis["severity"] == "NORMAL":
                analysis["severity"] = "WARNING"

        if problem_host_count > 0:
            analysis["abnormalities"].append({
                "type": "PROBLEM_HOSTS",
                "metric": "Problem Hosts",
                "value": problem_host_count,
                "threshold": 0,
                "message": f"PROBLEM HOSTS: {problem_host_count} hosts with active problems"
            })
            if analysis["severity"] == "NORMAL":
                analysis["severity"] = "WARNING"

        if red_host_count > 0:
            analysis["details"].append(f"Red hosts ({red_host_count}): {', '.join(dom_data.get('red_hosts', [])[:10])}")

        # Add problem host details
        if problem_host_count > 0:
            for host_row in dom_data.get("problem_hosts", [])[:5]:
                analysis["details"].append(f"  Problem host: {' | '.join(host_row)}")

        if not analysis["abnormalities"]:
            analysis["severity"] = "NORMAL"

    except Exception as e:
        analysis["error"] = str(e)
        analysis["details"].append(f"Analysis error: {e}")

    return analysis


async def capture_and_analyze():
    """Main function to capture screenshot and analyze dashboard"""

    print("=" * 60)
    print("ZABBIX DASHBOARD HOURLY MONITORING TASK")
    print("=" * 60)

    # Load credentials (refresh auth if needed)
    auth_data = await load_or_refresh_auth()

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={'width': 1920, 'height': 1080}
        )

        # Restore authentication
        await context.add_cookies(auth_data['cookies'])
        page = await context.new_page()

        try:
            print("\n[1/5] Loading Zabbix dashboard...")
            await page.goto(f"{ZABBIX_URL}zabbix.php?action=dashboard.view&ddreset=1", wait_until='networkidle', timeout=120000)
            await asyncio.sleep(5)

            print("[2/5] Capturing screenshot...")
            os.makedirs(SCREENSHOT_DIR, exist_ok=True)
            screenshot_path = f"{SCREENSHOT_DIR}/zabbix_monitor_{timestamp}.png"
            await page.screenshot(path=screenshot_path, full_page=True)
            print(f"Saved: {os.path.basename(screenshot_path)}")

            print("[3/5] Analyzing dashboard data...")
            analysis = await analyze_dashboard_data(page)

            print("[4/5] Generating alert report...")
            report = generate_alert_report(timestamp, analysis, screenshot_path)

            # Save analysis to /log
            try:
                save_zabbix_analysis(report, analysis)
            except Exception as e:
                print(f"  Warning: Failed to save analysis: {e}")

            # Save report locally
            report_file = f"{SCREENSHOT_DIR}/zabbix_monitor_report_{timestamp}.json"
            with open(report_file, 'w') as f:
                json.dump(report, f, indent=2, ensure_ascii=False)
            print(f"Report saved: {os.path.basename(report_file)}")

            print("[5/5] Sending alert to DingTalk...")
            send_dingtalk_alert(report, screenshot_path)

            print("\n" + "=" * 60)
            print("MONITORING COMPLETE")
            print("=" * 60)

            return {
                "status": "COMPLETED",
                "severity": analysis["severity"],
                "abnormalities_count": len(analysis["abnormalities"]),
                "report_file": report_file,
                "screenshot": screenshot_path
            }

        except Exception as e:
            print(f"\nERROR: {e}")
            error_report = {
                "timestamp": datetime.datetime.now().isoformat(),
                "status": "ERROR",
                "error": str(e),
                "severity": "SYSTEM_ERROR"
            }
            os.makedirs(SCREENSHOT_DIR, exist_ok=True)
            with open(f"{SCREENSHOT_DIR}/zabbix_error_{timestamp}.json", 'w') as f:
                json.dump(error_report, f)
            raise
        finally:
            await browser.close()


def generate_alert_report(timestamp, analysis, screenshot_path):
    """Generate formatted alert report"""

    severity_emoji = {
        "NORMAL": "OK",
        "WARNING": "WARNING",
        "CRITICAL": "CRITICAL",
        "SYSTEM_ERROR": "ERROR"
    }.get(analysis.get("severity"), "UNKNOWN")

    report = {
        "monitoring_id": f"ZABBIX_MONITOR_{timestamp}",
        "timestamp": timestamp,
        "datetime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
        "dashboard_name": "Zabbix Problem Dashboard",
        "severity": analysis.get("severity", "UNKNOWN"),
        "severity_emoji": severity_emoji,

        "metrics": analysis.get("metrics", {}),

        "abnormalities": analysis.get("abnormalities", []),
        "abnormality_messages": [a["message"] for a in analysis.get("abnormalities", [])],

        "analysis_details": analysis.get("details", []),
        "errors": analysis.get("error", None),

        "files": {
            "screenshot": screenshot_path,
            "report": f"zabbix_monitor_report_{timestamp}.json"
        },

        "next_check": (datetime.datetime.now() + datetime.timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S CST")
    }

    return report


def send_dingtalk_alert(report, screenshot_path):
    """Save alert to /log/ding_send_{MM}_{DD}_{HH}.txt"""
    now = datetime.datetime.now()
    severity = report["severity"]

    message_content = f"[03:00] Check the Oracle FRA Resources via Zabbix— Severity: {severity}"

    sys.path.insert(0, os.path.dirname(DINGTALK_SENDER))
    import importlib.util
    spec = importlib.util.spec_from_file_location("dingtalk_sender", DINGTALK_SENDER)
    dingtalk_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dingtalk_module)

    result = dingtalk_module.send_via_webhook(message_content)
    print(f"Log saved: {result}")
    return result


def save_zabbix_analysis(report, analysis):
    """Save Zabbix analysis responses to project logs/ directory."""
    log_dir = Path(__file__).parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    now = datetime.datetime.now()
    log_file = log_dir / f"zabbix_analysis_{now:%Y%m%d_%H%M%S}.txt"

    lines = [
        "=" * 60,
        "Zabbix Monitor",
        f"Time: {report.get('datetime', 'N/A')}",
        f"Severity: {report.get('severity', 'UNKNOWN')}",
        "=" * 60,
    ]

    # Metrics
    metrics = analysis.get("metrics", {})
    if metrics:
        lines.append("\nMetrics:")
        for k, v in metrics.items():
            lines.append(f"  {k}: {v}")
        lines.append("")

    # Abnormalities
    abns = analysis.get("abnormalities", [])
    if abns:
        lines.append("\nAbnormalities:")
        for a in abns:
            lines.append(f"  - [{a['type']}] {a['message']}")
        lines.append("")
    else:
        lines.append("\nNo abnormalities detected.\n")

    # Details
    details = analysis.get("details", [])
    if details:
        lines.append("\nDetails:")
        for d in details:
            lines.append(f"  {d}")
        lines.append("")

    with open(log_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Analysis saved to {log_file}")
    return str(log_file)


if __name__ == "__main__":
    print("Starting Zabbix Dashboard Hourly Monitor...")
    result = asyncio.run(capture_and_analyze())
    print("\nTask completed successfully!")
