#!/usr/bin/env python3
"""
Zabbix Monitor + DingTalk Alert - Single Run
1. Login to Zabbix and capture fresh auth cookies
2. Access Zabbix Global View Dashboard
3. Analyze dashboard data (problems, severity counts, problem hosts)
4. Send report to DingTalk group
5. Exit
"""

import asyncio
from playwright.async_api import async_playwright
import json
import datetime
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from config import (
    BASE_DIR,
    MEDIA_DIR,
    ZABBIX_HOST,
    ZABBIX_DASHBOARD,
    THRESHOLDS,
    NAVIGATION_TIMEOUT,
    SPA_RENDER_WAIT,
)
from dingtalk_sender import send_via_webhook, send_via_webhook_markdown
from zabbix_auth_manager import ZabbixAuthManager

_api_key = os.getenv("DASHSCOPE2_API_KEY")
if not _api_key:
    raise RuntimeError("DASHSCOPE2_API_KEY environment variable is not set")

sys.path.insert(0, str(Path(__file__).parent.parent))
from ai_analysis import analyze_dashboard_with_ai, analyze_charts_with_ai

DASHBOARDS = {
    "global_view": {
        "url": ZABBIX_DASHBOARD,
        "name": "Global View Dashboard",
        "report_title": "Zabbix Global View Monitor Report",
    }
}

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


async def login_and_capture_auth():
    """Login to Zabbix and capture auth cookies."""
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

            document.querySelectorAll('.problem-table tbody tr').forEach(row => {
                const cells = [];
                row.querySelectorAll('td').forEach(td => {
                    cells.push(td.innerText.trim());
                });
                if (cells.length > 0) {
                    data.problem_rows.push(cells);
                }
            });

            data.severity_counts.disaster = document.querySelectorAll('.status-disaster-bg').length;
            data.severity_counts.high = document.querySelectorAll('.status-high-bg').length;
            data.severity_counts.average = document.querySelectorAll('.status-average-bg').length;
            data.severity_counts.warning = document.querySelectorAll('.status-warning-bg').length;

            document.querySelectorAll('.problem-hosts tbody tr').forEach(row => {
                const cells = [];
                row.querySelectorAll('td').forEach(td => {
                    cells.push(td.innerText.trim());
                });
                if (cells.length > 0) {
                    data.problem_hosts.push(cells);
                }
            });

            document.querySelectorAll('select option.red').forEach(option => {
                data.red_hosts.push(option.innerText.trim());
            });

            data.page_text = document.body.innerText.substring(0, 5000);

            document.querySelectorAll('h1, h2, h3, h4, h5, h6').forEach(h => {
                data.headings.push(h.innerText.trim());
            });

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

            document.querySelectorAll('h1, h2, h3, h4, h5, h6, .dashboard-page-name, .widget-header').forEach(el => {
                analysis.headings.push({
                    tag: el.tagName,
                    text: (el.innerText || '').trim(),
                    classes: Array.from(el.classList).join(' '),
                });
            });

            document.querySelectorAll('.status-disaster-bg, .status-high-bg, .status-average-bg, .status-warning-bg, .status-info-bg, .status-not_classified-bg').forEach(el => {
                analysis.metrics.push({
                    type: 'severity_indicator',
                    text: (el.innerText || '').trim(),
                    classes: Array.from(el.classList).join(' '),
                });
            });

            document.querySelectorAll('.dashbrd-widget, .panel').forEach((panel, idx) => {
                const titleEl = panel.querySelector('.widget-header, .panel-title, h3, h4');
                analysis.panels.push({
                    id: idx,
                    title: (titleEl?.innerText || 'Unknown Widget').trim(),
                    classes: Array.from(panel.classList).join(' '),
                });
            });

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

            document.querySelectorAll('.problem-table tbody tr').forEach(row => {
                const cells = [];
                row.querySelectorAll('td').forEach(td => {
                    cells.push((td.innerText || '').trim());
                });
                if (cells.length > 0) {
                    analysis.problem_summary.push(cells);
                }
            });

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

                    print(f"   Capturing {len(CHARTS)} charts...")
                    chart_screenshots = []
                    for chart in CHARTS:
                        try:
                            chart_page = await context.new_page()
                            print(f"   - Loading {chart['name']}...")
                            await chart_page.goto(chart["url"], wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT)
                            await chart_page.wait_for_load_state("networkidle", timeout=NAVIGATION_TIMEOUT)
                            await asyncio.sleep(5)
                            chart_ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                            chart_path = str(MEDIA_DIR / f"chart_{chart['name'].replace(' ', '_')}_{chart_ts}.png")
                            await chart_page.screenshot(path=chart_path, full_page=True)
                            chart_screenshots.append((chart["name"], chart_path))
                            print(f"     Saved: {os.path.basename(chart_path)}")
                        except Exception as e:
                            print(f"     ERROR capturing {chart['name']}: {e}")
                        finally:
                            await chart_page.close()

                    dashboard_data[dashboard_key] = {
                        "screenshot_path": screenshot_path,
                        "chart_screenshots": chart_screenshots,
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
        chart_screenshots = data.get("chart_screenshots", [])
        dom_analysis = data["dom_analysis"]
        ts = data["timestamp"]
        dashboard_config = data["dashboard_config"]

        print(f"  Analyzing {dashboard_config['name']}...")
        ai_result = await asyncio.to_thread(analyze_dashboard_with_ai, screenshot_path, analysis_type="standard")
        print(f"   Dashboard AI result: severity={ai_result.get('severity', 'UNKNOWN')}")

        chart_ai_result = {}
        if chart_screenshots:
            print(f"  Analyzing {len(chart_screenshots)} charts...")
            chart_ai_result = await asyncio.to_thread(analyze_charts_with_ai, chart_screenshots)
            if "error" in chart_ai_result:
                print(f"   Chart AI error: {chart_ai_result['error']}")
            else:
                print(f"   Chart AI analysis received")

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

        reports[dashboard_key] = build_report(ts, analysis, screenshot_path, chart_screenshots, chart_ai_result)

    return reports


def build_report(timestamp, analysis, screenshot_path, chart_screenshots=None, chart_ai_result=None):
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
        "chart_screenshots": chart_screenshots or [],
        "chart_ai_analysis": chart_ai_result.get("text", "") if chart_ai_result and "error" not in chart_ai_result else "",
    }

    if "ai_error" in analysis:
        report["ai_error"] = analysis["ai_error"]

    return report


def send_dingtalk(report):
    """Send report to DingTalk with markdown formatting (similar to 3PAR style)."""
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
    severity = report.get("severity", "UNKNOWN")
    emoji = emoji_map.get(severity, "❓")
    report_title = report.get("report_title", "Zabbix Monitor Report")
    dashboard_name = report.get("dashboard_name", "Zabbix Dashboard")

    lines = []
    lines.append(f"## {emoji} {report_title}")
    lines.append(f"\n**Time:** {report.get('datetime', 'N/A')}")
    lines.append(f"**Dashboard:** {dashboard_name}")
    lines.append(f"**Severity:** {severity}\n")

    metrics = report.get("metrics", {})
    if metrics:
        disaster = metrics.get("disaster_count", 0)
        high = metrics.get("high_count", 0)
        average = metrics.get("average_count", 0)
        warning = metrics.get("warning_count", 0)
        total = metrics.get("total_problems", 0)
        abnormal = metrics.get("total_abnormal", 0)

        lines.append("### 📊 Problem Summary")
        lines.append(f"- **Disaster:** {disaster}")
        lines.append(f"- **High:** {high}")
        lines.append(f"- **Average:** {average}")
        lines.append(f"- **Warning:** {warning}")
        lines.append(f"- **Total Problems:** {total}")
        lines.append(f"- **Total Abnormal:** {abnormal}")

        problem_hosts = metrics.get("problem_hosts", [])
        if problem_hosts:
            host_list = ", ".join(str(h) for h in problem_hosts[:10])
            if len(problem_hosts) > 10:
                host_list += f"... (+{len(problem_hosts) - 10} more)"
            lines.append(f"- **Problem Hosts ({len(problem_hosts)}):** {host_list}")

        red_hosts = metrics.get("red_hosts", [])
        if red_hosts:
            host_list = ", ".join(str(h) for h in red_hosts[:10])
            if len(red_hosts) > 10:
                host_list += f"... (+{len(red_hosts) - 10} more)"
            lines.append(f"- **Red Hosts ({len(red_hosts)}):** {host_list}")
        lines.append("")

    abnormalities = report.get("abnormality_messages", [])
    if abnormalities:
        lines.append("### 🚨 Abnormal Situations")
        for alert in abnormalities:
            lines.append(f"- {alert}")
        lines.append("")
    else:
        lines.append("No abnormalities detected — All systems operating normally.\n")

    ai_notes = report.get("ai_notes", "")
    if ai_notes:
        lines.append(f"**AI Analysis:** {ai_notes}\n")

    chart_ai_analysis = report.get("chart_ai_analysis", "")
    if chart_ai_analysis:
        lines.append("### 📈 Chart Analysis")
        lines.append(chart_ai_analysis)
        lines.append("")

    chart_screenshots = report.get("chart_screenshots", [])
    if chart_screenshots:
        lines.append(f"**Charts captured:** {len(chart_screenshots)}")
        for chart_name, _ in chart_screenshots:
            lines.append(f"  - {chart_name}")
        lines.append("")

    lines.append(f"**Screenshot:** {os.path.basename(report.get('screenshot_path', ''))}")
    lines.append("---")
    lines.append("Generated by Zabbix Automated Monitor (AI-powered)")

    message_content = "\n".join(lines)

    # Save to log
    hour = datetime.datetime.now().strftime("%H")
    logs_dir = BASE_DIR / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    msg_file = logs_dir / f"ding_send_{hour}.txt"
    with open(msg_file, "w", encoding="utf-8") as f:
        f.write(message_content)
    print(f"Message saved: {msg_file}")

    title = f"{report_title} — {report.get('datetime', '')}"
    result = send_via_webhook_markdown(title, message_content, at_all=False)
    print(f"DingTalk response: {json.dumps(result, ensure_ascii=False)}")

    return result


async def main():
    print("=" * 60)
    print("ZABBIX DASHBOARD MONITOR + DINGTALK ALERT - Single Run")
    print("=" * 60)
    print(f"Start time: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Monitoring dashboards: {[DASHBOARDS[key]['name'] for key in DASHBOARDS]}")

    try:
        success, url = await login_and_capture_auth()
        if not success:
            print("Login failed, sending error report and exiting")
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
            sys.exit(1)

        reports = await process_all_dashboards()

        for dashboard_key, report in reports.items():
            if report and report.get("status") != "ERROR":
                result = send_dingtalk(report)
                print(f"Report sent successfully - Severity: {report.get('severity', 'UNKNOWN')}")
                if report.get("abnormality_messages"):
                    print(f"Alerts: {report['abnormality_messages']}")
            else:
                print(f"Report encountered an error")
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

    except Exception as e:
        print(f"Error during execution: {str(e)}")
        error_report = {
            "status": "ERROR",
            "severity": "SYSTEM_ERROR",
            "datetime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
            "error": f"Exception during execution: {str(e)}",
            "metrics": {},
            "abnormality_messages": [],
        }
        send_dingtalk(error_report)
        sys.exit(1)

    print("\n" + "=" * 60)
    print(f"Completed at: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
