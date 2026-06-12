#!/usr/bin/env python3
"""
SSCP Monitor + DingTalk Alert - Single Run
1. Login to SSCP and capture fresh auth cookies
2. Access SSCP Business Day Switch Query Dashboard
3. Capture screenshot and extract DOM data
4. AI analysis of dashboard
5. Send report to DingTalk group
6. Exit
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
    LOG_DIR,
    SSCP_HOST,
    SSCP_LOGIN,
    SSCP_DASHBOARD,
    NAVIGATION_TIMEOUT,
    SPA_RENDER_WAIT,
)
from dingtalk_sender import send_via_webhook
from sscp_auth_manager import SscpAuthManager

_api_key = os.getenv("DASHSCOPE2_API_KEY")
if not _api_key:
    raise RuntimeError("DASHSCOPE2_API_KEY environment variable is not set")

from ai_analysis import analyze_dashboard_with_ai

DASHBOARDS = {
    "business_day_switch": {
        "url": SSCP_DASHBOARD,
        "name": "Business Day Switch Query",
        "report_title": "SSCP Business Day Switch Monitor Report",
    }
}

MEDIA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)


async def login_and_capture_auth():
    """Login to SSCP and capture auth cookies."""
    print("\n" + "=" * 60)
    print("STEP 1: Logging into SSCP...")
    print("=" * 60)

    try:
        manager = SscpAuthManager()
        auth_data = await manager.refresh_auth()
        final_url = auth_data["session_info"]["url"]
        logged_in = "login" not in final_url.lower() or "boss001" in final_url.lower()
        print(f"   Login status: {'SUCCESS' if logged_in else 'MAY NEED MANUAL INTERVENTION'}")
        print(f"   Session URL: {final_url}")
        return logged_in, final_url, auth_data
    except Exception as e:
        print(f"   ERROR: {e}")
        return False, str(e), None


async def extract_metrics(page):
    """Extract metrics from SSCP dashboard page via DOM selectors."""
    metrics = {
        "timestamp": datetime.datetime.now().isoformat(),
        "values": {},
        "abnormalities": [],
        "raw_data": None,
    }

    try:
        dashboard_data = await page.evaluate("""() => {
            const data = {
                page_title: document.title,
                page_url: window.location.href,
                headings: [],
                tables: [],
                table_data: [],
                status_indicators: [],
                alerts: [],
                page_text: '',
                job_rows: [],
            };

            document.querySelectorAll('h1, h2, h3, h4, h5, h6, .page-title, .panel-title, .card-title').forEach(h => {
                data.headings.push(h.innerText.trim());
            });

            document.querySelectorAll('table').forEach((table, idx) => {
                const rows = table.querySelectorAll('tbody tr').length;
                const headers = [];
                table.querySelectorAll('thead th, thead td').forEach(th => {
                    headers.push(th.innerText.trim());
                });
                if (rows > 0) {
                    data.tables.push({ index: idx, headers, row_count: rows });
                }
            });

            document.querySelectorAll('table tbody tr, .ant-table-row, .el-table__row, [class*="table-row"]').forEach(row => {
                const cells = [];
                row.querySelectorAll('td, [class*="cell"]').forEach(td => {
                    cells.push(td.innerText.trim());
                });
                if (cells.length > 0) data.job_rows.push(cells);
            });

            document.querySelectorAll('[class*="success"], [class*="error"], [class*="fail"], [class*="warning"], [class*="danger"], [class*="pending"], [class*="running"]').forEach(el => {
                const text = el.innerText?.trim() || '';
                if (text) data.status_indicators.push({ text: text.substring(0, 100), classes: Array.from(el.classList).join(' ') });
            });

            document.querySelectorAll('.alert, .msg-error, .msg-warning, .message, .notification, [class*="alert"], [class*="message"]').forEach(el => {
                const text = el.innerText?.trim() || '';
                if (text && text.length > 5) data.alerts.push(text.substring(0, 200));
            });

            data.page_text = document.body.innerText.substring(0, 5000);
            return data;
        }""")

        metrics["raw_data"] = dashboard_data

        job_rows = dashboard_data.get("job_rows", [])
        status_indicators = dashboard_data.get("status_indicators", [])

        success_count = failed_count = pending_count = 0
        for row in job_rows:
            row_text = " ".join(row).lower()
            if any(s in row_text for s in ["success", "成功", "complete", "完成"]):
                success_count += 1
            elif any(s in row_text for s in ["fail", "error", "failed", "失敗", "异常", "错误"]):
                failed_count += 1
            elif any(s in row_text for s in ["pending", "running", "wait", "处理中", "等待"]):
                pending_count += 1

        for ind in status_indicators:
            ind_text = ind.get("text", "").lower()
            if any(s in ind_text for s in ["success", "成功"]):
                success_count += 1
            elif any(s in ind_text for s in ["fail", "error", "failed", "失败"]):
                failed_count += 1
            elif any(s in ind_text for s in ["pending", "running", "wait"]):
                pending_count += 1

        total_jobs = len(job_rows) if job_rows else (dashboard_data.get("tables", [{}])[0].get("row_count", 0) if dashboard_data.get("tables") else 0)

        metrics["values"] = {
            "total_jobs": total_jobs,
            "success_count": success_count,
            "failed_count": failed_count,
            "pending_count": pending_count,
            "total_tables": len(dashboard_data.get("tables", [])),
            "total_alerts": len(dashboard_data.get("alerts", [])),
        }

        if failed_count > 0:
            metrics["severity"] = "HIGH"
            metrics["abnormalities"].append({
                "type": "FAILED_JOBS", "value": failed_count, "threshold": 0,
                "message": f"FAILED JOBS: {failed_count} jobs with failed/error status",
            })
        elif pending_count > 5:
            metrics["severity"] = "WARNING"
            metrics["abnormalities"].append({
                "type": "PENDING_JOBS", "value": pending_count, "threshold": 5,
                "message": f"PENDING JOBS: {pending_count} jobs still pending/running (threshold: 5)",
            })
        else:
            metrics["severity"] = "NORMAL"

    except Exception as e:
        metrics["error"] = str(e)
        metrics["severity"] = "UNKNOWN"

    return metrics


async def analyze_dashboard_components(page, timestamp):
    """Analyze all components of the SSCP dashboard and save to txt file."""
    try:
        dashboard_analysis = await page.evaluate("""() => {
            const analysis = {
                page_title: document.title, page_url: window.location.href,
                headings: [], panels: [], tables: [], alerts: [],
            };
            document.querySelectorAll('h1, h2, h3, h4, h5, h6, .page-title, .panel-title').forEach(el => {
                analysis.headings.push({ tag: el.tagName, text: (el.innerText || '').trim(), classes: Array.from(el.classList).join(' ') });
            });
            document.querySelectorAll('.panel, .card, .widget, .dashbrd-widget, [class*="panel"], [class*="card"]').forEach((panel, idx) => {
                const titleEl = panel.querySelector('.panel-title, .card-title, h3, h4');
                analysis.panels.push({ id: idx, title: (titleEl?.innerText || 'Unknown Panel').trim(), classes: Array.from(panel.classList).join(' ') });
            });
            document.querySelectorAll('table').forEach(table => {
                const rows = [], headers = [];
                table.querySelectorAll('thead th, thead td').forEach(th => headers.push((th.innerText || '').trim()));
                table.querySelectorAll('tbody tr').forEach(row => {
                    const rowData = [];
                    row.querySelectorAll('td').forEach(cell => rowData.push((cell.innerText || '').trim()));
                    if (rowData.length > 0) rows.push(rowData);
                });
                if (headers.length > 0 || rows.length > 0) analysis.tables.push({ headers, rows, row_count: rows.length });
            });
            document.querySelectorAll('.alert, .msg-error, .msg-warning, .message, .notification').forEach(el => {
                analysis.alerts.push({ text: (el.innerText || '').trim(), classes: Array.from(el.classList).join(' ') });
            });
            return analysis;
        }""")

        txt_file_path = str(MEDIA_DIR / f"sscp_dashboard_analysis_{timestamp}.txt")
        with open(txt_file_path, "w", encoding="utf-8") as f:
            f.write("SSCP DASHBOARD ANALYSIS REPORT\n")
            f.write("=" * 50 + "\n")
            f.write(f"Analysis Timestamp: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"Page Title: {dashboard_analysis['page_title']}\n")
            f.write(f"Page URL: {dashboard_analysis['page_url']}\n\n")
            f.write("HEADINGS FOUND:\n" + "-" * 20 + "\n")
            for h in dashboard_analysis["headings"]:
                f.write(f"- {h['tag']}: {h['text']}\n")
            f.write("\nPANELS/WIDGETS:\n" + "-" * 20 + "\n")
            for p in dashboard_analysis["panels"]:
                f.write(f"- {p['title']} (ID: {p['id']})\n")
            f.write("\nTABLES:\n" + "-" * 20 + "\n")
            for i, t in enumerate(dashboard_analysis["tables"]):
                f.write(f"Table {i + 1}: {t['row_count']} rows\n")
                if t["headers"]:
                    f.write(f"  Headers: {', '.join(t['headers'])}\n")
                f.write("\n")
            f.write("ALERTS/WARNINGS:\n" + "-" * 20 + "\n")
            for a in dashboard_analysis["alerts"]:
                f.write(f"- {a['text']}\n")
            f.write("\n")

        print(f"   Dashboard analysis saved: {os.path.basename(txt_file_path)}")
        return txt_file_path

    except Exception as e:
        print(f"   Error analyzing dashboard components: {e}")
        return None


async def process_dashboard_in_session(auth_data):
    """Process dashboards within the same authenticated session.

    Uses cookies + localStorage from the auth_data to navigate to dashboard.
    """
    print("\n" + "=" * 60)
    print("STEP 2: Processing All Dashboards...")
    print("=" * 60)

    storage = auth_data.get("storage", {})
    local_storage = storage.get("localStorage", {})
    session_storage = storage.get("sessionStorage", {})

    dashboard_data = {}

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
        )
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={"width": 1920, "height": 1080},
        )
        await context.add_cookies(auth_data["cookies"])

        for dashboard_key in DASHBOARDS:
            print(f"\n--- Processing: {DASHBOARDS[dashboard_key]['name']} ---")
            dashboard_config = DASHBOARDS[dashboard_key]
            dashboard_url = dashboard_config["url"]

            page = await context.new_page()

            try:
                # Step 1: Navigate to base URL and restore storage
                print("   [1/4] Loading base page and restoring session...")
                await page.goto(SSCP_LOGIN, wait_until="domcontentloaded", timeout=60000)
                await page.wait_for_load_state("networkidle", timeout=60000)

                # Restore localStorage
                if local_storage:
                    for key, value in local_storage.items():
                        await page.evaluate(f"() => localStorage.setItem({json.dumps(key)}, {json.dumps(value)})")
                    print(f"   Restored {len(local_storage)} localStorage entries")

                # Restore sessionStorage
                if session_storage:
                    for key, value in session_storage.items():
                        await page.evaluate(f"() => sessionStorage.setItem({json.dumps(key)}, {json.dumps(value)})")
                    print(f"   Restored {len(session_storage)} sessionStorage entries")

                await asyncio.sleep(3)

                # Step 2: Navigate to the dashboard URL
                print(f"   [2/4] Navigating to {dashboard_config['name']}...")
                await page.goto(dashboard_url, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT)
                await page.wait_for_load_state("networkidle", timeout=NAVIGATION_TIMEOUT)
                await asyncio.sleep(SPA_RENDER_WAIT)

                current_url = page.url
                page_title = await page.title()
                print(f"   Current URL: {current_url}")
                print(f"   Page title: {page_title}")

                # Check if redirected to login
                if "login" in current_url.lower() or current_url.rstrip("/").endswith("#/"):
                    print(f"   WARNING: Redirected to login. Trying hash navigation...")
                    # Try setting hash directly
                    await page.evaluate(f"() => window.location.hash = '{SSCP_DASHBOARD.split('#', 1)[1]}'")
                    await asyncio.sleep(10)
                    current_url = page.url
                    print(f"   After hash nav: {current_url}")

                # Step 3: Capture screenshot
                ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                screenshot_path = str(MEDIA_DIR / f"{dashboard_key}_{ts}.png")
                await page.screenshot(path=screenshot_path, full_page=True)
                print(f"   Screenshot saved: {os.path.basename(screenshot_path)}")

                await analyze_dashboard_components(page, ts)

                # Step 4: Extract metrics
                print("   [3/4] Extracting DOM metrics...")
                dom_analysis = await extract_metrics(page)

                dashboard_data[dashboard_key] = {
                    "screenshot_path": screenshot_path,
                    "dom_analysis": dom_analysis,
                    "timestamp": ts,
                    "dashboard_config": dashboard_config,
                }
                print(f"   OK {dashboard_config['name']} captured")

            except Exception as e:
                print(f"   ERROR capturing {dashboard_config['name']}: {e}")
                dashboard_data[dashboard_key] = {
                    "error": str(e),
                    "dom_analysis": {"severity": "UNKNOWN", "values": {}},
                    "timestamp": datetime.datetime.now().strftime("%Y%m%d_%H%M%S"),
                    "screenshot_path": None,
                    "dashboard_config": dashboard_config,
                }
            finally:
                await page.close()

        await browser.close()

    return dashboard_data


def build_report(dashboard_data):
    """Build combined report from all dashboard data."""
    highest_severity = "NORMAL"
    severity_order = ["NORMAL", "WARNING", "HIGH", "DISASTER", "SYSTEM_ERROR", "UNKNOWN"]

    combined_metrics = {}
    combined_abnormalities = []

    for key, data in dashboard_data.items():
        dom = data.get("dom_analysis", {})
        severity = dom.get("severity", "UNKNOWN")
        if severity_order.index(severity) > severity_order.index(highest_severity):
            highest_severity = severity
        values = dom.get("values", {})
        abnormalities = dom.get("abnormalities", [])
        combined_metrics[key] = values
        combined_abnormalities.extend(abnormalities)

    report = {
        "report_title": "SSCP Business Day Switch Monitor Report",
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
        "severity": highest_severity,
        "metrics": combined_metrics,
        "abnormalities": combined_abnormalities,
        "abnormality_messages": [a.get("message", "") for a in combined_abnormalities],
        "dashboards": {k: {"screenshot": d.get("screenshot_path")} for k, d in dashboard_data.items()},
    }
    return report


def send_dingtalk_alert(report):
    """Send alert to DingTalk and save to log."""
    severity = report["severity"]
    message = f"[06:00] schedule jobs in SSCP —— Severity: {severity}"
    if report["abnormalities"]:
        message += "\n\n" + "\n".join(report["abnormality_messages"][:5])
    result = send_via_webhook(message)
    print(f"\nDingTalk sent: {result}")
    return result


def save_ai_responses(report, ai_results):
    """Save AI analysis responses to logs/ directory."""
    now = datetime.datetime.now()
    log_file = LOG_DIR / f"sscp_analysis_{now:%Y%m%d_%H%M%S}.txt"

    lines = [
        "=" * 60,
        "SSCP Business Day Switch Monitor Report",
        f"Time: {report.get('timestamp', 'N/A')}",
        f"Severity: {report.get('severity', 'UNKNOWN')}",
        "=" * 60,
    ]

    for dash_name, metrics in report.get("metrics", {}).items():
        lines.append(f"\n{dash_name} Metrics:")
        for k, v in metrics.items():
            lines.append(f"  {k}: {v}")

    abns = report.get("abnormalities", [])
    if abns:
        lines.append("\nAbnormalities:")
        for a in abns:
            lines.append(f"  - [{a.get('type', '')}] {a.get('message', '')}")
    else:
        lines.append("\nNo abnormalities detected.\n")

    if ai_results:
        lines.append("\nAI Analysis:")
        for name, result in ai_results.items():
            lines.append(f"\n  [{name}]:")
            if isinstance(result, str):
                lines.append(f"    {result}")
            else:
                for k, v in result.items():
                    lines.append(f"    {k}: {v}")
        lines.append("")

    with open(log_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Report saved to {log_file}")
    return str(log_file)


async def main():
    print("Starting SSCP Monitor (Single Run)...")

    # Step 1: Login
    success, url, auth_data = await login_and_capture_auth()
    if not success or not auth_data:
        print("Login failed. Exiting.")
        sys.exit(1)

    # Step 2: Capture dashboards (in new session with restored auth)
    dashboard_data = await process_dashboard_in_session(auth_data)

    # Step 3: AI analysis
    ai_results = {}
    for key, data in dashboard_data.items():
        if data.get("screenshot_path"):
            print(f"\n[3/4] AI analysis for {key}...")
            try:
                ai_result = analyze_dashboard_with_ai(data["screenshot_path"], "sscp_dashboard")
                ai_results[key] = ai_result
                print(f"  AI analysis complete for {key}")
            except Exception as e:
                print(f"  AI analysis failed for {key}: {e}")
                ai_results[key] = {"error": str(e)}

    # Step 4: Report & send
    print("\n[4/4] Building report and sending alert...")
    report = build_report(dashboard_data)
    save_ai_responses(report, ai_results)
    send_dingtalk_alert(report)

    print("\n" + "=" * 60)
    print(f"COMPLETE - Severity: {report['severity']}")
    print("=" * 60)

    return report


if __name__ == "__main__":
    asyncio.run(main())
