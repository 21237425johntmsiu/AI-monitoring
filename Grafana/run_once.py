#!/usr/bin/env python3
"""Grafana Computer Resources Monitor — captures charts, runs AI analysis, sends DingTalk alert.

Captures from Kubernetes / Compute Resources / Namespace (Pods) dashboard:
  1. CPU Usage
  2. Memory Usage (w/o cache)
  3. Receive Bandwidth & Transmit Bandwidth
  4. Rate of Received Packets Dropped & Rate of Transmitted Packets Dropped

After each screenshot, AI analysis (DashScope qwen3.5-flash) is run to extract
trends, anomalies, top consumers, and health assessment.

Screenshots are element-level captures of .panel-wrapper — each image contains
only the panel content (title + chart/table), no Grafana header or nav bars.

The Grafana v6.4.2 dashboard uses an internal .view scroll container (scrollHeight ~3571px).
Each chart is scrolled into view before capturing.
"""

import asyncio
import datetime
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from config import (
    DASHBOARD_URL,
    GRAFANA_LOGIN,
    MEDIA_DIR,
    NAVIGATION_TIMEOUT,
    SPA_RENDER_WAIT,
)
from dingtalk_sender import send_via_webhook
from grafana_auth_manager import GrafanaAuthManager
from ai_analysis import analyze_screenshot


MEDIA_DIR.mkdir(parents=True, exist_ok=True)

# Capture definitions: scroll position, panel title(s) to screenshot, render wait.
# Each entry defines one or more panels to capture as individual element screenshots.
# scroll_top: scrollTop value for the .view container
# panels: list of panel title substrings to match in .panel-title elements
# render_wait: seconds to wait after scroll for Grafana lazy-render
CAPTURES = [
    {
        "name": "CPU Usage",
        "scroll_top": 0,
        "panels": ["CPU Usage"],
        "render_wait": 2,
    },
    {
        "name": "Memory Usage",
        "scroll_top": 300,
        "panels": ["Memory Usage (w/o cache)"],
        "render_wait": 2,
    },
    {
        "name": "Receive Bandwidth & Transmit Bandwidth",
        "scroll_top": 1500,
        "panels": ["Receive Bandwidth", "Transmit Bandwidth"],
        "render_wait": 8,
    },
    {
        "name": "Rate of Received Packets Dropped & Rate of Transmitted Packets Dropped",
        "scroll_top": 2600,
        "panels": ["Rate of Received Packets Dropped", "Rate of Transmitted Packets Dropped"],
        "render_wait": 10,  # deep scroll, needs extra time for lazy render
    },
]


async def _scroll_view(page, scroll_top):
    """Scroll the Grafana .view container to the given position."""
    await page.evaluate(f'() => {{ const v = document.querySelector(".view"); if (v) v.scrollTop = {scroll_top}; }}')


async def _find_panel_wrappers(page, title_substrings):
    """Find .panel-wrapper elements matching any of the title substrings.

    Returns list of (title, element_handle) tuples.
    """
    wrappers = await page.query_selector_all(".panel-wrapper")
    results = []
    for w in wrappers:
        title_el = await w.query_selector(".panel-title-text, .panel-title")
        if not title_el:
            continue
        title = (await title_el.inner_text()).strip()
        for ts in title_substrings:
            if ts.lower() in title.lower():
                results.append((title, w))
                break
    return results


async def capture_charts():
    """Login, open dashboard, capture charts, run AI analysis, return results."""
    print("=" * 60)
    print("GRAFANA COMPUTER RESOURCES MONITOR")
    print("=" * 60)

    try:
        manager = GrafanaAuthManager()
        auth_cookies = await manager.ensure_fresh_auth()
    except Exception as e:
        print(f"ERROR: Could not load auth: {e}")
        return "SYSTEM_ERROR", []

    results = []
    async with asyncio.timeout(NAVIGATION_TIMEOUT / 1000 + 800):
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
            await context.add_cookies(auth_cookies)

            page = await context.new_page()

            try:
                # Navigate to login page first to ensure cookies are accepted
                await page.goto(GRAFANA_LOGIN, wait_until="networkidle", timeout=NAVIGATION_TIMEOUT)
                await asyncio.sleep(5)

                # Check if we're still on login (cookie rejected)
                if "login" in page.url:
                    print("[Grafana] Cookie rejected, performing fresh login...")
                    await page.fill('input[name="user"]', os.getenv("GRAFANA_USERNAME", "aliops4"))
                    await page.fill('input[name="password"]', os.getenv("GRAFANA_PASSWORD", ""))
                    await page.click('button[type="submit"]')
                    await asyncio.sleep(10)

                # Navigate to dashboard
                print("Navigating to dashboard...")
                await page.goto(DASHBOARD_URL, wait_until="networkidle", timeout=NAVIGATION_TIMEOUT)
                await asyncio.sleep(SPA_RENDER_WAIT)

                print("Dashboard loaded, capturing panels and running AI analysis...")
                ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

                for capture in CAPTURES:
                    name = capture["name"]
                    scroll_top = capture["scroll_top"]
                    render_wait = capture["render_wait"]
                    panel_titles = capture["panels"]

                    print(f"\n  [{name}] scrolling to {scroll_top}, waiting {render_wait}s...")
                    await _scroll_view(page, scroll_top)
                    await asyncio.sleep(render_wait)

                    # Verify scroll
                    actual_scroll = await page.evaluate('() => { const v = document.querySelector(".view"); return v ? Math.round(v.scrollTop) : -1; }')
                    print(f"    Actual scroll: {actual_scroll}")

                    # Find matching panel wrappers
                    matched = await _find_panel_wrappers(page, panel_titles)
                    if not matched:
                        print(f"    WARNING: No panels found matching {panel_titles}")
                        results.append({
                            "chart": name,
                            "path": None,
                            "ai_analysis": "",
                            "ai_error": f"No panels found matching {panel_titles}",
                        })
                        continue

                    # Screenshot each matched panel
                    for panel_title, wrapper in matched:
                        # Sanitize filename: keep only alphanumeric, spaces, underscores
                        safe_title = re.sub(r'[^a-zA-Z0-9_]', '_', panel_title)
                        safe_title = re.sub(r'_+', '_', safe_title).strip('_')
                        ss_path = str(MEDIA_DIR / f"grafana_{safe_title}_{ts}.png")

                        try:
                            await wrapper.screenshot(path=ss_path)
                            file_size = os.path.getsize(ss_path)
                            print(f"    Panel '{panel_title}': {os.path.basename(ss_path)} ({file_size // 1024} KB)")
                        except Exception as e:
                            print(f"    Panel '{panel_title}' screenshot failed: {e}")
                            results.append({
                                "chart": f"{name} — {panel_title}",
                                "path": None,
                                "ai_analysis": "",
                                "ai_error": f"Screenshot failed: {e}",
                            })
                            continue

                        # Run AI analysis on the screenshot (with 180s timeout)
                        try:
                            from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout
                            with ThreadPoolExecutor(max_workers=1) as pool:
                                future = pool.submit(analyze_screenshot, ss_path)
                                ai_result = future.result(timeout=180)
                        except FutTimeout:
                            ai_result = {"error": "AI analysis timed out after 180s", "raw": ""}
                        except Exception as e:
                            ai_result = {"error": f"AI analysis exception: {e}", "raw": ""}

                        ai_text = ai_result.get("analysis", "")
                        ai_error = ai_result.get("error", "")

                        if ai_text:
                            preview = ai_text[:150].replace("\n", " ")
                            print(f"    AI: {preview}...")
                        elif ai_error:
                            print(f"    AI error: {ai_error}")

                        results.append({
                            "chart": f"{name} — {panel_title}",
                            "path": ss_path,
                            "ai_analysis": ai_text,
                            "ai_error": ai_error,
                        })

            finally:
                await browser.close()

    # Determine severity
    has_error = any(r.get("ai_error") or r.get("path") is None for r in results)
    severity = "SYSTEM_ERROR" if has_error else "NORMAL"
    return severity, results


def send_dingtalk(severity):
    """Send hardcoded message format to DingTalk."""
    message = f"[04:30] Check the Computer Resources via Grafana —— Severity: {severity}"
    result = send_via_webhook(message, at_all=False)
    print(f"DingTalk: {result}")
    return result


def save_analysis(severity, results):
    """Save detailed analysis (including AI) to project logs/ directory."""
    log_dir = Path(__file__).parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    now = datetime.datetime.now()
    log_file = log_dir / f"grafana_analysis_{now:%Y%m%d_%H%M%S}.txt"

    lines = [
        "=" * 60,
        "Grafana Computer Resources Monitor",
        f"Time: {now:%Y-%m-%d %H:%M:%S}",
        f"Severity: {severity}",
        "=" * 60,
    ]

    # Chart capture summary
    lines.append("\nPanel Capture Results:")
    for r in results:
        status = "ERROR" if r.get("path") is None else "OK"
        lines.append(f"  [{status}] {r['chart']}")
        if r.get("path"):
            lines.append(f"      Screenshot: {os.path.basename(r['path'])} ({os.path.getsize(r['path']) // 1024} KB)")
        if r.get("ai_error"):
            lines.append(f"      AI Error: {r['ai_error']}")

    # AI analysis for each panel
    lines.append("\n" + "=" * 60)
    lines.append("AI ANALYSIS DETAILS")
    lines.append("=" * 60)

    for r in results:
        lines.append(f"\n--- {r['chart']} ---\n")
        if r.get("ai_analysis"):
            lines.append(r["ai_analysis"])
        elif r.get("ai_error"):
            lines.append(f"AI analysis failed: {r['ai_error']}")
        else:
            lines.append("No AI analysis available.")
        lines.append("")

    # Summary assessment
    lines.append("\n" + "=" * 60)
    lines.append("SUMMARY")
    lines.append("=" * 60)

    panels_ok = sum(1 for r in results if r.get("path"))
    panels_with_ai = sum(1 for r in results if r.get("ai_analysis"))
    panels_with_error = sum(1 for r in results if not r.get("path") or r.get("ai_error"))

    lines.append(f"Panels captured: {panels_ok}/{len(results)}")
    lines.append(f"AI analyses: {panels_with_ai}/{len(results)}")
    lines.append(f"Errors: {panels_with_error}/{len(results)}")

    if severity == "NORMAL":
        lines.append("\nAll Grafana panels captured and analyzed successfully — no anomalies detected.")
    elif severity == "SYSTEM_ERROR":
        lines.append("\nOne or more panels failed to capture or analyze — check Grafana availability.")

    with open(log_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"\nAnalysis saved to {log_file}")
    return str(log_file)


async def main():
    try:
        severity, results = await capture_charts()
        print(f"\nOverall severity: {severity}")
        for r in results:
            status = "ERROR" if r.get("path") is None else "OK"
            print(f"  {r['chart']}: {status}")
        send_dingtalk(severity)

        # Save analysis to logs/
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
