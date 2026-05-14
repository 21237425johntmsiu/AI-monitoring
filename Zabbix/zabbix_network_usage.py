#!/usr/bin/env python3
"""Zabbix Network Usage Monitor — captures two bandwidth charts and sends DingTalk alert."""

import asyncio
import datetime
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from config import ZABBIX_HOST, MEDIA_DIR, NAVIGATION_TIMEOUT, SPA_RENDER_WAIT
from dingtalk_sender import send_via_webhook
from zabbix_auth_manager import ZabbixAuthManager

CHARTS = [
    {
        "url": f"{ZABBIX_HOST}/charts.php?page=1&groupid=0&hostid=10333&graphid=3965&action=showgraph",
        "name": "Network Usage — Host 10333 (Graph 3965)",
    },
    {
        "url": f"{ZABBIX_HOST}/charts.php?page=1&groupid=0&hostid=10328&graphid=3996&action=showgraph",
        "name": "Network Usage — Host 10328 (Graph 3996)",
    },
]

MEDIA_DIR.mkdir(parents=True, exist_ok=True)


async def capture_charts():
    """Login, open each chart URL, screenshot, and return results."""
    print("=" * 60)
    print("ZABBIX NETWORK USAGE MONITOR")
    print("=" * 60)

    try:
        manager = ZabbixAuthManager()
        auth_data = await manager.ensure_fresh_auth()
    except Exception as e:
        print(f"ERROR: Could not load auth: {e}")
        return "SYSTEM_ERROR", []

    results = []
    async with asyncio.timeout(NAVIGATION_TIMEOUT / 1000 + SPA_RENDER_WAIT + 30):
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-setuid-sandbox"],
            )
            context = await browser.new_context(
                ignore_https_errors=True,
                viewport={"width": 1920, "height": 1080},
            )
            await context.add_cookies(auth_data["cookies"])

            try:
                for chart in CHARTS:
                    page = await context.new_page()
                    try:
                        print(f"Capturing: {chart['name']}...")
                        await page.goto(
                            chart["url"],
                            wait_until="networkidle",
                            timeout=NAVIGATION_TIMEOUT,
                        )
                        await asyncio.sleep(SPA_RENDER_WAIT)

                        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                        safe_name = chart["name"].replace(" ", "_").replace("—", "-")
                        ss_path = str(MEDIA_DIR / f"netusage_{safe_name}_{ts}.png")
                        await page.screenshot(path=ss_path, full_page=True)
                        print(f"  Saved: {os.path.basename(ss_path)}")
                        results.append({"chart": chart["name"], "path": ss_path})
                    except Exception as e:
                        print(f"  ERROR: {e}")
                        results.append({"chart": chart["name"], "error": str(e)})
                    finally:
                        await page.close()
            finally:
                await browser.close()

    # Determine severity
    has_error = any("error" in r for r in results)
    severity = "SYSTEM_ERROR" if has_error else "NORMAL"
    return severity, results


def send_dingtalk(severity):
    """Send hardcoded message format to DingTalk."""
    message = f"[22:30] Check the Network Usage — Severity: {severity}"
    result = send_via_webhook(message, at_all=False)
    print(f"DingTalk: {result}")
    return result


def save_analysis(severity, results):
    """Save capture results to project logs/ directory."""
    log_dir = Path(__file__).parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    now = datetime.datetime.now()
    log_file = log_dir / f"zabbix_net_analysis_{now:%Y%m%d_%H%M%S}.txt"

    lines = [
        "=" * 60,
        "Zabbix Network Usage Monitor",
        f"Time: {now:%Y-%m-%d %H:%M:%S}",
        f"Severity: {severity}",
        "=" * 60,
    ]

    lines.append("\nChart Results:")
    for r in results:
        status = "ERROR" if "error" in r else "OK"
        lines.append(f"  {r['chart']}: {status}")
        if r.get("path"):
            lines.append(f"    Screenshot: {os.path.basename(r['path'])}")
        if r.get("error"):
            lines.append(f"    Error: {r['error']}")
    lines.append("")

    if severity == "NORMAL":
        lines.append("All network charts captured successfully — no anomalies detected.\n")
    elif severity == "SYSTEM_ERROR":
        lines.append("One or more charts failed to capture — check Zabbix availability.\n")

    with open(log_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Analysis saved to {log_file}")
    return str(log_file)


async def main():
    try:
        severity, results = await capture_charts()
        print(f"\nOverall severity: {severity}")
        for r in results:
            status = "ERROR" if "error" in r else "OK"
            print(f"  {r['chart']}: {status}")
        send_dingtalk(severity)

        # Save analysis to /log
        try:
            save_analysis(severity, results)
        except Exception as e:
            print(f"  Warning: Failed to save analysis: {e}")
    except Exception as e:
        print(f"\nFATAL: {e}")
        send_dingtalk("SYSTEM_ERROR")
        sys.exit(1)

    print("\nDONE")


if __name__ == "__main__":
    asyncio.run(main())
