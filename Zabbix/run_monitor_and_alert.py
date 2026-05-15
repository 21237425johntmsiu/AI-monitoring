#!/usr/bin/env python3
"""
Zabbix Monitor + DingTalk Alert - Combined Script
1. Login to Zabbix and capture fresh auth cookies
2. Access Zabbix Global View Dashboard
3. Analyze dashboard data (problems, severity counts, problem hosts)
4. Send report to DingTalk group
"""

import asyncio
from playwright.async_api import async_playwright
import json
import datetime
import time
import os
import sys
import dashscope
from dotenv import load_dotenv
from pathlib import Path
import shutil

sys.path.insert(0, str(Path(__file__).parent))

from config import (
    MEDIA_DIR,
    ZABBIX_DASHBOARD,
    THRESHOLDS,
    NAVIGATION_TIMEOUT,
    SPA_RENDER_WAIT,
    AUTH_WAIT,
)
from dingtalk_sender import send_via_webhook
from zabbix_auth_manager import ZabbixAuthManager

env_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "env.txt")
if not os.path.exists(env_file_path):
    env_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dingTalk", "env.txt")

load_dotenv(env_file_path)

_dashscope_api_key = os.getenv("DASHSCOPE_API_KEY")
if not _dashscope_api_key:
    raise RuntimeError("DASHSCOPE_API_KEY environment variable is not set")
dashscope.api_key = _dashscope_api_key

sys.path.insert(0, str(Path(__file__).parent.parent))
from ai_analysis import analyze_dashboard_with_ai

DASHBOARDS = {
    "global_view": {
        "url": ZABBIX_DASHBOARD,
        "name": "Global View Dashboard",
        "report_title": "Zabbix Global View Monitor Report",
    }
}

MEDIA_DIR.mkdir(parents=True, exist_ok=True)


def wait_until_next_hour_interval():
    """Sleep until the next hour (XX:00)."""
    now = datetime.datetime.now()

    next_run = now.replace(minute=0, second=0, microsecond=0) + datetime.timedelta(hours=1)

    sleep_seconds = (next_run - now).total_seconds()
    print(f"  Sleeping {sleep_seconds:.0f}s until {next_run.strftime('%Y-%m-%d %H:%M:%S')} (1-hour interval)")
    time.sleep(sleep_seconds)


def cleanup_old_media_files(media_dir, days_to_keep=1):
    """Clean up media files older than specified days."""
    print(f"\nCleaning up media files older than {days_to_keep} day(s)...")
    current_time = datetime.datetime.now()
    deleted_count = 0
    total_size_deleted = 0

    for filename in os.listdir(media_dir):
        file_path = os.path.join(media_dir, filename)
        file_time = datetime.datetime.fromtimestamp(os.path.getmtime(file_path))
        age_in_days = (current_time - file_time).days

        if age_in_days >= days_to_keep:
            try:
                file_size = os.path.getsize(file_path)
                if os.path.isfile(file_path):
                    os.remove(file_path)
                    print(f"  Deleted: {filename} ({age_in_days} days old)")
                elif os.path.isdir(file_path):
                    shutil.rmtree(file_path)
                    print(f"  Deleted directory: {filename} ({age_in_days} days old)")

                deleted_count += 1
                total_size_deleted += file_size
            except Exception as e:
                print(f"  Error deleting {filename}: {str(e)}")

    print(f"Cleanup complete: {deleted_count} files deleted, {total_size_deleted:,} bytes freed")
    return deleted_count, total_size_deleted


async def login_and_capture_auth():
    """Login to Zabbix and capture auth cookies.

    Delegates to ZabbixAuthManager.refresh_auth() to avoid duplication.
    Returns (success: bool, url_or_error: str) for backward compatibility.
    """
    print("\n" + "=" * 60)
    print("STEP 1: Logging into Zabbix...")
    print("=" * 60)

    try:
        manager = ZabbixAuthManager()
        auth_data = await manager.refresh_auth()
        final_url = auth_data["session_info"]["url"]
        logged_in = "login" not in final_url.lower() or "dashboard" in final_url.lower()
        print(f"   Login status: {'SUCCESS' if logged_in else 'MAY NEED MANUAL INTERVENTION'}")
        return logged_in, final_url
    except Exception as e:
        print(f"   ERROR: {e}")
        return False, str(e)


async def extract_metrics(page):
    """Extract metrics from Zabbix dashboard page via DOM selectors."""
    metrics = {
        "timestamp": datetime.datetime.now().isoformat(),
        "values": {},
        "abnormalities": [],
        "raw_data": None,
    }

    try:
        dashboard_data = await page.evaluate("""() => {
            const data = {
                problem_rows: [],
                severity_counts: {
                    disaster: 0,
                    high: 0,
                    average: 0,
                    warning: 0,
                },
                problem_hosts: [],
                red_hosts: [],
                page_text: '',
                headings: [],
                tables: [],
                alerts: [],
            };

            // Extract problem table rows
            document.querySelectorAll('.problem-table tbody tr').forEach(row => {
                const cells = [];
                row.querySelectorAll('td').forEach(td => {
                    cells.push(td.innerText.trim());
                });
                if (cells.length > 0) {
                    data.problem_rows.push(cells);
                }
            });

            // Count severity indicators by CSS class
            data.severity_counts.disaster = document.querySelectorAll('.status-disaster-bg').length;
            data.severity_counts.high = document.querySelectorAll('.status-high-bg').length;
            data.severity_counts.average = document.querySelectorAll('.status-average-bg').length;
            data.severity_counts.warning = document.querySelectorAll('.status-warning-bg').length;

            // Extract problem hosts
            document.querySelectorAll('.problem-hosts tbody tr').forEach(row => {
                const cells = [];
                row.querySelectorAll('td').forEach(td => {
                    cells.push(td.innerText.trim());
                });
                if (cells.length > 0) {
                    data.problem_hosts.push(cells);
                }
            });

            // Extract red hosts from dropdown
            document.querySelectorAll('select option.red').forEach(option => {
                data.red_hosts.push(option.innerText.trim());
            });

            // Get page text for fallback
            data.page_text = document.body.innerText.substring(0, 5000);

            // Extract headings
            document.querySelectorAll('h1, h2, h3, h4, h5, h6').forEach(h => {
                data.headings.push(h.innerText.trim());
            });

            // Extract table summaries
            document.querySelectorAll('table').forEach((table, idx) => {
                const rows = table.querySelectorAll('tbody tr').length;
                const headers = [];
                table.querySelectorAll('thead th').forEach(th => {
                    headers.push(th.innerText.trim());
                });
                if (rows > 0) {
                    data.tables.push({
                        index: idx,
                        headers: headers,
                        row_count: rows,
                    });
                }
            });

            // Look for alert-like text in targeted containers
            document.querySelectorAll('.problem-table, .dashbrd-widget, .msg-bad, .msg-good, .warning, .alert, [class*="status-disaster"], [class*="status-high"]').forEach(el => {
                const text = el.innerText?.trim() || '';
                if (text && (text.toLowerCase().includes('disaster') ||
                             text.toLowerCase().includes('high') ||
                             text.toLowerCase().includes('not classified'))) {
                    data.alerts.push(text.substring(0, 200));
                }
            });

            return data;
        }""")

        metrics["raw_data"] = dashboard_data

        disaster_count = dashboard_data.get("severity_counts", {}).get("disaster", 0)
        high_count = dashboard_data.get("severity_counts", {}).get("high", 0)
        average_count = dashboard_data.get("severity_counts", {}).get("average", 0)
        warning_count = dashboard_data.get("severity_counts", {}).get("warning", 0)

        total_problems = len(dashboard_data.get("problem_rows", []))
        problem_hosts = [
            row[0] if len(row) > 0 else "unknown"
            for row in dashboard_data.get("problem_hosts", [])
        ]
        red_hosts = dashboard_data.get("red_hosts", [])

        metrics["values"] = {
            "disaster_count": disaster_count,
            "high_count": high_count,
            "average_count": average_count,
            "warning_count": warning_count,
            "total_problems": total_problems,
            "problem_hosts": problem_hosts,
            "red_hosts": red_hosts,
            "total_abnormal": disaster_count + high_count + average_count + warning_count,
        }

        if disaster_count >= THRESHOLDS.get("disaster", 1):
            metrics["abnormalities"].append({
                "type": "DISASTER_PROBLEMS",
                "value": disaster_count,
                "threshold": THRESHOLDS["disaster"],
                "message": f"DISASTER: {disaster_count} disaster-level problems detected (threshold: {THRESHOLDS['disaster']})",
            })

        if high_count >= THRESHOLDS.get("high", 3):
            metrics["abnormalities"].append({
                "type": "HIGH_PROBLEMS",
                "value": high_count,
                "threshold": THRESHOLDS["high"],
                "message": f"HIGH: {high_count} high-severity problems detected (threshold: {THRESHOLDS['high']})",
            })

        if average_count >= THRESHOLDS.get("average", 5):
            metrics["abnormalities"].append({
                "type": "AVERAGE_PROBLEMS",
                "value": average_count,
                "threshold": THRESHOLDS["average"],
                "message": f"AVERAGE: {average_count} average-severity problems detected (threshold: {THRESHOLDS['average']})",
            })

        if warning_count >= THRESHOLDS.get("warning", 10):
            metrics["abnormalities"].append({
                "type": "WARNING_PROBLEMS",
                "value": warning_count,
                "threshold": THRESHOLDS["warning"],
                "message": f"WARNING: {warning_count} warning-level problems detected (threshold: {THRESHOLDS['warning']})",
            })

        if problem_hosts and THRESHOLDS.get("problem_hosts_any", True):
            metrics["abnormalities"].append({
                "type": "PROBLEM_HOSTS",
                "value": len(problem_hosts),
                "threshold": 0,
                "message": f"PROBLEM HOSTS: {len(problem_hosts)} hosts with active problems: {', '.join(problem_hosts[:5])}{'...' if len(problem_hosts) > 5 else ''}",
            })

        if red_hosts:
            metrics["abnormalities"].append({
                "type": "RED_HOSTS",
                "value": len(red_hosts),
                "threshold": 0,
                "message": f"RED HOSTS: {len(red_hosts)} hosts marked red in dropdown: {', '.join(red_hosts[:5])}{'...' if len(red_hosts) > 5 else ''}",
            })

        if disaster_count > 0:
            metrics["severity"] = "DISASTER"
        elif high_count > 0:
            metrics["severity"] = "HIGH"
        elif average_count > 0:
            metrics["severity"] = "AVERAGE"
        elif warning_count > 0:
            metrics["severity"] = "WARNING"
        else:
            metrics["severity"] = "NORMAL"

    except Exception as e:
        metrics["error"] = str(e)
        metrics["severity"] = "UNKNOWN"

    return metrics


async def analyze_dashboard_image_components(page, timestamp):
    """Analyze all components of the Zabbix dashboard and save to txt file."""
    try:
        dashboard_analysis = await page.evaluate("""() => {
            const analysis = {
                page_title: document.title,
                headings: [],
                metrics: [],
                panels: [],
                tables: [],
                alerts: [],
                problem_summary: [],
            };

            // Extract headings
            document.querySelectorAll('h1, h2, h3, h4, h5, h6, .dashboard-page-name, .widget-header').forEach(el => {
                analysis.headings.push({
                    tag: el.tagName,
                    text: (el.innerText || '').trim(),
                    classes: Array.from(el.classList).join(' '),
                });
            });

            // Extract severity indicator panels
            document.querySelectorAll('.status-disaster-bg, .status-high-bg, .status-average-bg, .status-warning-bg, .status-info-bg, .status-not_classified-bg').forEach(el => {
                analysis.metrics.push({
                    type: 'severity_indicator',
                    text: (el.innerText || '').trim(),
                    classes: Array.from(el.classList).join(' '),
                });
            });

            // Extract panels/widgets
            document.querySelectorAll('.dashbrd-widget, .panel').forEach((panel, idx) => {
                const titleEl = panel.querySelector('.widget-header, .panel-title, h3, h4');
                analysis.panels.push({
                    id: idx,
                    title: (titleEl?.innerText || 'Unknown Widget').trim(),
                    classes: Array.from(panel.classList).join(' '),
                });
            });

            // Extract table data
            document.querySelectorAll('table').forEach(table => {
                const rows = [];
                const headers = [];

                table.querySelectorAll('thead th').forEach(th => {
                    headers.push((th.innerText || '').trim());
                });

                table.querySelectorAll('tbody tr').forEach(row => {
                    const rowData = [];
                    row.querySelectorAll('td').forEach(cell => {
                        rowData.push((cell.innerText || '').trim());
                    });
                    if (rowData.length > 0) rows.push(rowData);
                });

                if (headers.length > 0 || rows.length > 0) {
                    analysis.tables.push({
                        headers: headers,
                        rows: rows,
                        row_count: rows.length,
                    });
                }
            });

            // Extract problem summary from problem table
            document.querySelectorAll('.problem-table tbody tr').forEach(row => {
                const cells = [];
                row.querySelectorAll('td').forEach(td => {
                    cells.push((td.innerText || '').trim());
                });
                if (cells.length > 0) {
                    analysis.problem_summary.push(cells);
                }
            });

            // Extract alert-like content
            document.querySelectorAll('.msg-bad, .msg-good, .warning, .alert').forEach(el => {
                analysis.alerts.push({
                    text: (el.innerText || '').trim(),
                    classes: Array.from(el.classList).join(' '),
                });
            });

            return analysis;
        }""")

        txt_file_path = str(MEDIA_DIR / f"zabbix_dashboard_analysis_{timestamp}.txt")

        with open(txt_file_path, "w", encoding="utf-8") as f:
            f.write("ZABBIX DASHBOARD ANALYSIS REPORT\n")
            f.write("=" * 50 + "\n")
            f.write(f"Analysis Timestamp: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"Page Title: {dashboard_analysis['page_title']}\n\n")

            f.write("HEADINGS FOUND:\n")
            f.write("-" * 20 + "\n")
            for heading in dashboard_analysis["headings"]:
                f.write(f"- {heading['tag']}: {heading['text']}\n")
            f.write("\n")

            f.write("SEVERITY INDICATORS:\n")
            f.write("-" * 20 + "\n")
            for metric in dashboard_analysis["metrics"]:
                f.write(f"- [{metric['classes']}]: {metric['text']}\n")
            f.write("\n")

            f.write("WIDGETS/PANELS:\n")
            f.write("-" * 20 + "\n")
            for panel in dashboard_analysis["panels"]:
                f.write(f"- {panel['title']} (ID: {panel['id']})\n")
            f.write("\n")

            f.write("TABLES:\n")
            f.write("-" * 20 + "\n")
            for i, table in enumerate(dashboard_analysis["tables"]):
                f.write(f"Table {i + 1}: {table['row_count']} rows\n")
                if table["headers"]:
                    f.write(f"  Headers: {', '.join(table['headers'])}\n")
                f.write("\n")

            f.write("PROBLEM SUMMARY:\n")
            f.write("-" * 20 + "\n")
            for row in dashboard_analysis["problem_summary"][:20]:
                f.write(f"- {' | '.join(row)}\n")
            f.write("\n")

            f.write("ALERTS/WARNINGS:\n")
            f.write("-" * 20 + "\n")
            for alert in dashboard_analysis["alerts"]:
                f.write(f"- {alert['text']}\n")
            f.write("\n")

        print(f"   Dashboard analysis saved: {os.path.basename(txt_file_path)}")
        return txt_file_path

    except Exception as e:
        print(f"   Error analyzing dashboard components: {e}")
        return None


async def process_all_dashboards():
    """Process all dashboards using a single browser instance."""
    print("\n" + "=" * 60)
    print("STEP 2: Processing All Dashboards...")
    print("=" * 60)

    try:
        manager = ZabbixAuthManager()
        auth_data = await manager.ensure_fresh_auth()
    except Exception as e:
        print(f"ERROR: Could not load or refresh auth tokens: {e}")
        return {
            key: {"status": "ERROR", "error": str(e), "severity": "SYSTEM_ERROR"}
            for key in DASHBOARDS
        }

    dashboard_data = {}

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--no-first-run",
                "--no-zygote",
            ],
        )
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={"width": 1920, "height": 1080},
        )
        await context.add_cookies(auth_data["cookies"])

        try:
            for dashboard_key in DASHBOARDS:
                print(f"\n--- Processing: {DASHBOARDS[dashboard_key]['name']} ---")
                dashboard_config = DASHBOARDS[dashboard_key]
                dashboard_url = dashboard_config["url"]

                page = await context.new_page()

                try:
                    print(f"[1/3] Navigating to {dashboard_config['name']}...")
                    await page.goto(dashboard_url, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT)
                    print("   Waiting for dashboard to render...")
                    await page.wait_for_load_state("networkidle", timeout=NAVIGATION_TIMEOUT)
                    await asyncio.sleep(SPA_RENDER_WAIT)

                    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                    screenshot_path = str(MEDIA_DIR / f"{dashboard_key}_{ts}.png")
                    await page.screenshot(path=screenshot_path, full_page=True)
                    print(f"   Screenshot saved: {os.path.basename(screenshot_path)}")

                    await analyze_dashboard_image_components(page, ts)

                    print("[2/3] Extracting DOM metrics...")
                    dom_analysis = await extract_metrics(page)

                    dashboard_data[dashboard_key] = {
                        "screenshot_path": screenshot_path,
                        "dom_analysis": dom_analysis,
                        "timestamp": ts,
                        "dashboard_config": dashboard_config,
                    }
                    print(f"   OK {dashboard_config['name']} captured successfully")

                except Exception as e:
                    print(f"   ERROR capturing {dashboard_config['name']}: {e}")
                    dashboard_data[dashboard_key] = {
                        "error": str(e),
                        "dom_analysis": {"severity": "UNKNOWN", "values": {}},
                        "timestamp": datetime.datetime.now().strftime("%Y%m%d_%H%M%S"),
                        "dashboard_config": dashboard_config,
                    }
                finally:
                    await page.close()

        finally:
            await browser.close()

    print("\n[3/3] Running AI analysis on all dashboards...")
    reports = {}

    for dashboard_key, data in dashboard_data.items():
        if "error" in data:
            reports[dashboard_key] = {
                "status": "ERROR",
                "error": data["error"],
                "timestamp": data["timestamp"],
                "severity": "SYSTEM_ERROR",
                "dashboard_name": data["dashboard_config"]["name"],
                "report_title": data["dashboard_config"].get("report_title", "Zabbix Monitor Report"),
            }
            continue

        screenshot_path = data["screenshot_path"]
        dom_analysis = data["dom_analysis"]
        ts = data["timestamp"]
        dashboard_config = data["dashboard_config"]

        print(f"  Analyzing {dashboard_config['name']}...")
        ai_result = await asyncio.to_thread(analyze_dashboard_with_ai, screenshot_path, analysis_type="standard")
        print(f"   AI result: severity={ai_result.get('severity', 'UNKNOWN')}")

        analysis = {
            "timestamp": datetime.datetime.now().isoformat(),
            "values": ai_result if "error" not in ai_result else dom_analysis.get("values", {}),
            "abnormalities": dom_analysis.get("abnormalities", []),
            "severity": ai_result.get("severity", dom_analysis.get("severity", "UNKNOWN")),
            "ai_notes": ai_result.get("notes", ""),
            "dashboard_key": dashboard_key,
            "dashboard_name": dashboard_config["name"],
            "report_title": dashboard_config.get("report_title", "Zabbix Monitor Report"),
        }
        if "error" in ai_result:
            analysis["ai_error"] = ai_result["error"]

        if "abnormalities" in ai_result and isinstance(ai_result["abnormalities"], list):
            for msg in ai_result["abnormalities"]:
                analysis["abnormalities"].append({
                    "type": "AI_DETECTED",
                    "value": 0,
                    "threshold": 0,
                    "message": msg,
                })

        reports[dashboard_key] = build_report(ts, analysis, screenshot_path)

    return reports


def build_report(timestamp, analysis, screenshot_path):
    """Build formatted report dict for Zabbix monitoring."""
    values = analysis.get("values", {})
    abnormalities = analysis.get("abnormalities", [])

    problem_hosts = values.get("problem_hosts", [])
    if isinstance(problem_hosts, list):
        problem_hosts_display = problem_hosts
    else:
        problem_hosts_display = [problem_hosts] if problem_hosts else []

    report = {
        "timestamp": timestamp,
        "datetime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
        "dashboard_name": analysis.get("dashboard_name", "Zabbix Dashboard"),
        "report_title": analysis.get("report_title", "Zabbix Monitor Report"),
        "severity": analysis.get("severity", "UNKNOWN"),
        "metrics": {
            "disaster_count": values.get("disaster_count", 0),
            "high_count": values.get("high_count", 0),
            "average_count": values.get("average_count", 0),
            "warning_count": values.get("warning_count", 0),
            "total_problems": values.get("total_problems", 0),
            "problem_hosts": problem_hosts_display,
            "red_hosts": values.get("red_hosts", []),
            "total_abnormal": values.get("total_abnormal", 0),
        },
        "abnormality_messages": [a.get("message", str(a)) for a in abnormalities],
        "ai_notes": analysis.get("ai_notes", ""),
        "screenshot_path": screenshot_path,
    }

    if "ai_error" in analysis:
        report["ai_error"] = analysis["ai_error"]

    return report


def send_dingtalk(report):
    """Send report to DingTalk with Zabbix-specific formatting."""
    print("\n" + "=" * 60)
    print("STEP 3: Sending to DingTalk...")
    print("=" * 60)

    emoji_map = {
        "DISASTER": "🔴",
        "HIGH": "🟠",
        "AVERAGE": "🟡",
        "WARNING": "⚠️",
        "NORMAL": "✅",
        "SYSTEM_ERROR": "❌",
        "UNKNOWN": "❓",
    }
    emoji = emoji_map.get(report.get("severity", "UNKNOWN"), "❓")
    severity = report.get("severity", "UNKNOWN")
    report_title = report.get("report_title", "Zabbix Monitor Report")

    msg_lines = [
        f"[{emoji}] {report_title}",
        f"Time: {report.get('datetime', 'N/A')}",
        f"Dashboard: {report.get('dashboard_name', 'N/A')}",
        f"Severity: {severity}",
        "",
    ]

    metrics = report.get("metrics", {})
    if metrics:
        msg_lines.append("Key Metrics:")
        msg_lines.append(f"  - Disaster: {metrics.get('disaster_count', 0)}")
        msg_lines.append(f"  - High: {metrics.get('high_count', 0)}")
        msg_lines.append(f"  - Average: {metrics.get('average_count', 0)}")
        msg_lines.append(f"  - Warning: {metrics.get('warning_count', 0)}")
        msg_lines.append(f"  - Total Problems: {metrics.get('total_problems', 0)}")
        msg_lines.append(f"  - Total Abnormal: {metrics.get('total_abnormal', 0)}")

        problem_hosts = metrics.get("problem_hosts", [])
        if problem_hosts:
            host_list = ", ".join(problem_hosts[:10])
            if len(problem_hosts) > 10:
                host_list += f"... (+{len(problem_hosts) - 10} more)"
            msg_lines.append(f"  - Problem Hosts ({len(problem_hosts)}): {host_list}")

        red_hosts = metrics.get("red_hosts", [])
        if red_hosts:
            host_list = ", ".join(red_hosts[:10])
            if len(red_hosts) > 10:
                host_list += f"... (+{len(red_hosts) - 10} more)"
            msg_lines.append(f"  - Red Hosts ({len(red_hosts)}): {host_list}")

        msg_lines.append("")

    abnormalities = report.get("abnormality_messages", [])
    if abnormalities:
        msg_lines.append("Abnormal Situations Detected:")
        for alert in abnormalities:
            msg_lines.append(f"  -> {alert}")
        msg_lines.append("")
    else:
        msg_lines.append("No abnormalities detected - All systems operating normally.")
        msg_lines.append("")

    ai_notes = report.get("ai_notes", "")
    if ai_notes:
        msg_lines.append(f"AI Analysis: {ai_notes}")
        msg_lines.append("")

    msg_lines.extend([
        f"Screenshot: {os.path.basename(report.get('screenshot_path', ''))}",
        "---",
        "Generated by Zabbix Automated Monitor (AI-powered)",
    ])

    message_content = "\n".join(msg_lines)

    result = send_via_webhook(message_content, at_all=False)
    print(f"DingTalk response: {json.dumps(result, ensure_ascii=False)}")

    return result


async def main():
    print("=" * 60)
    print("ZABBIX DASHBOARD MONITOR + DINGTALK ALERT - Continuous Operation (Ctrl+C to stop)")
    print("=" * 60)
    print(f"Start time: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Monitoring dashboards: {[DASHBOARDS[key]['name'] for key in DASHBOARDS]}")

    iteration = 0
    while True:
        iteration += 1
        print(f"\n{'=' * 60}")
        print(f"REPORT {iteration} - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'=' * 60}")

        try:
            success, url = await login_and_capture_auth()
            if not success:
                print("Login failed, skipping this cycle")
                error_report = {
                    "status": "ERROR",
                    "severity": "SYSTEM_ERROR",
                    "datetime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
                    "error": f"Login to Zabbix failed: {url}",
                    "dashboard_name": "Zabbix Login",
                    "report_title": "Zabbix Login Failure Alert",
                    "metrics": {},
                    "abnormality_messages": [f"Authentication failed: {url}"],
                }
                send_dingtalk(error_report)
                continue

            reports = await process_all_dashboards()

            for dashboard_key, report in reports.items():
                if report and report.get("status") != "ERROR":
                    result = send_dingtalk(report)
                    print(f"Report {iteration} for {DASHBOARDS[dashboard_key]['name']} sent successfully - Severity: {report.get('severity', 'UNKNOWN')}")
                    if report.get("abnormality_messages"):
                        print(f"Alerts: {report['abnormality_messages']}")
                else:
                    print(f"Report {iteration} for {DASHBOARDS[dashboard_key]['name']} encountered an error")
                    error_msg = report.get("error", "Unknown error") if report else "No report generated"

                    if "ERR_NAME_NOT_RESOLVED" in str(error_msg) or "NAME_NOT_RESOLVED" in str(error_msg):
                        error_msg = (
                            f"Network unreachable: zabbix001.sscp.mtr.com.hk DNS resolution failed.\n"
                            f"This host is on MTR internal network and not accessible from this machine.\n"
                            f"Please run this script from a machine with access to the MTR internal network.\n"
                            f"Original error: {error_msg}"
                        )

                    error_report = {
                        "status": "ERROR",
                        "severity": "SYSTEM_ERROR",
                        "datetime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
                        "error": error_msg,
                        "dashboard_name": DASHBOARDS[dashboard_key]["name"],
                        "report_title": DASHBOARDS[dashboard_key].get("report_title", "Zabbix Monitor Report"),
                        "metrics": {},
                        "abnormality_messages": [],
                    }
                    send_dingtalk(error_report)

        except KeyboardInterrupt:
            print("\nInterrupted by user. Exiting...")
            break
        except Exception as e:
            print(f"Error during report {iteration}: {str(e)}")
            error_report = {
                "status": "ERROR",
                "severity": "SYSTEM_ERROR",
                "datetime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
                "error": f"Exception during execution: {str(e)}",
                "metrics": {},
                "abnormality_messages": [],
            }
            send_dingtalk(error_report)

        if iteration % 10 == 0:
            cleanup_old_media_files(str(MEDIA_DIR), days_to_keep=1)

        wait_until_next_hour_interval()

    print("\n" + "=" * 60)
    print(f"TOTAL REPORTS SENT: {iteration}")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
