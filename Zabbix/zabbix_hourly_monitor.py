#!/usr/bin/env python3
"""
Zabbix Hourly Monitor — 03:00 cron job.

Captures the Zabbix Problem Dashboard screenshot, extracts DOM metrics,
captures 4 resource charts with smart cropping, runs AI analysis,
and sends a severity report to DingTalk.

Charts captured:
  - Host 10302 / Graph 3904
  - Host 10303 / Graph 3903
  - Host 10302 / Graph 3906
  - Host 10303 / Graph 3906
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
from config import ZABBIX_HOST, MEDIA_DIR, NAVIGATION_TIMEOUT, SPA_RENDER_WAIT

# Add parent dir for ai_analysis import
sys.path.insert(0, str(Path(__file__).parent.parent))
from ai_analysis import analyze_charts_with_ai

# Chart definitions
CHARTS = [
    {
        "url": f"{ZABBIX_HOST}/charts.php?page=1&groupid=0&hostid=10302&graphid=3904&action=showgraph",
        "name": "Host 10302 - Graph 3904",
    },
    {
        "url": f"{ZABBIX_HOST}/charts.php?page=1&groupid=0&hostid=10303&graphid=3903&action=showgraph",
        "name": "Host 10303 - Graph 3903",
    },
    {
        "url": f"{ZABBIX_HOST}/charts.php?page=1&groupid=0&hostid=10302&graphid=3906&action=showgraph",
        "name": "Host 10302 - Graph 3906",
    },
    {
        "url": f"{ZABBIX_HOST}/charts.php?page=1&groupid=0&hostid=10303&graphid=3906&action=showgraph",
        "name": "Host 10303 - Graph 3906",
    },
]

MEDIA_DIR.mkdir(parents=True, exist_ok=True)

# DingTalk sender path
DINGTALK_SENDER = str(Path(__file__).parent / "dingtalk_sender.py")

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
        print("Please ensure Zabbix authentication cookies are available (run auth refresh service)")
        sys.exit(1)


async def _get_chart_clip(page):
    """Find the chart bounding box via DOM for smart cropping."""
    bbox = await page.evaluate("""() => {
        // Find the chart image
        const img = document.querySelector('img[src*="chart"]');
        if (img) {
            const r = img.getBoundingClientRect();
            // Walk up to find the container that includes the title
            let container = img.closest('table, div.center');
            if (container) {
                const cr = container.getBoundingClientRect();
                return {x: Math.max(0, cr.x), y: Math.max(0, cr.y),
                        width: cr.width, height: cr.height};
            }
            // Fallback: image + title area only (no nav bar)
            return {x: Math.max(0, r.x), y: Math.max(0, r.y - 25),
                    width: r.width, height: r.height + 25};
        }
        return null;
    }""")
    return bbox if bbox and bbox.get("width", 0) > 50 else None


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


def generate_alert_report(timestamp, analysis, screenshot_path, chart_results, ai_notes=None):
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

        "chart_results": chart_results,
        "ai_notes": ai_notes,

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


def save_zabbix_analysis(report, analysis, chart_results, ai_notes=None):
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

    # Chart Results
    if chart_results:
        lines.append("\nChart Results:")
        for r in chart_results:
            status = "ERROR" if r.get("error") else "OK"
            lines.append(f"  {r.get('chart', 'Unknown')}: {status}")
            if r.get("path"):
                lines.append(f"    Screenshot: {os.path.basename(r['path'])}")
            if r.get("error"):
                lines.append(f"    Error: {r['error']}")
        lines.append("")

    # AI Analysis
    if ai_notes:
        lines.append("\nAI Analysis:")
        if isinstance(ai_notes, str):
            for line in ai_notes.strip().split("\n"):
                lines.append(f"  {line}")
        else:
            for key, val in ai_notes.items():
                lines.append(f"  {key}: {val}")
        lines.append("")

    with open(log_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Analysis saved to {log_file}")
    return str(log_file)


async def capture_and_analyze():
    """Main function to capture dashboard, charts, analyze, and report."""

    print("=" * 60)
    print("ZABBIX DASHBOARD HOURLY MONITORING TASK")
    print("=" * 60)

    # Load credentials (refresh auth if needed)
    auth_data = await load_or_refresh_auth()

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    all_screenshots = []  # (label, path) for AI analysis
    chart_results = []
    ai_notes = None

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={'width': 1920, 'height': 1080}
        )

        # Restore authentication
        await context.add_cookies(auth_data['cookies'])

        try:
            # --- Step 1: Dashboard capture ---
            print("\n[1/6] Loading Zabbix dashboard...")
            page = await context.new_page()
            await page.goto(
                f"{ZABBIX_HOST}/zabbix.php?action=dashboard.view&ddreset=1",
                wait_until='networkidle', timeout=120000
            )
            await asyncio.sleep(5)

            print("[2/6] Capturing dashboard screenshot...")
            os.makedirs(MEDIA_DIR, exist_ok=True)
            screenshot_path = str(MEDIA_DIR / f"zabbix_monitor_{timestamp}.png")
            await page.screenshot(path=screenshot_path, full_page=True)
            print(f"Saved: {os.path.basename(screenshot_path)}")
            all_screenshots.append(("Zabbix Problem Dashboard", screenshot_path))

            print("[3/6] Analyzing dashboard data (DOM)...")
            analysis = await analyze_dashboard_data(page)
            await page.close()

            # --- Step 2: Chart capture ---
            print(f"\n[4/6] Capturing {len(CHARTS)} resource charts...")
            for chart in CHARTS:
                chart_page = await context.new_page()
                try:
                    print(f"  - Loading {chart['name']}...")
                    await chart_page.goto(
                        chart["url"],
                        wait_until="networkidle",
                        timeout=NAVIGATION_TIMEOUT,
                    )
                    await asyncio.sleep(SPA_RENDER_WAIT)

                    chart_ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                    safe_name = chart["name"].replace(" ", "_").replace("-", "_")
                    chart_path = str(MEDIA_DIR / f"chart_{safe_name}_{chart_ts}.png")

                    # Smart crop
                    clip = await _get_chart_clip(chart_page)
                    if clip:
                        await chart_page.screenshot(path=chart_path, clip=clip)
                        print(f"    Saved (cropped): {os.path.basename(chart_path)} [{clip['width']}x{clip['height']}]")
                    else:
                        await chart_page.screenshot(path=chart_path, full_page=True)
                        print(f"    Saved (full page): {os.path.basename(chart_path)}")

                    all_screenshots.append((chart["name"], chart_path))
                    chart_results.append({"chart": chart["name"], "path": chart_path})
                except Exception as e:
                    print(f"    ERROR: {e}")
                    chart_results.append({"chart": chart["name"], "error": str(e)})
                finally:
                    await chart_page.close()

            # --- Step 3: AI analysis ---
            print("\n[5/6] Running AI analysis on dashboard + charts...")
            valid_screenshots = [(label, path) for label, path in all_screenshots if os.path.exists(path)]
            if valid_screenshots:
                try:
                    ai_result = analyze_charts_with_ai(valid_screenshots)
                    ai_notes = ai_result.get("text", None)
                    if ai_notes:
                        print("  AI analysis complete.")
                    else:
                        print("  AI returned no text output.")
                except Exception as e:
                    print(f"  AI analysis failed: {e}")
                    ai_notes = f"AI analysis error: {e}"
            else:
                print("  No valid screenshots for AI analysis.")

        except Exception as e:
            print(f"\nERROR: {e}")
            analysis = {
                "severity": "SYSTEM_ERROR",
                "metrics": {},
                "abnormalities": [],
                "details": [f"Capture error: {e}"],
                "error": str(e),
            }
            raise
        finally:
            await browser.close()

    # --- Step 4: Report & DingTalk ---
    print("\n[6/6] Generating report and sending DingTalk alert...")
    report = generate_alert_report(timestamp, analysis, screenshot_path, chart_results, ai_notes)

    # Save analysis to logs/
    try:
        save_zabbix_analysis(report, analysis, chart_results, ai_notes)
    except Exception as e:
        print(f"  Warning: Failed to save analysis: {e}")

    # Save report locally
    report_file = str(MEDIA_DIR / f"zabbix_monitor_report_{timestamp}.json")
    with open(report_file, 'w') as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f"Report saved: {os.path.basename(report_file)}")

    send_dingtalk_alert(report, screenshot_path)

    print("\n" + "=" * 60)
    print("MONITORING COMPLETE")
    print("=" * 60)

    return {
        "status": "COMPLETED",
        "severity": analysis["severity"],
        "abnormalities_count": len(analysis["abnormalities"]),
        "charts_captured": sum(1 for r in chart_results if "path" in r),
        "charts_failed": sum(1 for r in chart_results if "error" in r),
        "report_file": report_file,
        "screenshot": screenshot_path
    }


if __name__ == "__main__":
    print("Starting Zabbix Dashboard Hourly Monitor...")
    result = asyncio.run(capture_and_analyze())
    print("\nTask completed successfully!")
