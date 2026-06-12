#!/usr/bin/env python3
"""
3PAR SSMC Monitor — Run Once (PROD + DR + UAT)

Unified flow for all three environments:
  1. Fetch system spec (REST API) for PROD, DR, UAT
  2. Capture dashboard + alerts (Playwright) for each
  3. AI analysis per system (spec context + screenshots)
  4. Combined report → DingTalk + logs/

This is the main entry point — single execution.
"""

import asyncio
import json
import datetime
import os
import sys
import re
import base64
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from fetch_system_spec import fetch_system_specs
from dingtalk_sender import send_via_webhook
from threepar_token_manager import ThreeParTokenManager
from config import SYSTEMS, SYSTEM_NAME, MEDIA_DIR, SPA_RENDER_WAIT
from prompt_manager import prompt_manager

# DashScope client
from openai import OpenAI
ai_client = OpenAI(
    api_key=os.getenv("DASHSCOPE2_API_KEY"),
    base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
)


# ---------------------------------------------------------------------------
# Spec fetch
# ---------------------------------------------------------------------------

def fetch_all_specs():
    """Fetch system spec for all three systems. Returns dict keyed by system key."""
    print("\n" + "=" * 60)
    print("FETCHING SYSTEM SPECS (REST API)")
    print("=" * 60)
    results = {}
    for key, cfg in SYSTEMS.items():
        try:
            specs = fetch_system_specs(key, cfg)
            results[key] = specs
            sys_info = specs.get("system", {})
            print(f"  {key}: {sys_info.get('name', 'N/A')} "
                  f"({sys_info.get('state', 'N/A')}) — "
                  f"nodes={specs.get('control_nodes', {}).get('total', 0)}, "
                  f"hosts={specs.get('hosts', {}).get('total', 0)}, "
                  f"cpgs={specs.get('cpgs', {}).get('total', 0)}")
        except Exception as e:
            print(f"  {key}: FAILED — {e}")
            results[key] = {"system_key": key, "name": cfg["name"], "host": cfg["host"],
                            "fetch_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
                            "error": str(e)}

    # Save combined multi-system JSON
    combined = {
        "fetch_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
        "systems": results,
    }
    json_path = Path(__file__).parent / "system_spec.json"
    with open(json_path, "w") as f:
        json.dump(combined, f, indent=2, ensure_ascii=False)

    # Save combined text summary
    txt_path = Path(__file__).parent / "system_spec.txt"
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(_build_multi_spec_text(results))

    return results


def _build_multi_spec_text(results):
    """Build human-readable text summary for all systems."""
    lines = []
    for key in ["PROD", "DR", "UAT"]:
        spec = results.get(key, {})
        sys_info = spec.get("system", {})
        cn = spec.get("control_nodes", {})
        cpgs = spec.get("cpgs", {})
        hosts = spec.get("hosts", {})
        ports = spec.get("ports", {})
        recent = spec.get("recent_alerts", {})

        lines.append("=" * 70)
        lines.append(f"[{key}] {spec.get('name', '?')}  ({spec.get('host', '?')})")
        lines.append(f"Fetch Time: {spec.get('fetch_time', '?')}")
        lines.append("=" * 70)

        if sys_info:
            for k in ["name", "systemWWN", "model", "serialNumber", "state"]:
                lines.append(f"  {k:20s}: {sys_info.get(k, 'N/A')}")
            lines.append("")

        if cn:
            nodes = cn.get("nodes", [])
            online = sum(1 for n in nodes if n.get("online"))
            lines.append(f"  Control Nodes: {cn.get('total', 0)} total, {online} online")
            for n in nodes:
                lines.append(f"    {n.get('name', '?')}: {n.get('state', '?')}, cache={n.get('cacheEnabledPct', '?')}%, "
                             f"LED={n.get('systemLED', '?')}, uptime={n.get('uptime', '?')}")
            lines.append("")

        if hosts:
            lines.append(f"  Hosts: {hosts.get('total', 0)}")
            for h in hosts.get("hosts", []):
                lines.append(f"    {h.get('name', '?')}: {h.get('os', '?')}, {h.get('exported_gib', 0):.0f} GiB, "
                             f"paths={h.get('active_paths', 0)}")
            lines.append("")

        if cpgs:
            lines.append(f"  CPGs: {cpgs.get('total', 0)}")
            for c in cpgs.get("cpgs", []):
                if c.get("max_gib", 0) > 0:
                    flag = " **CRITICAL**" if c.get("usage_pct", 0) > 95 else (" **WARNING**" if c.get("usage_pct", 0) > 85 else "")
                    lines.append(f"    {c['name']}: {c['usage_pct']}% ({c['online_gib']:.0f}/{c['max_gib']:.0f} GiB) "
                                 f"{c.get('compaction', '-')} {c.get('type', '')} {flag}")
            lines.append("")

        if ports:
            offline = [p["name"] for p in ports.get("ports", []) if p.get("state") == "Offline"]
            lines.append(f"  Ports: {ports.get('total', 0)} total" + (f" | Offline: {', '.join(offline)}" if offline else ""))
            lines.append("")

        if recent:
            lines.append(f"  Alerts (1h): {recent.get('count', 0)}")
            lines.append("")

        lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Playwright capture (per system)
# ---------------------------------------------------------------------------

async def capture_all_for_system(system_key, spec_data=None):
    """Capture dashboard + alerts + 7day alerts screenshots and DOM metrics for one system."""
    cfg = SYSTEMS[system_key]
    host = cfg["host"]
    login_url = f"{host}/#/login"
    dashboard_url = f"{host}/#/dashboard"
    alerts_url = (
        f"{host}/#/activity/r/activity/REST/activityviewservice/"
        f"systems/{cfg.get('system_id', '')}/alerts/"
        "dccc7c718a2bde7c00c60b91f4f1e8db"
        "?f_q=activityState%3ANew%20activityState%3ARunning%20activityState%3AFailed%20status%3AWarning"
        "&f_sort=created%3Adesc"
    )
    alerts_7d_url = (
        f"{host}/#/activity/r/activity/REST/activityviewservice/"
        f"systems/{cfg.get('system_id', '')}/alerts/"
        "a2445a2be8788e6d0710e135eca4093d"
        "?f_q=status%3ACritical%20status%3AWarning%20status%3AUnknown"
        "&f_sort=created%3Adesc"
    )
    hw_nodes_url = f"{host}/#/hw-controller-nodes/show/overview/r/system/REST"
    sys_name = cfg["name"]
    sys_id = cfg.get("system_id", "")
    spa_wait = SPA_RENDER_WAIT  # 60s — allow SPA charts/widgets to fully render
    print(f"  [{system_key}] SPA render wait: {spa_wait}s per capture")

    # Get session
    manager = ThreeParTokenManager(system_key)
    try:
        auth_data = await manager.ensure_fresh_session()
    except Exception as e:
        print(f"  [{system_key}] ERROR: Could not get session: {e}")
        return None

    result = {"system_key": system_key, "system_name": sys_name, "system_id": sys_id}

    browser = None
    dash_path = ""
    alerts_path = ""
    alerts_7d_path = ""
    hw_nodes_path = ""
    dom_dash = {"values": {}, "abnormalities": [], "severity": "UNKNOWN"}
    dom_alerts = {"values": {}, "abnormalities": [], "severity": "UNKNOWN"}
    dom_alerts_7d = {"values": {}, "abnormalities": [], "severity": "UNKNOWN"}
    dom_hw_nodes = {"values": {}, "abnormalities": [], "severity": "UNKNOWN"}
    try:
        from playwright.async_api import async_playwright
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

            # Dashboard
            page = await context.new_page()
            print(f"  [{system_key}] Capturing dashboard...")
            try:
                await page.goto(dashboard_url, wait_until='domcontentloaded', timeout=60000)
                await asyncio.sleep(spa_wait)
                # Scroll to top (SPA may render with mid-scroll position)
                await page.evaluate("window.scrollTo(0, 0); document.querySelectorAll('[class*=scroll],[style*=overflow]').forEach(el => el.scrollTo(0, 0))")
                await asyncio.sleep(0.3)
                ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                dash_path = str(MEDIA_DIR / f"dashboard_{system_key}_{ts}.png")
                await page.screenshot(path=dash_path, full_page=True)
                dash_text = await page.inner_text('body')
                dom_dash = extract_dashboard_metrics(dash_text)
            except Exception as e:
                print(f"  [{system_key}] Dashboard capture failed: {e}")
                dom_dash = {"values": {}, "abnormalities": [f"Dashboard capture failed: {e}"], "severity": "SYSTEM_ERROR"}
                dash_path = ""

            # Alerts
            page2 = await context.new_page()
            print(f"  [{system_key}] Capturing alerts...")
            try:
                await page2.goto(alerts_url, wait_until='domcontentloaded', timeout=60000)
                await asyncio.sleep(spa_wait)
                # Scroll to top (SPA may render with mid-scroll position)
                await page2.evaluate("window.scrollTo(0, 0); document.querySelectorAll('[class*=scroll],[style*=overflow]').forEach(el => el.scrollTo(0, 0))")
                await asyncio.sleep(0.3)
                ts2 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                alerts_path = str(MEDIA_DIR / f"alerts_{system_key}_{ts2}.png")
                await page2.screenshot(path=alerts_path, full_page=True)
                alerts_text = await page2.inner_text('body')
                dom_alerts = extract_alerts_metrics(alerts_text)
            except Exception as e:
                print(f"  [{system_key}] Alerts capture failed: {e}")
                dom_alerts = {"values": {}, "abnormalities": [f"Alerts capture failed: {e}"], "severity": "SYSTEM_ERROR"}
                alerts_path = ""

            # 7-Day Alerts (Critical/Warning/Unknown)
            page3 = await context.new_page()
            print(f"  [{system_key}] Capturing 7-day alerts...")
            try:
                await page3.goto(alerts_7d_url, wait_until='domcontentloaded', timeout=60000)
                await asyncio.sleep(spa_wait)
                # Scroll to top (SPA may render with mid-scroll position)
                await page3.evaluate("window.scrollTo(0, 0); document.querySelectorAll('[class*=scroll],[style*=overflow]').forEach(el => el.scrollTo(0, 0))")
                await asyncio.sleep(0.3)
                ts3 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                alerts_7d_path = str(MEDIA_DIR / f"alerts_7d_{system_key}_{ts3}.png")
                await page3.screenshot(path=alerts_7d_path, full_page=True)
                alerts_7d_text = await page3.inner_text('body')
                dom_alerts_7d = extract_alerts_7d_metrics(alerts_7d_text)
            except Exception as e:
                print(f"  [{system_key}] 7-day alerts capture failed: {e}")
                dom_alerts_7d = {"values": {}, "abnormalities": [f"7-day alerts capture failed: {e}"], "severity": "SYSTEM_ERROR"}
                alerts_7d_path = ""

            # Hardware Controller Nodes
            page4 = await context.new_page()
            print(f"  [{system_key}] Capturing HW controller nodes...")
            try:
                await page4.goto(hw_nodes_url, wait_until='domcontentloaded', timeout=60000)
                await asyncio.sleep(spa_wait)
                # Scroll to top (SPA may render with mid-scroll position)
                await page4.evaluate("window.scrollTo(0, 0); document.querySelectorAll('[class*=scroll],[style*=overflow]').forEach(el => el.scrollTo(0, 0))")
                await asyncio.sleep(0.3)
                ts4 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                hw_nodes_path = str(MEDIA_DIR / f"hw_nodes_{system_key}_{ts4}.png")
                await page4.screenshot(path=hw_nodes_path, full_page=True)
                hw_nodes_text = await page4.inner_text('body')
                dom_hw_nodes = extract_hw_nodes_metrics(hw_nodes_text)
            except Exception as e:
                print(f"  [{system_key}] HW controller nodes capture failed: {e}")
                dom_hw_nodes = {"values": {}, "abnormalities": [f"HW controller nodes capture failed: {e}"], "severity": "SYSTEM_ERROR"}
                hw_nodes_path = ""

    except Exception as e:
        print(f"  [{system_key}] Browser error: {e}")
        return None
    finally:
        if browser:
            try:
                await browser.close()
            except Exception:
                pass

    if not dash_path or not alerts_path or not alerts_7d_path or not hw_nodes_path:
        print(f"  [{system_key}] Missing screenshots, using fallback DOM data")

    # AI analysis — dashboard
    if dash_path:
        print(f"  [{system_key}] AI analyzing dashboard...")
        ai_dash, dash_prompt = await asyncio.to_thread(analyze_dashboard, dash_path, system_key, spec_data)
        # Store PROD results in prompt_manager history for DR/UAT reference
        if system_key == "PROD" and "error" not in ai_dash:
            prompt_manager.store_analysis(system_key, "dashboard", ai_dash)
    else:
        ai_dash = {"error": "No screenshot"}

    # AI analysis — alerts
    if alerts_path:
        print(f"  [{system_key}] AI analyzing alerts...")
        ai_alerts, alerts_prompt = await asyncio.to_thread(analyze_alerts, alerts_path, system_key, spec_data)
        # Store PROD results in prompt_manager history for DR/UAT reference
        if system_key == "PROD" and "error" not in ai_alerts:
            prompt_manager.store_analysis(system_key, "alerts", ai_alerts)
    else:
        ai_alerts = {"error": "No screenshot"}

    # AI analysis — 7-day alerts (Critical/Warning/Unknown)
    if alerts_7d_path:
        print(f"  [{system_key}] AI analyzing 7-day alerts...")
        ai_alerts_7d, alerts_7d_prompt = await asyncio.to_thread(analyze_alerts_7d, alerts_7d_path, system_key, spec_data)
        # Store PROD results in prompt_manager history for DR/UAT reference
        if system_key == "PROD" and "error" not in ai_alerts_7d:
            prompt_manager.store_analysis(system_key, "alerts_7d", ai_alerts_7d)
    else:
        ai_alerts_7d = {"error": "No screenshot"}

    # AI analysis — HW controller nodes
    if hw_nodes_path:
        print(f"  [{system_key}] AI analyzing HW controller nodes...")
        ai_hw_nodes, hw_nodes_prompt = await asyncio.to_thread(analyze_hw_nodes, hw_nodes_path, system_key, spec_data)
        # Store PROD results in prompt_manager history for DR/UAT reference
        if system_key == "PROD" and "error" not in ai_hw_nodes:
            prompt_manager.store_analysis(system_key, "hw_nodes", ai_hw_nodes)
    else:
        ai_hw_nodes = {"error": "No screenshot"}

    result["dashboard"] = {"values": ai_dash if "error" not in ai_dash else dom_dash.get("values", {}),
                           "severity": ai_dash.get("severity", dom_dash.get("severity", "UNKNOWN")),
                           "ai_notes": ai_dash.get("notes", ""),
                           "screenshot_path": dash_path}
    if "abnormalities" in ai_dash and isinstance(ai_dash.get("abnormalities"), list):
        result["dashboard"]["abnormality_messages"] = ai_dash["abnormalities"]
    else:
        result["dashboard"]["abnormality_messages"] = dom_dash.get("abnormalities", [])

    result["alerts"] = {"values": ai_alerts if "error" not in ai_alerts else dom_alerts.get("values", {}),
                        "severity": ai_alerts.get("severity", dom_alerts.get("severity", "UNKNOWN")),
                        "ai_notes": ai_alerts.get("notes", ""),
                        "screenshot_path": alerts_path}
    if "abnormalities" in ai_alerts and isinstance(ai_alerts.get("abnormalities"), list):
        result["alerts"]["abnormality_messages"] = ai_alerts["abnormalities"]
    else:
        result["alerts"]["abnormality_messages"] = dom_alerts.get("abnormalities", [])

    result["alerts_7d"] = {"values": ai_alerts_7d if "error" not in ai_alerts_7d else dom_alerts_7d.get("values", {}),
                           "severity": ai_alerts_7d.get("severity", dom_alerts_7d.get("severity", "UNKNOWN")),
                           "ai_notes": ai_alerts_7d.get("notes", ""),
                           "screenshot_path": alerts_7d_path}
    if "abnormalities" in ai_alerts_7d and isinstance(ai_alerts_7d.get("abnormalities"), list):
        result["alerts_7d"]["abnormality_messages"] = ai_alerts_7d["abnormalities"]
    else:
        result["alerts_7d"]["abnormality_messages"] = dom_alerts_7d.get("abnormalities", [])

    result["hw_nodes"] = {"values": ai_hw_nodes if "error" not in ai_hw_nodes else dom_hw_nodes.get("values", {}),
                          "severity": ai_hw_nodes.get("severity", dom_hw_nodes.get("severity", "UNKNOWN")),
                          "ai_notes": ai_hw_nodes.get("notes", ""),
                          "screenshot_path": hw_nodes_path}
    if "abnormalities" in ai_hw_nodes and isinstance(ai_hw_nodes.get("abnormalities"), list):
        result["hw_nodes"]["abnormality_messages"] = ai_hw_nodes["abnormalities"]
    else:
        result["hw_nodes"]["abnormality_messages"] = dom_hw_nodes.get("abnormalities", [])

    return result


def extract_dashboard_metrics(page_text):
    """Extract metrics from dashboard page DOM text."""
    metrics = {"values": {}, "abnormalities": [], "severity": "NORMAL"}

    def find_pct(pattern, text):
        import re
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            v = m.group(1).replace('%', '').replace(',', '')
            try:
                return float(v)
            except ValueError:
                return None
        return None

    def find_number(pattern, text):
        import re
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            v = m.group(1).replace(',', '')
            try:
                return float(v)
            except ValueError:
                return None
        return None

    total_pct = find_pct(r'Total Capacity\s*(\d+)%', page_text)
    if total_pct is not None:
        metrics["values"]["total_capacity_pct"] = total_pct

    ssd_pct = find_pct(r'SSD.*?(\d+)%', page_text)
    if ssd_pct is not None:
        metrics["values"]["ssd_capacity_pct"] = ssd_pct

    fc_pct = find_pct(r'FC.*?(\d+)%', page_text)
    if fc_pct is not None:
        metrics["values"]["fc_capacity_pct"] = fc_pct

    comp_match = re.search(r'([\d.]+:\d+)\s*Overall compaction', page_text, re.IGNORECASE)
    if comp_match:
        metrics["values"]["compaction_ratio"] = comp_match.group(1)

    unprot_match = re.search(r'Unprotected.*?(\d+)\s*Volumes', page_text, re.IGNORECASE)
    if unprot_match:
        metrics["values"]["unprotected_volumes"] = int(unprot_match.group(1))

    rmc_configured = "Configure RMC" not in page_text and "RMC" in page_text
    metrics["values"]["rmc_configured"] = rmc_configured

    # Abnormalities
    if total_pct is not None and total_pct > 80:
        metrics["abnormalities"].append(f"Total capacity {total_pct}% exceeds warning threshold")
        if total_pct > 90:
            metrics["severity"] = "CRITICAL"
        else:
            metrics["severity"] = "WARNING"

    if ssd_pct is not None and ssd_pct > 80:
        metrics["abnormalities"].append(f"SSD capacity {ssd_pct}% exceeds warning threshold")
        if ssd_pct > 90:
            metrics["severity"] = "CRITICAL"
        elif metrics["severity"] == "NORMAL":
            metrics["severity"] = "WARNING"

    if metrics["values"].get("unprotected_volumes", 0) > 0:
        metrics["abnormalities"].append(f"{metrics['values']['unprotected_volumes']} unprotected volumes detected")
        metrics["severity"] = "CRITICAL"

    if not metrics["values"].get("rmc_configured", True):
        metrics["abnormalities"].append("RMC protection is NOT configured")
        if metrics["severity"] == "NORMAL":
            metrics["severity"] = "WARNING"

    return metrics


def extract_alerts_metrics(page_text):
    """Extract metrics from alerts page DOM text."""
    metrics = {"values": {}, "abnormalities": [], "severity": "NORMAL"}

    total_match = re.search(r'(\d+)\s*matches', page_text, re.IGNORECASE)
    if total_match:
        metrics["values"]["total_alerts"] = int(total_match.group(1))

    alert_msg = "Could not connect to sqlite database"
    alert_count = page_text.count(alert_msg)
    if alert_count > 0:
        metrics["values"]["sqlite_db_errors"] = alert_count
        metrics["abnormalities"].append(f"SQLite DB error recurring {alert_count} times")
        metrics["severity"] = "CRITICAL" if alert_count > 50 else "WARNING"

    failed_count = page_text.count("Failed")
    if failed_count > 0:
        metrics["abnormalities"].append(f"{failed_count} alerts in Failed state")
        metrics["severity"] = "CRITICAL"

    total = metrics["values"].get("total_alerts", 0)
    if total > 50:
        metrics["abnormalities"].append(f"{total} total alerts exceeds critical threshold")
        metrics["severity"] = "CRITICAL"
    elif total > 10:
        metrics["abnormalities"].append(f"{total} total alerts exceeds warning threshold")
        if metrics["severity"] == "NORMAL":
            metrics["severity"] = "WARNING"

    return metrics


def extract_alerts_7d_metrics(page_text):
    """Extract metrics from 7-day alerts page (Critical/Warning/Unknown)."""
    metrics = {"values": {}, "abnormalities": [], "severity": "NORMAL"}

    total_match = re.search(r'(\d+)\s*matches', page_text, re.IGNORECASE)
    if total_match:
        metrics["values"]["total_alerts_7d"] = int(total_match.group(1))

    critical_count = page_text.count("Critical")
    warning_count = page_text.count("Warning")
    if critical_count > 0:
        metrics["values"]["critical_alerts_7d"] = critical_count
        metrics["abnormalities"].append(f"{critical_count} Critical alerts in 7-day window")
        metrics["severity"] = "CRITICAL"
    if warning_count > 0:
        metrics["values"]["warning_alerts_7d"] = warning_count
        if metrics["severity"] == "NORMAL":
            metrics["severity"] = "WARNING"

    total = metrics["values"].get("total_alerts_7d", 0)
    if total > 20:
        metrics["abnormalities"].append(f"{total} total alerts in 7-day window exceeds threshold")
        metrics["severity"] = "CRITICAL"
    elif total > 5:
        metrics["abnormalities"].append(f"{total} total alerts in 7-day window")
        if metrics["severity"] == "NORMAL":
            metrics["severity"] = "WARNING"

    return metrics


def extract_hw_nodes_metrics(page_text):
    """Extract metrics from HW controller nodes page DOM text."""
    metrics = {"values": {}, "abnormalities": [], "severity": "NORMAL"}

    # Count nodes
    online = page_text.count("Online")
    offline = page_text.count("Offline")
    degraded = page_text.count("Degraded")
    metrics["values"]["online_nodes"] = online
    metrics["values"]["offline_nodes"] = offline
    metrics["values"]["degraded_nodes"] = degraded
    metrics["values"]["total_nodes"] = online + offline + degraded

    # Check for critical LED states
    critical_led = page_text.count("Critical")
    warning_led = page_text.count("Warning")
    if critical_led > 0:
        metrics["abnormalities"].append(f"{critical_led} controller node(s) with Critical LED")
        metrics["severity"] = "CRITICAL"
    if warning_led > 0:
        metrics["abnormalities"].append(f"{warning_led} controller node(s) with Warning LED")
        if metrics["severity"] == "NORMAL":
            metrics["severity"] = "WARNING"

    if offline > 0:
        metrics["abnormalities"].append(f"{offline} controller node(s) Offline")
        metrics["severity"] = "CRITICAL"
    if degraded > 0:
        metrics["abnormalities"].append(f"{degraded} controller node(s) Degraded")
        metrics["severity"] = "CRITICAL"

    # Check cache status
    cache_match = re.search(r'cache[:\s]+(\d+)%', page_text, re.IGNORECASE)
    if cache_match:
        cache_pct = int(cache_match.group(1))
        metrics["values"]["cache_pct"] = cache_pct
        if cache_pct < 50:
            metrics["abnormalities"].append(f"Cache at {cache_pct}% — below expected level")
            if metrics["severity"] == "NORMAL":
                metrics["severity"] = "WARNING"

    return metrics

def _encode_image(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def _call_ai(messages):
    """Send multimodal messages to AI and parse JSON response."""
    try:
        completion = ai_client.chat.completions.create(
            model="qwen3.5-flash", messages=messages
        )
        output = completion.choices[0].message.content
        start = output.find("{")
        end = output.rfind("}") + 1
        if start != -1 and end != 0:
            return json.loads(output[start:end])
        return {"error": "No JSON found", "raw": output}
    except Exception as e:
        return {"error": f"AI API exception: {e}"}


def _build_system_spec_context(system_key, spec_data):
    """Build spec context string for a single system's AI prompt."""
    from prompt_manager import _format_single_summary
    if spec_data:
        summary = _format_single_summary(spec_data)
        return summary
    return f"  [{system_key}] System spec data not available"


def analyze_dashboard(screenshot_path, system_key, spec_data):
    """Analyze dashboard screenshot using prompt from prompts/ dir.

    Returns (ai_result_dict, prompt_text) tuple.
    """
    spec_context = _build_system_spec_context(system_key, spec_data)
    cfg = SYSTEMS.get(system_key, {})
    # For DR/UAT, include PROD analysis as comparison context
    prod_analysis = ""
    if system_key != "PROD":
        prod_analysis = prompt_manager.get_prod_analysis_context()
    prompt = prompt_manager.format_prompt(
        "threepar_dashboard",
        system_key=system_key,
        system_name=cfg.get("name", "?"),
        host=cfg.get("host", "?"),
        model=cfg.get("model", "?"),
        spec_context=spec_context,
        prod_analysis=prod_analysis,
    )
    image_b64 = _encode_image(screenshot_path)
    messages = [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
        {"type": "text", "text": prompt}
    ]}]
    return _call_ai(messages), prompt


def analyze_alerts(screenshot_path, system_key, spec_data):
    """Analyze alerts screenshot using prompt from prompts/ dir.

    Returns (ai_result_dict, prompt_text) tuple.
    """
    spec_context = _build_system_spec_context(system_key, spec_data)
    cfg = SYSTEMS.get(system_key, {})
    current_date = datetime.datetime.now().strftime("%Y-%m-%d (%A)")
    # For DR/UAT, include PROD analysis as comparison context
    prod_analysis = ""
    if system_key != "PROD":
        prod_analysis = prompt_manager.get_prod_analysis_context()
    prompt = prompt_manager.format_prompt(
        "threepar_alerts",
        system_key=system_key,
        system_name=cfg.get("name", "?"),
        host=cfg.get("host", "?"),
        model=cfg.get("model", "?"),
        spec_context=spec_context,
        current_date=current_date,
        prod_analysis=prod_analysis,
    )
    image_b64 = _encode_image(screenshot_path)
    messages = [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
        {"type": "text", "text": prompt}
    ]}]
    return _call_ai(messages), prompt


def analyze_alerts_7d(screenshot_path, system_key, spec_data):
    """Analyze 7-day alerts screenshot (Critical/Warning/Unknown) using prompt from prompts/ dir.

    Returns (ai_result_dict, prompt_text) tuple.
    """
    spec_context = _build_system_spec_context(system_key, spec_data)
    cfg = SYSTEMS.get(system_key, {})
    current_date = datetime.datetime.now().strftime("%Y-%m-%d (%A)")
    # For DR/UAT, include PROD analysis as comparison context
    prod_analysis = ""
    if system_key != "PROD":
        prod_analysis = prompt_manager.get_prod_analysis_context()
    prompt = prompt_manager.format_prompt(
        "threepar_alerts_7d",
        system_key=system_key,
        system_name=cfg.get("name", "?"),
        host=cfg.get("host", "?"),
        model=cfg.get("model", "?"),
        spec_context=spec_context,
        current_date=current_date,
        prod_analysis=prod_analysis,
    )
    image_b64 = _encode_image(screenshot_path)
    messages = [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
        {"type": "text", "text": prompt}
    ]}]
    return _call_ai(messages), prompt


def analyze_hw_nodes(screenshot_path, system_key, spec_data):
    """Analyze HW controller nodes screenshot using prompt from prompts/ dir.

    Returns (ai_result_dict, prompt_text) tuple.
    """
    spec_context = _build_system_spec_context(system_key, spec_data)
    cfg = SYSTEMS.get(system_key, {})
    current_date = datetime.datetime.now().strftime("%Y-%m-%d (%A)")
    # For DR/UAT, include PROD analysis as comparison context
    prod_analysis = ""
    if system_key != "PROD":
        prod_analysis = prompt_manager.get_prod_analysis_context()
    prompt = prompt_manager.format_prompt(
        "threepar_hw_nodes",
        system_key=system_key,
        system_name=cfg.get("name", "?"),
        host=cfg.get("host", "?"),
        model=cfg.get("model", "?"),
        spec_context=spec_context,
        current_date=current_date,
        prod_analysis=prod_analysis,
    )
    image_b64 = _encode_image(screenshot_path)
    messages = [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
        {"type": "text", "text": prompt}
    ]}]
    return _call_ai(messages), prompt

def build_per_system_report(capture_result, spec_data):
    """Build report for one system."""
    dashboard = capture_result.get("dashboard", {})
    alerts = capture_result.get("alerts", {})
    alerts_7d = capture_result.get("alerts_7d", {})
    hw_nodes = capture_result.get("hw_nodes", {})
    system_key = capture_result.get("system_key", "?")
    system_name = capture_result.get("system_name", "?")

    severities = []
    for section in [dashboard, alerts, alerts_7d, hw_nodes]:
        sev = section.get("severity", "UNKNOWN")
        if sev != "UNKNOWN":
            severities.append(sev)

    severity_order = {"NORMAL": 0, "WARNING": 1, "CRITICAL": 2, "SYSTEM_ERROR": 3}
    overall_severity = max(severities, key=lambda s: severity_order.get(s, 0)) if severities else "UNKNOWN"

    abnormality_messages = []
    if dashboard.get("abnormality_messages"):
        abnormality_messages.extend([f"[Dashboard] {m}" for m in dashboard["abnormality_messages"]])
    if alerts.get("abnormality_messages"):
        abnormality_messages.extend([f"[Alerts] {m}" for m in alerts["abnormality_messages"]])
    if alerts_7d.get("abnormality_messages"):
        abnormality_messages.extend([f"[7-Day Alerts] {m}" for m in alerts_7d["abnormality_messages"]])
    if hw_nodes.get("abnormality_messages"):
        abnormality_messages.extend([f"[HW Nodes] {m}" for m in hw_nodes["abnormality_messages"]])

    metrics = {}

    # Helper: get value with fallback key aliases (DOM keys vs AI keys)
    _DASH_KEY_ALIASES = {
        "total_usage_pct": "total_capacity_pct",
        "ssd_usage_pct": "ssd_capacity_pct",
        "fc_usage_pct": "fc_capacity_pct",
    }

    def _get(d, key, default="N/A"):
        """Get value trying primary key first, then DOM alias."""
        v = d.get(key)
        if v is not None:
            return v
        alias = _DASH_KEY_ALIASES.get(key)
        if alias:
            v = d.get(alias)
            if v is not None:
                return v
        return default

    if dashboard.get("values"):
        dv = dashboard["values"]
        for k in ["total_usage_pct", "total_max_gib", "total_online_gib", "total_free_gib",
                   "ssd_usage_pct", "ssd_max_gib", "ssd_online_gib",
                   "fc_usage_pct", "fc_max_gib", "fc_online_gib",
                   "nl_usage_pct", "nl_max_gib", "nl_online_gib",
                   "compaction_ratio", "unprotected_volumes", "unprotected_gib",
                   "rmc_configured"]:
            metrics[k] = _get(dv, k)
    if alerts.get("values"):
        av = alerts["values"]
        for k in ["total_alerts", "new_alerts", "running_alerts", "failed_alerts",
                   "sqlite_db_errors"]:
            metrics[k] = av.get(k, "N/A")
    if alerts_7d.get("values"):
        a7 = alerts_7d["values"]
        for k in ["total_alerts", "critical_alerts", "warning_alerts", "unknown_alerts"]:
            # Try AI key first ("total_alerts"), then DOM key ("total_alerts_7d")
            v = a7.get(k)
            if v is None:
                v = a7.get(f"{k}_7d")
            metrics[f"{k}_7d"] = v if v is not None else "N/A"
    if hw_nodes.get("values"):
        hn = hw_nodes["values"]
        for k in ["total_nodes", "online_nodes", "degraded_nodes", "offline_nodes", "cache_pct"]:
            metrics[f"hw_{k}"] = hn.get(k, "N/A")

    if spec_data:
        sys_info = spec_data.get("system", {})
        cn = spec_data.get("control_nodes", {})
        cpgs = spec_data.get("cpgs", {})
        nodes = cn.get("nodes", [])
        online = sum(1 for n in nodes if n.get("online"))
        metrics["spec_model"] = sys_info.get("model", "?")
        metrics["spec_nodes"] = f"{cn.get('total', 0)} total, {online} online"
        metrics["spec_hosts"] = spec_data.get("hosts", {}).get("total", 0)
        critical_cpgs = [c["name"] for c in cpgs.get("cpgs", [])
                        if c.get("max_gib", 0) > 0 and c.get("usage_pct", 0) > 95]
        metrics["spec_critical_cpgs"] = ", ".join(critical_cpgs) if critical_cpgs else "None"
        warn_cpgs = [c["name"] for c in cpgs.get("cpgs", [])
                    if c.get("max_gib", 0) > 0 and 85 < c.get("usage_pct", 0) <= 95]
        metrics["spec_warning_cpgs"] = ", ".join(warn_cpgs) if warn_cpgs else "None"

    ai_notes = []
    if dashboard.get("ai_notes"):
        ai_notes.append(f"Dashboard AI: {dashboard['ai_notes']}")
    if alerts.get("ai_notes"):
        ai_notes.append(f"Alerts AI: {alerts['ai_notes']}")
    if alerts_7d.get("ai_notes"):
        ai_notes.append(f"7-Day Alerts AI: {alerts_7d['ai_notes']}")
    if hw_nodes.get("ai_notes"):
        ai_notes.append(f"HW Nodes AI: {hw_nodes['ai_notes']}")

    return {
        "system_key": system_key,
        "system_name": system_name,
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
        "severity": overall_severity,
        "metrics": metrics,
        "abnormality_messages": abnormality_messages,
        "ai_notes": "\n".join(ai_notes),
        "dashboard_screenshot": dashboard.get("screenshot_path", ""),
        "alerts_screenshot": alerts.get("screenshot_path", ""),
    }


def build_combined_report(per_system_reports, all_specs):
    """Combine all system reports into one, compute overall severity."""
    severity_order = {"NORMAL": 0, "WARNING": 1, "CRITICAL": 2, "SYSTEM_ERROR": 3}
    all_severities = [r["severity"] for r in per_system_reports if r.get("severity")]
    overall_severity = max(all_severities, key=lambda s: severity_order.get(s, 0)) if all_severities else "UNKNOWN"

    combined_metrics = {}
    all_abnormalities = []
    all_ai_notes = []

    for r in per_system_reports:
        key = r["system_key"]
        combined_metrics[f"{key}_severity"] = r["severity"]
        for mk, mv in r.get("metrics", {}).items():
            combined_metrics[f"{key}_{mk}"] = mv
        all_abnormalities.extend([f"[{key}] {m}" for m in r.get("abnormality_messages", [])])
        if r.get("ai_notes"):
            all_ai_notes.append(f"[{key}] {r['ai_notes']}")

    return {
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
        "severity": overall_severity,
        "systems": {r["system_key"]: r for r in per_system_reports},
        "combined_metrics": combined_metrics,
        "abnormality_messages": all_abnormalities,
        "ai_notes": "\n\n".join(all_ai_notes),
        "spec_summary": _build_multi_spec_summary(all_specs),
    }


def _build_multi_spec_summary(all_specs):
    """Build a compact multi-system spec summary for the report."""
    lines = []
    for key in ["PROD", "DR", "UAT"]:
        spec = all_specs.get(key, {})
        sys_info = spec.get("system", {})
        cn = spec.get("control_nodes", {})
        cpgs = spec.get("cpgs", {})
        hosts = spec.get("hosts", {})

        nodes = cn.get("nodes", [])
        online = sum(1 for n in nodes if n.get("online"))
        offline_nodes = cn.get("total", 0) - online

        # CPG critical count
        crit_cpgs = [c["name"] for c in cpgs.get("cpgs", [])
                     if c.get("max_gib", 0) > 0 and c.get("usage_pct", 0) > 95]
        warn_cpgs = [c["name"] for c in cpgs.get("cpgs", [])
                     if c.get("max_gib", 0) > 0 and 85 < c.get("usage_pct", 0) <= 95]

        recent = spec.get("recent_alerts", {})
        alert_count = recent.get("count", 0)

        lines.append(f"{key} ({sys_info.get('name', '?')}): "
                     f"{sys_info.get('model', '?')} | State: {sys_info.get('state', '?')} | "
                     f"Nodes: {cn.get('total', 0)} ({online} online, {offline_nodes} offline) | "
                     f"Hosts: {hosts.get('total', 0)} | "
                     f"CPGs: {len(crit_cpgs)} critical, {len(warn_cpgs)} warning | "
                     f"Alerts 1h: {alert_count}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# DingTalk + logging
# ---------------------------------------------------------------------------

def send_dingtalk(report):
    severity = report.get("severity", "UNKNOWN")
    message_content = f"[06:00] Check 3PAR Status (PROD+DR+UAT) — Severity: {severity}"
    result = send_via_webhook(message_content, at_all=False)
    print(f"Log saved: {message_content}")
    print(f"Response: {json.dumps(result, ensure_ascii=False)}")
    return result


def save_ai_responses(report):
    """Save combined analysis report to logs/."""
    log_dir = Path(__file__).parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    now = datetime.datetime.now()
    log_file = log_dir / f"3par_ai_analysis_{now:%Y%m%d_%H%M%S}.txt"

    lines = [
        "=" * 70,
        "3PAR SSMC Monitor — PROD + DR + UAT",
        f"Time: {report.get('timestamp', 'N/A')}",
        f"Overall Severity: {report.get('severity', 'UNKNOWN')}",
        "=" * 70,
    ]

    # Spec summary
    if report.get("spec_summary"):
        lines.append(f"\nSystem Spec Summary:\n{report['spec_summary']}\n")

    # Per-system details
    systems = report.get("systems", {})
    for key in ["PROD", "DR", "UAT"]:
        sys_report = systems.get(key, {})
        lines.append("-" * 70)
        lines.append(f"  [{key}] {sys_report.get('system_name', '?')}")
        lines.append(f"  Severity: {sys_report.get('severity', 'UNKNOWN')}")
        lines.append(f"  Time: {sys_report.get('timestamp', '?')}")
        lines.append("-" * 70)

        # AI notes
        if sys_report.get("ai_notes"):
            lines.append(f"\nAI Analysis:\n{sys_report['ai_notes']}\n")
        else:
            lines.append("\nAI Analysis: No AI notes generated.\n")

        # Metrics
        metrics = sys_report.get("metrics", {})
        if metrics:
            lines.append("Key Metrics:")
            for k, v in metrics.items():
                lines.append(f"  {k}: {v}")
            lines.append("")

        # Abnormalities
        abns = sys_report.get("abnormality_messages", [])
        if abns:
            lines.append("Abnormalities:")
            for a in abns:
                lines.append(f"  - {a}")
            lines.append("")
        else:
            lines.append("No abnormalities detected.\n")

    with open(log_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"AI responses saved to {log_file}")
    return str(log_file)



# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def run_capture_and_report(all_specs):
    print(f"{'=' * 60}")
    print(f"Capture + AI phase (PROD, DR, UAT)")
    print(f"{'=' * 60}")
    print()

    # Step 2: Capture + AI per system
    per_system_reports = []
    for key in ["PROD", "DR", "UAT"]:
        print(f"\n{'=' * 60}")
        print(f"Processing {key}")
        print(f"{'=' * 60}")
        try:
            capture_result = await capture_all_for_system(key, all_specs.get(key, {}))
            if capture_result:
                spec_data = all_specs.get(key, {})
                report = build_per_system_report(capture_result, spec_data)
                per_system_reports.append(report)
                print(f"  [{key}] Report: Severity={report['severity']}")
            else:
                print(f"  [{key}] Capture failed")
                per_system_reports.append({
                    "system_key": key, "system_name": SYSTEMS[key]["name"],
                    "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
                    "severity": "SYSTEM_ERROR", "metrics": {},
                    "abnormality_messages": [f"Failed to capture {key} data"],
                    "ai_notes": ""
                })
        except Exception as e:
            print(f"  [{key}] Error: {e}")
            per_system_reports.append({
                "system_key": key, "system_name": SYSTEMS[key]["name"],
                "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
                "severity": "SYSTEM_ERROR", "metrics": {},
                "abnormality_messages": [f"Exception: {e}"],
                "ai_notes": ""
            })

    # Step 3: Build combined report
    combined = build_combined_report(per_system_reports, all_specs)

    # Step 4: Send DingTalk
    print(f"\n{'=' * 60}")
    print(f"Sending DingTalk report...")
    print(f"{'=' * 60}")
    await asyncio.to_thread(send_dingtalk, combined)
    print(f"\nReport sent — Overall Severity: {combined['severity']}")

    # Step 5: Save AI responses
    await asyncio.to_thread(save_ai_responses, combined)

    # Summary
    print(f"\n{'=' * 70}")
    print("SUMMARY")
    print(f"{'=' * 70}")
    for r in per_system_reports:
        print(f"  {r['system_key']}: {r['system_name']} — Severity: {r['severity']}")
    print(f"  Overall: {combined['severity']}")
    print(f"{'=' * 70}")
    print("DONE")
    print(f"{'=' * 70}")


if __name__ == "__main__":
    print("=" * 70)
    print("3PAR SSMC MONITOR + DINGTALK ALERT — Run Once (PROD + DR + UAT)")
    print("=" * 70)
    print(f"Start time: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Environments: PROD, DR, UAT")
    print()

    # Step 1: Fetch system specs (REST API) — sync, before asyncio
    all_specs = fetch_all_specs()
    print()

    # Step 2+: Capture + AI + report + send — async
    asyncio.run(run_capture_and_report(all_specs))
