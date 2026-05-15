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
from config import SYSTEMS, SYSTEM_NAME, MEDIA_DIR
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

async def capture_all_for_system(system_key, spec_data=None, log_dir=None):
    """Capture dashboard + alerts screenshots and DOM metrics for one system."""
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
    sys_name = cfg["name"]
    sys_id = cfg.get("system_id", "")
    spa_wait = 10 if system_key == "PROD" else 5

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
    dom_dash = {"values": {}, "abnormalities": [], "severity": "UNKNOWN"}
    dom_alerts = {"values": {}, "abnormalities": [], "severity": "UNKNOWN"}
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
                ts2 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                alerts_path = str(MEDIA_DIR / f"alerts_{system_key}_{ts2}.png")
                await page2.screenshot(path=alerts_path, full_page=True)
                alerts_text = await page2.inner_text('body')
                dom_alerts = extract_alerts_metrics(alerts_text)
            except Exception as e:
                print(f"  [{system_key}] Alerts capture failed: {e}")
                dom_alerts = {"values": {}, "abnormalities": [f"Alerts capture failed: {e}"], "severity": "SYSTEM_ERROR"}
                alerts_path = ""

    except Exception as e:
        print(f"  [{system_key}] Browser error: {e}")
        return None
    finally:
        if browser:
            try:
                await browser.close()
            except Exception:
                pass

    if not dash_path or not alerts_path:
        print(f"  [{system_key}] Missing screenshots, using fallback DOM data")

    # AI analysis — dashboard
    if dash_path:
        print(f"  [{system_key}] AI analyzing dashboard...")
        ai_dash, dash_prompt = await asyncio.to_thread(analyze_dashboard, dash_path, system_key, spec_data)
        # Store PROD results in prompt_manager history for DR/UAT reference
        if system_key == "PROD" and "error" not in ai_dash:
            prompt_manager.store_analysis(system_key, "dashboard", ai_dash)
        # Save prompt + response to organized logs/ mirroring prompts/ structure
        if log_dir:
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST")
            try:
                await asyncio.to_thread(save_analysis_prompt_and_response,
                    log_dir, system_key, "dashboard", timestamp, dash_prompt, ai_dash)
            except Exception as e:
                print(f"  [{system_key}] Warning: Failed to save prompt/response: {e}")
    else:
        ai_dash = {"error": "No screenshot"}

    # AI analysis — alerts
    if alerts_path:
        print(f"  [{system_key}] AI analyzing alerts...")
        ai_alerts, alerts_prompt = await asyncio.to_thread(analyze_alerts, alerts_path, system_key, spec_data)
        # Store PROD results in prompt_manager history for DR/UAT reference
        if system_key == "PROD" and "error" not in ai_alerts:
            prompt_manager.store_analysis(system_key, "alerts", ai_alerts)
        # Save prompt + response to organized logs/ mirroring prompts/ structure
        if log_dir:
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST")
            try:
                await asyncio.to_thread(save_analysis_prompt_and_response,
                    log_dir, system_key, "alerts", timestamp, alerts_prompt, ai_alerts)
            except Exception as e:
                print(f"  [{system_key}] Warning: Failed to save prompt/response: {e}")
    else:
        ai_alerts = {"error": "No screenshot"}

    result["dashboard"] = {"values": ai_dash if "error" not in ai_dash else dom_dash,
                           "severity": ai_dash.get("severity", dom_dash.get("severity", "UNKNOWN")),
                           "ai_notes": ai_dash.get("notes", ""),
                           "screenshot_path": dash_path}
    if "abnormalities" in ai_dash and isinstance(ai_dash.get("abnormalities"), list):
        result["dashboard"]["abnormality_messages"] = ai_dash["abnormalities"]
    else:
        result["dashboard"]["abnormality_messages"] = dom_dash.get("abnormalities", [])

    result["alerts"] = {"values": ai_alerts if "error" not in ai_alerts else dom_alerts,
                        "severity": ai_alerts.get("severity", dom_alerts.get("severity", "UNKNOWN")),
                        "ai_notes": ai_alerts.get("notes", ""),
                        "screenshot_path": alerts_path}
    if "abnormalities" in ai_alerts and isinstance(ai_alerts.get("abnormalities"), list):
        result["alerts"]["abnormality_messages"] = ai_alerts["abnormalities"]
    else:
        result["alerts"]["abnormality_messages"] = dom_alerts.get("abnormalities", [])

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


# ---------------------------------------------------------------------------
# AI analysis helpers
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Report building
# ---------------------------------------------------------------------------

def build_per_system_report(capture_result, spec_data):
    """Build report for one system."""
    dashboard = capture_result.get("dashboard", {})
    alerts = capture_result.get("alerts", {})
    system_key = capture_result.get("system_key", "?")
    system_name = capture_result.get("system_name", "?")

    severities = []
    for section in [dashboard, alerts]:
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

    metrics = {}
    if dashboard.get("values"):
        dv = dashboard["values"]
        for k in ["total_capacity_pct", "ssd_capacity_pct", "fc_capacity_pct",
                   "unprotected_volumes", "rmc_configured", "compaction_ratio"]:
            metrics[k] = dv.get(k, "N/A")
    if alerts.get("values"):
        av = alerts["values"]
        for k in ["total_alerts", "sqlite_db_errors"]:
            metrics[k] = av.get(k, "N/A")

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

    ai_notes = []
    if dashboard.get("ai_notes"):
        ai_notes.append(f"Dashboard AI: {dashboard['ai_notes']}")
    if alerts.get("ai_notes"):
        ai_notes.append(f"Alerts AI: {alerts['ai_notes']}")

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


def save_analysis_prompt_and_response(log_dir, system_key, analysis_type, timestamp, prompt_text, ai_result):
    """Save filled-in prompt and AI response to organized log directory.

    Structure mirrors prompts/:
      logs/dashboard/PROD_20260515_103829_prompt.txt
      logs/dashboard/PROD_20260515_103829_response.json
      logs/alerts/DR_20260515_103829_prompt.txt
      logs/alerts/DR_20260515_103829_response.json
    """
    type_dir = log_dir / analysis_type  # logs/dashboard/ or logs/alerts/
    type_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    # Save filled-in prompt
    prompt_file = type_dir / f"{system_key}_{ts}_prompt.txt"
    with open(prompt_file, "w", encoding="utf-8") as f:
        f.write(f"# {analysis_type.upper()} Analysis — {system_key}\n")
        f.write(f"# Time: {timestamp}\n")
        f.write("=" * 70 + "\n\n")
        f.write(prompt_text)

    # Save AI response
    response_file = type_dir / f"{system_key}_{ts}_response.json"
    with open(response_file, "w", encoding="utf-8") as f:
        f.write(json.dumps(ai_result, indent=2, ensure_ascii=False))

    return str(prompt_file), str(response_file)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def run_capture_and_report(all_specs):
    print(f"{'=' * 60}")
    print(f"Capture + AI phase (PROD, DR, UAT)")
    print(f"{'=' * 60}")
    print()

    log_dir = Path(__file__).parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    # Step 2: Capture + AI per system
    per_system_reports = []
    for key in ["PROD", "DR", "UAT"]:
        print(f"\n{'=' * 60}")
        print(f"Processing {key}")
        print(f"{'=' * 60}")
        try:
            capture_result = await capture_all_for_system(key, all_specs.get(key, {}), log_dir)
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
