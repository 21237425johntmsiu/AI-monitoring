#!/usr/bin/env python3
"""
3PAR SSMC Monitor - Captures dashboard and alerts data with AI analysis.

This script:
1. Logs into 3PAR SSMC using saved session
2. Captures dashboard and alerts screenshots
3. Extracts DOM metrics from both pages
4. Runs AI analysis on screenshots
5. Returns structured report data
"""

import asyncio
from playwright.async_api import async_playwright
import json
import datetime
import os
import sys
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from threepar_token_manager import ThreeParTokenManager
from ai_analysis import analyze_dashboard_with_ai, analyze_alerts_with_ai
from config import (
    THREEPAR_HOST,
    THREEPAR_DASHBOARD,
    THREEPAR_ALERTS,
    SYSTEM_NAME,
    MEDIA_DIR,
    BROWSER_CONFIG,
    NAVIGATION_TIMEOUT,
    SPA_RENDER_WAIT,
    THRESHOLDS,
)


async def capture_dashboard():
    """Capture dashboard screenshot and extract data."""
    print("\n" + "=" * 60)
    print("CAPTURING 3PAR DASHBOARD")
    print("=" * 60)

    manager = ThreeParTokenManager()
    try:
        auth_data = await manager.ensure_fresh_session()
    except Exception as e:
        print(f"ERROR: Could not get session: {e}")
        return None

    browser = None
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=['--no-sandbox', '--disable-setuid-sandbox', '--ignore-certificate-errors']
            )
            context = await browser.new_context(
                ignore_https_errors=True,
                viewport={'width': 1920, 'height': 1080}
            )
            await context.add_cookies(auth_data['cookies'])
            page = await context.new_page()

            print(f"[1/3] Navigating to dashboard...")
            await page.goto(THREEPAR_DASHBOARD, wait_until='networkidle', timeout=NAVIGATION_TIMEOUT)
            await asyncio.sleep(SPA_RENDER_WAIT)

            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            screenshot_path = f"{MEDIA_DIR}/dashboard_{ts}.png"
            await page.screenshot(path=screenshot_path, full_page=True)
            print(f"   Screenshot: {os.path.basename(screenshot_path)}")

            print("[2/3] Extracting DOM metrics...")
            dom_data = await extract_dashboard_metrics(page)

    except Exception as e:
        print(f"   ERROR during capture: {e}")
        return {
            "type": "dashboard",
            "status": "ERROR",
            "error": str(e),
            "severity": "SYSTEM_ERROR",
        }
    finally:
        if browser:
            try:
                await browser.close()
            except Exception:
                pass

    print("[3/3] Running AI analysis...")
    ai_result = analyze_dashboard_with_ai(screenshot_path)

    # Merge: prefer AI results, fall back to DOM
    analysis = {
        "type": "dashboard",
        "timestamp": datetime.datetime.now().isoformat(),
        "screenshot_path": screenshot_path,
        "values": ai_result if "error" not in ai_result else dom_data,
        "severity": ai_result.get("severity", dom_data.get("severity", "UNKNOWN")),
        "ai_notes": ai_result.get("notes", ""),
    }
    if "error" in ai_result:
        analysis["ai_error"] = ai_result["error"]

    if "abnormalities" in ai_result and isinstance(ai_result["abnormalities"], list):
        analysis["abnormality_messages"] = ai_result["abnormalities"]
    else:
        analysis["abnormality_messages"] = dom_data.get("abnormalities", [])

    return analysis


async def capture_alerts():
    """Capture alerts screenshot and extract data."""
    print("\n" + "=" * 60)
    print("CAPTURING 3PAR ALERTS")
    print("=" * 60)

    manager = ThreeParTokenManager()
    try:
        auth_data = await manager.ensure_fresh_session()
    except Exception as e:
        print(f"ERROR: Could not get session: {e}")
        return None

    browser = None
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=['--no-sandbox', '--disable-setuid-sandbox', '--ignore-certificate-errors']
            )
            context = await browser.new_context(
                ignore_https_errors=True,
                viewport={'width': 1920, 'height': 1080}
            )
            await context.add_cookies(auth_data['cookies'])
            page = await context.new_page()

            print(f"[1/3] Navigating to alerts...")
            await page.goto(THREEPAR_ALERTS, wait_until='networkidle', timeout=NAVIGATION_TIMEOUT)
            await asyncio.sleep(SPA_RENDER_WAIT)

            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            screenshot_path = f"{MEDIA_DIR}/alerts_{ts}.png"
            await page.screenshot(path=screenshot_path, full_page=True)
            print(f"   Screenshot: {os.path.basename(screenshot_path)}")

            print("[2/3] Extracting DOM metrics...")
            dom_data = await extract_alerts_metrics(page)

    except Exception as e:
        print(f"   ERROR during capture: {e}")
        return {
            "type": "alerts",
            "status": "ERROR",
            "error": str(e),
            "severity": "SYSTEM_ERROR",
        }
    finally:
        if browser:
            try:
                await browser.close()
            except Exception:
                pass

    print("[3/3] Running AI analysis...")
    ai_result = analyze_alerts_with_ai(screenshot_path)

    analysis = {
        "type": "alerts",
        "timestamp": datetime.datetime.now().isoformat(),
        "screenshot_path": screenshot_path,
        "values": ai_result if "error" not in ai_result else dom_data,
        "severity": ai_result.get("severity", dom_data.get("severity", "UNKNOWN")),
        "ai_notes": ai_result.get("notes", ""),
    }
    if "error" in ai_result:
        analysis["ai_error"] = ai_result["error"]

    if "abnormalities" in ai_result and isinstance(ai_result["abnormalities"], list):
        analysis["abnormality_messages"] = ai_result["abnormalities"]
    else:
        analysis["abnormality_messages"] = dom_data.get("abnormalities", [])

    return analysis


async def extract_dashboard_metrics(page):
    """Extract metrics from dashboard page DOM."""
    metrics = {
        "timestamp": datetime.datetime.now().isoformat(),
        "values": {},
        "abnormalities": [],
        "severity": "NORMAL",
    }

    try:
        page_text = await page.inner_text('body')

        def find_number(pattern, text):
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                val = match.group(1).replace(',', '')
                try:
                    return float(val)
                except ValueError:
                    return None
            return None

        def find_pct(pattern, text):
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                val = match.group(1).replace('%', '').replace(',', '')
                try:
                    return float(val)
                except ValueError:
                    return None
            return None

        # Total Capacity
        total_pct = find_pct(r'Total Capacity\s*(\d+)%', page_text)
        if total_pct is not None:
            metrics["values"]["total_capacity_pct"] = total_pct

        allocated_gib = find_number(r'Allocated\s*([\d,]+)\s*GiB', page_text)
        if allocated_gib is not None:
            metrics["values"]["total_allocated_gib"] = allocated_gib

        free_gib = find_number(r'Free\s*([\d,]+)\s*GiB', page_text)
        if free_gib is not None:
            metrics["values"]["total_free_gib"] = free_gib

        total_gib = find_number(r'Total\s*([\d,]+)\s*GiB', page_text)
        if total_gib is not None:
            metrics["values"]["total_gib"] = total_gib

        # SSD/FC/NL
        ssd_pct = find_pct(r'SSD.*?(\d+)%', page_text)
        if ssd_pct is not None:
            metrics["values"]["ssd_capacity_pct"] = ssd_pct

        fc_pct = find_pct(r'FC.*?(\d+)%', page_text)
        if fc_pct is not None:
            metrics["values"]["fc_capacity_pct"] = fc_pct

        # Compaction
        comp_match = re.search(r'([\d.]+:\d+)\s*Overall compaction', page_text, re.IGNORECASE)
        if comp_match:
            metrics["values"]["compaction_ratio"] = comp_match.group(1)

        # Unprotected volumes
        unprot_match = re.search(r'Unprotected.*?(\d+)\s*Volumes', page_text, re.IGNORECASE)
        if unprot_match:
            metrics["values"]["unprotected_volumes"] = int(unprot_match.group(1))

        unprot_gib = find_number(r'Unprotected.*?([\d,]+\.?\d*)\s*GiB', page_text)
        if unprot_gib is not None:
            metrics["values"]["unprotected_gib"] = unprot_gib

        # RMC configured
        rmc_configured = "Configure RMC" not in page_text and "RMC" in page_text
        metrics["values"]["rmc_configured"] = rmc_configured

        # Check abnormalities
        if total_pct is not None and total_pct > THRESHOLDS["total_capacity_pct"]:
            metrics["abnormalities"].append(
                f"Total capacity {total_pct}% exceeds threshold {THRESHOLDS['total_capacity_pct']}%"
            )
            metrics["severity"] = "CRITICAL" if total_pct > 90 else "WARNING"

        if ssd_pct is not None and ssd_pct > THRESHOLDS["ssd_capacity_pct"]:
            metrics["abnormalities"].append(
                f"SSD capacity {ssd_pct}% exceeds threshold {THRESHOLDS['ssd_capacity_pct']}%"
            )
            if metrics["severity"] != "CRITICAL":
                metrics["severity"] = "CRITICAL" if ssd_pct > 90 else "WARNING"

        if metrics["values"].get("unprotected_volumes", 0) > THRESHOLDS["unprotected_volumes"]:
            metrics["abnormalities"].append(
                f"{metrics['values']['unprotected_volumes']} volumes ({metrics['values'].get('unprotected_gib', 0)} GiB) are UNPROTECTED"
            )
            metrics["severity"] = "CRITICAL"

        if not metrics["values"].get("rmc_configured", True):
            metrics["abnormalities"].append("RMC protection is NOT configured")
            if metrics["severity"] == "NORMAL":
                metrics["severity"] = "WARNING"

    except Exception as e:
        metrics["error"] = str(e)
        metrics["severity"] = "UNKNOWN"

    return metrics


async def extract_alerts_metrics(page):
    """Extract metrics from alerts page DOM."""
    metrics = {
        "timestamp": datetime.datetime.now().isoformat(),
        "values": {},
        "abnormalities": [],
        "severity": "NORMAL",
    }

    try:
        page_text = await page.inner_text('body')

        # Total alerts count
        total_match = re.search(r'(\d+)\s*matches', page_text, re.IGNORECASE)
        if total_match:
            metrics["values"]["total_alerts"] = int(total_match.group(1))

        # Count recurring alert messages
        alert_msg = "Could not connect to sqlite database"
        alert_count = page_text.count(alert_msg)
        if alert_count > 0:
            metrics["values"]["sqlite_db_errors"] = alert_count
            metrics["abnormalities"].append(
                f"sqlite database error recurring {alert_count} times: '{alert_msg}'"
            )
            metrics["severity"] = "CRITICAL" if alert_count > 50 else "WARNING"

        # Count New/Running/Failed states
        new_count = page_text.count("New")
        running_count = page_text.count("Running")
        failed_count = page_text.count("Failed")

        metrics["values"]["new_alerts"] = new_count
        metrics["values"]["running_alerts"] = running_count
        metrics["values"]["failed_alerts"] = failed_count

        if failed_count > 0:
            metrics["abnormalities"].append(f"{failed_count} alerts in Failed state")
            metrics["severity"] = "CRITICAL"

        total = metrics["values"].get("total_alerts", 0)
        if total > THRESHOLDS["new_alerts_critical"]:
            metrics["abnormalities"].append(f"{total} total alerts exceeds critical threshold")
            metrics["severity"] = "CRITICAL"
        elif total > THRESHOLDS["new_alerts_warning"]:
            metrics["abnormalities"].append(f"{total} total alerts exceeds warning threshold")
            if metrics["severity"] == "NORMAL":
                metrics["severity"] = "WARNING"

    except Exception as e:
        metrics["error"] = str(e)
        metrics["severity"] = "UNKNOWN"

    return metrics


async def capture_all():
    """Capture both dashboard and alerts in sequence."""
    print("\n" + "=" * 60)
    print("3PAR SSMC FULL CAPTURE")
    print("=" * 60)

    dashboard = await capture_dashboard()
    alerts = await capture_alerts()

    return {
        "dashboard": dashboard,
        "alerts": alerts,
        "system_name": SYSTEM_NAME,
        "timestamp": datetime.datetime.now().isoformat(),
    }


if __name__ == "__main__":
    result = asyncio.run(capture_all())
    print(json.dumps(result, indent=2, ensure_ascii=False))
