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

_api_key = os.getenv("DASHSCOPE2_API_KEY")
if not _api_key:
    raise RuntimeError("DASHSCOPE2_API_KEY environment variable is not set")

sys.path.insert(0, str(Path(__file__).parent.parent))
from ai_analysis import analyze_charts_with_ai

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

# MetronetX circuit graphs (dynamic 24h window)
METRONETX_HOST = "https://metronetx.service.hgcbiz.com"
METRONETX_USERNAME = os.getenv("METRONETX_USERNAME")
METRONETX_PASSWORD = os.getenv("METRONETX_PASSWORD")

METRONETX_GRAPHS = [
    {
        "graph_id": 69286,
        "circuit_id": 910045973,
        "name": "MetronetX Circuit 910045973 (Graph 69286)",
    },
    {
        "graph_id": 69979,
        "circuit_id": 910045974,
        "name": "MetronetX Circuit 910045974 (Graph 69979)",
    },
]


def _metronetx_graph_url(graph_id, circuit_id, hours_back=24):
    """Build a MetronetX graph URL with a dynamic time window."""
    now = datetime.datetime.now().timestamp()
    graph_end = int(now)
    graph_start = int(now - hours_back * 3600)
    return (
        f"{METRONETX_HOST}/npp/graph.php?action=zoom"
        f"&local_graph_id={graph_id}"
        f"&circuit_id={circuit_id}"
        f"&rra_id=0"
        f"&graph_start={graph_start}"
        f"&graph_end={graph_end}"
    )


async def _metronetx_login(page):
    """Log in to MetronetX via the login form. Returns True on success."""
    print("  Logging in to MetronetX...")
    await page.goto(f"{METRONETX_HOST}/npp/", wait_until="domcontentloaded", timeout=30000)
    await asyncio.sleep(3)

    # Try common username field selectors
    username_selectors = [
        'input[name="login_username"]',
        'input[name="username"]',
        'input[name="user"]',
        'input[type="text"]',
    ]
    password_selectors = [
        'input[name="login_password"]',
        'input[name="password"]',
        'input[name="pass"]',
        'input[type="password"]',
    ]
    login_button_selectors = [
        'input[type="submit"]',
        'button[type="submit"]',
        'input[value="Login"]',
        'button:has-text("Login")',
    ]

    for sel in username_selectors:
        try:
            el = await page.wait_for_selector(sel, timeout=3000)
            await el.fill(METRONETX_USERNAME)
            print("  Username entered.")
            break
        except Exception:
            continue

    for sel in password_selectors:
        try:
            el = await page.wait_for_selector(sel, timeout=3000)
            await el.fill(METRONETX_PASSWORD)
            print("  Password entered.")
            break
        except Exception:
            continue

    for sel in login_button_selectors:
        try:
            el = await page.wait_for_selector(sel, timeout=3000)
            await el.click()
            print("  Login button clicked.")
            break
        except Exception:
            continue

    await asyncio.sleep(5)
    current_url = page.url
    if "login" in current_url.lower() and "graph" not in current_url.lower():
        print("  WARNING: Still on login page after submit — credentials may be wrong.")
        return False
    return True

MEDIA_DIR.mkdir(parents=True, exist_ok=True)


async def _get_chart_clip(page, source="zabbix"):
    """Find the chart/graph bounding box via DOM for smart cropping."""
    if source == "zabbix":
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
    elif source == "metronetx":
        bbox = await page.evaluate("""() => {
            // MetronetX graph image
            const img = document.querySelector('img[src*="graph"]');
            if (img) {
                const r = img.getBoundingClientRect();
                if (r.width > 50 && r.height > 30) {
                    // Include legend below the graph
                    return {x: Math.max(0, r.x - 5), y: Math.max(0, r.y - 5),
                            width: r.width + 10, height: r.height + 60};
                }
            }
            return null;
        }""")
    else:
        return None
    return bbox if bbox and bbox.get("width", 0) > 50 else None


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
                        # Try smart crop first, fall back to full page
                        clip = await _get_chart_clip(page, source="zabbix")
                        if clip:
                            await page.screenshot(path=ss_path, clip=clip)
                            print(f"  Saved (cropped): {os.path.basename(ss_path)} [{clip['width']}x{clip['height']}]")
                        else:
                            await page.screenshot(path=ss_path, full_page=True)
                            print(f"  Saved (full page, no chart element found): {os.path.basename(ss_path)}")
                        results.append({"chart": chart["name"], "path": ss_path})
                    except Exception as e:
                        print(f"  ERROR: {e}")
                        results.append({"chart": chart["name"], "error": str(e)})
                    finally:
                        await page.close()
            finally:
                await browser.close()

    # --- MetronetX circuit graphs ---
    if METRONETX_USERNAME and METRONETX_PASSWORD:
        print("\n--- Capturing MetronetX circuit graphs ---")
        try:
            async with asyncio.timeout(NAVIGATION_TIMEOUT / 1000 + SPA_RENDER_WAIT + 30):
                async with async_playwright() as p:
                    browser2 = await p.chromium.launch(
                        headless=True,
                        args=["--no-sandbox", "--disable-setuid-sandbox"],
                    )
                    ctx2 = await browser2.new_context(
                        ignore_https_errors=True,
                        viewport={"width": 1920, "height": 1080},
                    )
                    page2 = await ctx2.new_page()

                    try:
                        login_ok = await _metronetx_login(page2)
                        if login_ok:
                            for g in METRONETX_GRAPHS:
                                try:
                                    gurl = _metronetx_graph_url(g["graph_id"], g["circuit_id"])
                                    print(f"Capturing: {g['name']}...")
                                    await page2.goto(
                                        gurl,
                                        wait_until="networkidle",
                                        timeout=NAVIGATION_TIMEOUT,
                                    )
                                    await asyncio.sleep(SPA_RENDER_WAIT)

                                    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                                    safe_name = g["name"].replace(" ", "_").replace("—", "-")
                                    ss_path = str(MEDIA_DIR / f"metronetx_{safe_name}_{ts}.png")
                                    clip = await _get_chart_clip(page2, source="metronetx")
                                    if clip:
                                        await page2.screenshot(path=ss_path, clip=clip)
                                        print(f"  Saved (cropped): {os.path.basename(ss_path)} [{clip['width']}x{clip['height']}]")
                                    else:
                                        await page2.screenshot(path=ss_path, full_page=True)
                                        print(f"  Saved (full page): {os.path.basename(ss_path)}")
                                    results.append({"chart": g["name"], "path": ss_path})
                                except Exception as e:
                                    print(f"  ERROR: {e}")
                                    results.append({"chart": g["name"], "error": str(e)})
                        else:
                            print("  MetronetX login failed — skipping graphs.")
                            for g in METRONETX_GRAPHS:
                                results.append({
                                    "chart": g["name"],
                                    "error": "MetronetX login failed",
                                })
                    finally:
                        await browser2.close()
        except Exception as e:
            print(f"  MetronetX capture error: {e}")
            for g in METRONETX_GRAPHS:
                results.append({"chart": g["name"], "error": str(e)})
    else:
        print("\nMetronetX credentials not set (METRONETX_USERNAME/PASSWORD) — skipping.")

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


def save_analysis(severity, results, ai_notes=None):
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

        # AI analysis on captured charts
        ai_notes = None
        valid_screenshots = [(r["chart"], r["path"]) for r in results if r.get("path")]
        if valid_screenshots:
            try:
                print("\nRunning AI analysis on network charts...")
                ai_result = analyze_charts_with_ai(valid_screenshots)
                ai_notes = ai_result.get("text", None)
                if ai_notes:
                    print("AI analysis complete.")
                else:
                    print("AI returned no text output.")
            except Exception as e:
                print(f"AI analysis failed: {e}")
                ai_notes = f"AI analysis error: {e}"
        else:
            print("\nNo valid screenshots for AI analysis.")

        send_dingtalk(severity)

        # Save analysis to logs/
        try:
            save_analysis(severity, results, ai_notes)
        except Exception as e:
            print(f"  Warning: Failed to save analysis: {e}")
    except Exception as e:
        print(f"\nFATAL: {e}")
        send_dingtalk("SYSTEM_ERROR")
        sys.exit(1)

    print("\nDONE")


if __name__ == "__main__":
    asyncio.run(main())
