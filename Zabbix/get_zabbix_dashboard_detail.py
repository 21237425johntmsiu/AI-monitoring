#!/usr/bin/env python3
"""
Script to get detailed information from Zabbix Dashboard without sending to DingTalk.
"""

import asyncio
from playwright.async_api import async_playwright
import json
import datetime
import time
import os
import sys
import logging
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from zabbix_auth_manager import ZabbixAuthManager
from config import ZABBIX_HOST, MEDIA_DIR, BROWSER_CONFIG, NAVIGATION_TIMEOUT, THRESHOLDS

MEDIA_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

DASHBOARD_CONFIGS = {
    "default": {
        "name": "Zabbix Default Dashboard",
        "url": f"{ZABBIX_HOST}/zabbix.php?action=dashboard.view&ddreset=1",
    },
}

HOST_GROUPS = {
    "all": "0",
    "ORACLE": None,
    "PROD": None,
    "network": None,
}

HOSTS = {
    "DNS": None,
    "EMQX": None,
    "k8sMaster": None,
    "k8sNode": None,
}


async def access_dashboard_and_analyze(dashboard_key="default", group_filter=None, host_filter=None):
    """Access dashboard using saved auth and analyze"""
    print("\n" + "=" * 60)
    print(f"ACCESSING {DASHBOARD_CONFIGS[dashboard_key]['name']} & Analyzing...")
    print("=" * 60)

    auth_manager = ZabbixAuthManager()
    auth_data = await auth_manager.ensure_fresh_auth()

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=BROWSER_CONFIG["headless"],
            args=["--no-sandbox", "--disable-setuid-sandbox"],
        )
        context = await browser.new_context(
            ignore_https_errors=BROWSER_CONFIG["ignore_https_errors"],
            viewport=BROWSER_CONFIG["viewport"],
        )

        await context.add_cookies(auth_data["cookies"])
        page = await context.new_page()

        try:
            dashboard_config = DASHBOARD_CONFIGS[dashboard_key]
            dashboard_url = dashboard_config["url"]

            print(f"[1/5] Navigating to {dashboard_config['name']}...")
            await page.goto(dashboard_url, wait_until="networkidle", timeout=NAVIGATION_TIMEOUT)
            print("   Waiting for dashboard to render...")
            await asyncio.sleep(5)

            if group_filter:
                print(f"   Applying host group filter: {group_filter}")
                try:
                    await page.select_option('select[name="groupid"]', value=str(group_filter))
                    await asyncio.sleep(3)
                except Exception as e:
                    print(f"   Warning: Could not apply group filter: {e}")

            if host_filter:
                print(f"   Applying host filter: {host_filter}")
                try:
                    await page.select_option('select[name="hostid"]', value=str(host_filter))
                    await asyncio.sleep(3)
                except Exception as e:
                    print(f"   Warning: Could not apply host filter: {e}")

            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            screenshot_path = str(MEDIA_DIR / f"zabbix_dashboard_{dashboard_key}_{ts}.png")
            await page.screenshot(path=screenshot_path, full_page=True)
            print(f"   Screenshot saved: {os.path.basename(screenshot_path)}")

            print("[2/5] Extracting dashboard components...")
            await analyze_dashboard_components(page, ts)

            print("[3/5] Extracting DOM metrics...")
            dom_analysis = await extract_metrics(page)

            print("[4/5] Building analysis report...")
            analysis = {
                "timestamp": datetime.datetime.now().isoformat(),
                "values": dom_analysis.get("values", {}),
                "abnormalities": dom_analysis.get("abnormalities", []),
                "severity": dom_analysis.get("severity", "UNKNOWN"),
                "dashboard_key": dashboard_key,
                "dashboard_name": dashboard_config["name"],
            }

            print("[5/5] Building report...")
            report = build_report(ts, analysis, screenshot_path)

            return report

        except Exception as e:
            print(f"   ERROR: {e}")
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            try:
                await page.screenshot(path=str(MEDIA_DIR / f"dashboard_error_{ts}.png"), full_page=True)
            except Exception:
                pass
            return {
                "status": "ERROR",
                "error": str(e),
                "timestamp": ts,
                "severity": "SYSTEM_ERROR",
            }
        finally:
            await browser.close()


async def extract_metrics(page):
    """Extract metrics from Zabbix dashboard page"""
    metrics = {
        "timestamp": datetime.datetime.now().isoformat(),
        "values": {},
        "abnormalities": [],
        "raw_data": None,
    }

    try:
        dashboard_data = await page.evaluate(r"""() => {
            const data = {
                problems: [],
                triggers: [],
                hosts: [],
                graphs: [],
                widgets: [],
                severities: {
                    disaster: 0,
                    high: 0,
                    average: 0,
                    warning: 0,
                    information: 0,
                },
                hostStatuses: [],
                pageText: '',
            };

            document.querySelectorAll('.problem, .trigger, [class*="severity"]').forEach(el => {
                const text = el.innerText.trim();
                const classes = el.className;
                if (text) {
                    data.problems.push({ text, classes });
                }
            });

            document.querySelectorAll('[class*="severity-disaster"]').forEach(el => data.severities.disaster++);
            document.querySelectorAll('[class*="severity-high"]').forEach(el => data.severities.high++);
            document.querySelectorAll('[class*="severity-average"]').forEach(el => data.severities.average++);
            document.querySelectorAll('[class*="severity-warning"]').forEach(el => data.severities.warning++);
            document.querySelectorAll('[class*="severity-information"]').forEach(el => data.severities.information++);

            document.querySelectorAll('select[name="hostid"] option').forEach(opt => {
                const text = opt.innerText.trim();
                if (text && opt.value !== '0') {
                    data.hosts.push({
                        name: text,
                        value: opt.value,
                        isRed: opt.classList.contains('red'),
                    });
                }
            });

            document.querySelectorAll('a[href*="chart2.php"], img[src*="chart2.php"]').forEach(el => {
                const href = el.getAttribute('href') || el.getAttribute('src') || '';
                const match = href.match(/graphid=(\d+)/);
                if (match) {
                    data.graphs.push({
                        graphid: match[1],
                        title: el.getAttribute('title') || el.getAttribute('alt') || 'N/A',
                    });
                }
            });

            document.querySelectorAll('.widget, .dashboard-widget, [class*="widget"]').forEach(w => {
                const title = w.querySelector('.widget-header, h3, h4, .header')?.innerText.trim() || 'Unknown';
                data.widgets.push({ title, classes: w.className });
            });

            data.pageText = document.body.innerText.substring(0, 3000);

            return data;
        }""")

        metrics["raw_data"] = dashboard_data

        metrics["values"]["disaster_count"] = dashboard_data.get("severities", {}).get("disaster", 0)
        metrics["values"]["high_count"] = dashboard_data.get("severities", {}).get("high", 0)
        metrics["values"]["average_count"] = dashboard_data.get("severities", {}).get("average", 0)
        metrics["values"]["warning_count"] = dashboard_data.get("severities", {}).get("warning", 0)
        metrics["values"]["information_count"] = dashboard_data.get("severities", {}).get("information", 0)
        metrics["values"]["total_problems"] = len(dashboard_data.get("problems", []))
        metrics["values"]["total_graphs"] = len(dashboard_data.get("graphs", []))
        metrics["values"]["total_widgets"] = len(dashboard_data.get("widgets", []))

        red_hosts = [h for h in dashboard_data.get("hosts", []) if h.get("isRed")]
        metrics["values"]["red_host_count"] = len(red_hosts)
        metrics["values"]["red_hosts"] = [h["name"] for h in red_hosts]

        total_severity = (
            metrics["values"]["disaster_count"]
            + metrics["values"]["high_count"]
            + metrics["values"]["average_count"]
        )

        if metrics["values"]["disaster_count"] >= THRESHOLDS["disaster"]:
            metrics["abnormalities"].append({
                "type": "DISASTER_TRIGGER",
                "value": metrics["values"]["disaster_count"],
                "threshold": THRESHOLDS["disaster"],
                "message": f"DISASTER: {metrics['values']['disaster_count']} disaster trigger(s) (threshold: {THRESHOLDS['disaster']})",
            })

        if metrics["values"]["high_count"] >= THRESHOLDS["high"]:
            metrics["abnormalities"].append({
                "type": "HIGH_SEVERITY",
                "value": metrics["values"]["high_count"],
                "threshold": THRESHOLDS["high"],
                "message": f"HIGH: {metrics['values']['high_count']} high severity trigger(s) (threshold: {THRESHOLDS['high']})",
            })

        if metrics["values"]["average_count"] >= THRESHOLDS["average"]:
            metrics["abnormalities"].append({
                "type": "AVERAGE_SEVERITY",
                "value": metrics["values"]["average_count"],
                "threshold": THRESHOLDS["average"],
                "message": f"AVERAGE: {metrics['values']['average_count']} average severity trigger(s) (threshold: {THRESHOLDS['average']})",
            })

        if metrics["values"]["warning_count"] >= THRESHOLDS["warning"]:
            metrics["abnormalities"].append({
                "type": "WARNING_SEVERITY",
                "value": metrics["values"]["warning_count"],
                "threshold": THRESHOLDS["warning"],
                "message": f"WARNING: {metrics['values']['warning_count']} warning trigger(s) (threshold: {THRESHOLDS['warning']})",
            })

        if red_hosts and THRESHOLDS.get("problem_hosts_any"):
            metrics["abnormalities"].append({
                "type": "RED_HOSTS",
                "value": len(red_hosts),
                "threshold": 0,
                "message": f"RED HOSTS: {len(red_hosts)} host(s) in problem state: {', '.join(h['name'] for h in red_hosts)}",
            })

        metrics["severity"] = "CRITICAL" if any(a["type"] in ["DISASTER_TRIGGER", "HIGH_SEVERITY"] for a in metrics["abnormalities"]) \
            else "WARNING" if metrics["abnormalities"] else "NORMAL"

    except Exception as e:
        metrics["error"] = str(e)
        metrics["severity"] = "UNKNOWN"

    return metrics


async def analyze_dashboard_components(page, timestamp):
    """Analyze all components of the dashboard and save to txt file"""
    try:
        dashboard_analysis = await page.evaluate(r"""() => {
            const analysis = {
                page_title: document.title,
                headings: [],
                widgets: [],
                tables: [],
                graphs: [],
                links: [],
                buttons: [],
                inputs: [],
                host_data: [],
                timestamps: [],
                alerts: [],
                severities: {},
            };

            document.querySelectorAll('h1, h2, h3, h4, h5, h6, .header, .widget-header').forEach(el => {
                analysis.headings.push({
                    tag: el.tagName,
                    text: (el.innerText || '').trim(),
                    classes: Array.from(el.classList).join(' '),
                });
            });

            document.querySelectorAll('.widget, .dashboard-widget, [class*="widget"]').forEach((w, idx) => {
                const title = w.querySelector('.widget-header, h3, h4, .header')?.innerText.trim() || 'Unknown';
                analysis.widgets.push({
                    id: idx,
                    title: title,
                    classes: w.className,
                    childElements: w.children.length,
                });
            });

            document.querySelectorAll('table').forEach(table => {
                const rows = [];
                const headers = [];
                table.querySelectorAll('thead th').forEach(th => headers.push((th.innerText || '').trim()));
                table.querySelectorAll('tbody tr').forEach(row => {
                    const rowData = [];
                    row.querySelectorAll('td').forEach(cell => rowData.push((cell.innerText || '').trim()));
                    if (rowData.length > 0) rows.push(rowData);
                });
                if (headers.length > 0 || rows.length > 0) {
                    analysis.tables.push({ headers, rows, rowCount: rows.length });
                }
            });

            document.querySelectorAll('a[href*="chart2.php"], img[src*="chart2.php"]').forEach(el => {
                const href = el.getAttribute('href') || el.getAttribute('src') || '';
                const match = href.match(/graphid=(\d+)/);
                if (match) {
                    analysis.graphs.push({
                        graphid: match[1],
                        title: el.getAttribute('title') || el.getAttribute('alt') || 'N/A',
                    });
                }
            });

            document.querySelectorAll('a').forEach(link => {
                const linkText = (link.innerText || '').trim();
                if (link.href && !link.href.includes('javascript:') && linkText) {
                    analysis.links.push({ text: linkText, href: link.href });
                }
            });

            document.querySelectorAll('button, [role="button"]').forEach(btn => {
                analysis.buttons.push({
                    text: (btn.innerText || '').trim() || btn.getAttribute('aria-label') || 'Button',
                    className: btn.className,
                });
            });

            document.querySelectorAll('input, textarea, select').forEach(input => {
                analysis.inputs.push({
                    type: input.type || input.tagName,
                    name: input.name,
                    value: input.value,
                });
            });

            document.querySelectorAll('select[name="hostid"] option').forEach(opt => {
                const text = opt.innerText.trim();
                if (text && opt.value !== '0') {
                    analysis.host_data.push({
                        name: text,
                        value: opt.value,
                        isRed: opt.classList.contains('red'),
                    });
                }
            });

            document.querySelectorAll('.problem, [class*="severity-disaster"], [class*="severity-high"]').forEach(el => {
                const text = el.innerText.trim();
                if (text) {
                    analysis.alerts.push(text);
                }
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

            f.write("WIDGETS:\n")
            f.write("-" * 20 + "\n")
            for widget in dashboard_analysis["widgets"]:
                f.write(f"- {widget['title']} (ID: {widget['id']})\n")
            f.write("\n")

            f.write("TABLES:\n")
            f.write("-" * 20 + "\n")
            for i, table in enumerate(dashboard_analysis["tables"]):
                f.write(f"Table {i+1}: {table.get('rowCount', 0)} rows\n")
                if table["headers"]:
                    f.write(f"  Headers: {', '.join(table['headers'])}\n")
                f.write("\n")

            f.write("GRAPHS:\n")
            f.write("-" * 20 + "\n")
            for graph in dashboard_analysis["graphs"]:
                f.write(f"- graphid={graph['graphid']}: {graph['title']}\n")
            f.write("\n")

            f.write("HOSTS:\n")
            f.write("-" * 20 + "\n")
            for host in dashboard_analysis["host_data"]:
                marker = " [RED]" if host["isRed"] else ""
                f.write(f"- {host['name']} (value: {host['value']}){marker}\n")
            f.write("\n")

            f.write("ALERTS/PROBLEMS:\n")
            f.write("-" * 20 + "\n")
            for alert in dashboard_analysis["alerts"]:
                f.write(f"- {alert}\n")
            f.write("\n")

        print(f"   Dashboard analysis saved: {os.path.basename(txt_file_path)}")
        return txt_file_path

    except Exception as e:
        print(f"   Error analyzing dashboard components: {e}")
        return None


def build_report(timestamp, analysis, screenshot_path):
    """Build formatted report dict"""
    values = analysis.get("values", {})
    abnormalities = analysis.get("abnormalities", [])

    report = {
        "timestamp": timestamp,
        "datetime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
        "dashboard_name": analysis.get("dashboard_name", "Zabbix Dashboard"),
        "severity": analysis.get("severity", "UNKNOWN"),
        "metrics": {
            "disaster_count": values.get("disaster_count", 0),
            "high_count": values.get("high_count", 0),
            "average_count": values.get("average_count", 0),
            "warning_count": values.get("warning_count", 0),
            "total_problems": values.get("total_problems", 0),
            "red_host_count": values.get("red_host_count", 0),
            "red_hosts": values.get("red_hosts", []),
        },
        "abnormality_messages": [a.get("message", str(a)) for a in abnormalities],
        "screenshot_path": screenshot_path,
    }

    return report


async def main():
    print("=" * 60)
    print("ZABBIX DASHBOARD DETAILED INFORMATION RETRIEVER")
    print("(No DingTalk notifications will be sent)")
    print("=" * 60)
    print(f"Start time: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Target dashboard: {DASHBOARD_CONFIGS['default']['name']}")

    try:
        print(f"\n--- Processing Dashboard: {DASHBOARD_CONFIGS['default']['name']} ---")
        report = await access_dashboard_and_analyze("default")

        if report:
            print(f"\n{'=' * 60}")
            print("ZABBIX DASHBOARD DETAILED REPORT")
            print("=" * 60)
            print(f"Dashboard: {report.get('dashboard_name', 'N/A')}")
            print(f"Time: {report.get('datetime', 'N/A')}")
            print(f"Severity: {report.get('severity', 'N/A')}")
            print(f"Screenshot: {os.path.basename(report.get('screenshot_path', ''))}")

            print(f"\nKEY METRICS:")
            metrics = report.get("metrics", {})
            for key, value in metrics.items():
                if key != "red_hosts":
                    print(f"  - {key.replace('_', ' ').title()}: {value}")
            if metrics.get("red_hosts"):
                print(f"  - Red Hosts: {', '.join(metrics['red_hosts'])}")

            abnormalities = report.get("abnormality_messages", [])
            if abnormalities:
                print(f"\nABNORMAL SITUATIONS DETECTED:")
                for alert in abnormalities:
                    print(f"  -> {alert}")
            else:
                print(f"\nNO ABNORMALITIES DETECTED")

            print(f"\nDetailed analysis saved to: {MEDIA_DIR}/zabbix_dashboard_analysis_*.txt")
            print(f"Screenshot saved to: {os.path.basename(report.get('screenshot_path', ''))}")
        else:
            print("Failed to generate report")

    except KeyboardInterrupt:
        print("\nOperation cancelled by user.")
    except Exception as e:
        print(f"ERROR in main execution: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
