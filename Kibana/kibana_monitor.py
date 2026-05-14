"""Shared Kibana monitoring logic -- login, capture, analyze, report, send."""

import asyncio
import base64
import datetime
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from playwright.async_api import async_playwright

from config import (
    AUTH_WAIT,
    BROWSER_ARGS,
    BROWSER_CONFIG,
    DASHBOARDS,
    KIBANA_LOGIN,
    LOG_DIR,
    LOG_FILENAME_FMT,
    MEDIA_DIR,
    MEDIA_RETENTION_DAYS,
    NAVIGATION_TIMEOUT,
    PASSWORD,
    SPA_RENDER_WAIT,
    THRESHOLDS,
    TOKEN_FILE,
    USERNAME,
)
from kibana_token_manager import KibanaTokenManager
from ai_analysis import analyze_dashboard_with_ai
from dingtalk_sender import send_via_webhook, send_via_webhook_markdown

logger = logging.getLogger(__name__)


# ── Login ──────────────────────────────────────────────────────────────

async def login_and_capture_tokens():
    """Login to Kibana and save auth tokens to TOKEN_FILE.

    Returns (success: bool, final_url: str).
    """
    logger.info("Logging into Kibana...")

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=BROWSER_CONFIG["headless"],
            args=["--no-sandbox", "--disable-setuid-sandbox"],
        )
        context = await browser.new_context(
            ignore_https_errors=BROWSER_CONFIG["ignore_https_errors"],
            viewport=BROWSER_CONFIG["viewport"],
        )
        page = await context.new_page()

        try:
            await page.goto(KIBANA_LOGIN, wait_until="networkidle", timeout=NAVIGATION_TIMEOUT)
            await asyncio.sleep(SPA_RENDER_WAIT)

            # Screenshot for debugging
            ts = _now_ts()
            debug_path = MEDIA_DIR / f"login_page_{ts}.png"
            await page.screenshot(path=str(debug_path), full_page=True)
            logger.debug("Login page screenshot: %s", debug_path.name)

            # Fill credentials
            await _safe_fill(page, 'input[name="username"]', USERNAME,
                             fallback="input[type='text'], input:not([type])")
            await _safe_fill(page, 'input[name="password"]', PASSWORD,
                             fallback="input[type='password']")

            # Track API login response
            api_response_holder = {"response": None}

            def _capture_response(response):
                if "/api/security/v1/login" in response.url:
                    api_response_holder["response"] = response

            page.on("response", _capture_response)

            # Click login button
            login_clicked = False
            try:
                btn = await page.wait_for_selector(
                    "button.euiButton--primary.euiButton--fill", timeout=10000
                )
                await btn.click()
                login_clicked = True
            except Exception:
                buttons = await page.query_selector_all(
                    'button[type="submit"], button:not([disabled])'
                )
                if buttons:
                    await buttons[0].click()
                    login_clicked = True

            if not login_clicked:
                logger.warning("No login button found")

            # Wait for API auth response
            api_login_success = False
            for _ in range(10):
                await asyncio.sleep(1)
                resp = api_response_holder["response"]
                if resp is not None:
                    api_login_success = resp.status == 204
                    break

            await asyncio.sleep(AUTH_WAIT)

            final_url = page.url
            cookies = await context.cookies()
            user_agent = await page.evaluate("() => navigator.userAgent")
            storage = await context.storage_state()

            token_data = {
                "timestamp": datetime.datetime.now().isoformat(),
                "cookies": cookies,
                "headers": {"User-Agent": user_agent},
                "session_info": {"url": final_url, "title": await page.title()},
                "storage": storage,
                "session_id": str(datetime.datetime.now().timestamp()),
                "url_at_capture": final_url,
                "api_login_success": api_login_success,
            }

            TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(TOKEN_FILE, "w") as f:
                json.dump(token_data, f, indent=2)

            # Determine success
            has_session_cookie = any(
                c.get("name", "").lower() in ("sid", "session", "auth")
                for c in cookies
            )
            logged_in = api_login_success or has_session_cookie

            status = "SUCCESS" if logged_in else "MAY NEED MANUAL INTERVENTION"
            logger.info("Login status: %s (url=%s, api_204=%s)", status, final_url, api_login_success)
            return logged_in, final_url

        except Exception as e:
            logger.error("Login error: %s", e, exc_info=True)
            return False, str(e)
        finally:
            await browser.close()


async def _safe_fill(page, primary_selector, text, fallback=None):
    """Try primary selector, fall back to alternative."""
    try:
        el = await page.wait_for_selector(primary_selector, timeout=10000)
        await el.fill(text)
        return True
    except Exception:
        if fallback:
            try:
                els = await page.query_selector_all(fallback)
                if els:
                    await els[0].fill(text)
                    return True
            except Exception:
                pass
        logger.warning("Could not fill field: %s", primary_selector)
        return False


# ── Dashboard capture ─────────────────────────────────────────────────

async def capture_single_dashboard(key, auth_data):
    """Navigate to one dashboard, screenshot + extract DOM metrics.

    Returns {screenshot_path, dom_analysis, timestamp, dashboard_config}
    or {error, dom_analysis, timestamp, dashboard_config} on failure.
    """
    cfg = DASHBOARDS[key]
    logger.info("Capturing: %s", cfg["name"])

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=BROWSER_ARGS)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={"width": 1920, "height": 1080},
        )
        await context.add_cookies(auth_data["cookies"])

        try:
            page = await context.new_page()
            await page.goto(cfg["url"], wait_until="networkidle", timeout=NAVIGATION_TIMEOUT)
            render_wait = cfg.get("render_wait", 15)
            logger.info("  waiting %ds for render...", render_wait)
            await asyncio.sleep(render_wait)

            ts = _now_ts()
            ss_path = str(MEDIA_DIR / f"{key}_{ts}.png")
            await page.screenshot(path=ss_path, full_page=True)

            await _save_dashboard_analysis(page, ts)

            dom = await _extract_metrics(page)

            return {
                "screenshot_path": ss_path,
                "dom_analysis": dom,
                "timestamp": ts,
                "dashboard_config": cfg,
            }
        except Exception as e:
            logger.error("Error capturing %s: %s", cfg["name"], e)
            return {
                "error": str(e),
                "dom_analysis": {"severity": "UNKNOWN", "values": {}},
                "timestamp": _now_ts(),
                "dashboard_config": cfg,
            }
        finally:
            await browser.close()


async def capture_all_dashboards(auth_data):
    """Navigate to every dashboard, screenshot + extract DOM metrics.

    Returns {dashboard_key: {screenshot_path, dom_analysis, timestamp, dashboard_config}}
    or {dashboard_key: {error, dom_analysis, timestamp, dashboard_config}} on failure.
    """
    dashboard_data = {}

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=BROWSER_ARGS)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={"width": 1920, "height": 1080},
        )
        await context.add_cookies(auth_data["cookies"])

        try:
            for key, cfg in DASHBOARDS.items():
                logger.info("Capturing: %s", cfg["name"])
                page = await context.new_page()
                try:
                    await page.goto(cfg["url"], wait_until="networkidle", timeout=NAVIGATION_TIMEOUT)
                    render_wait = cfg.get("render_wait", 15)
                    logger.info("  waiting %ds for render...", render_wait)
                    await asyncio.sleep(render_wait)

                    ts = _now_ts()
                    ss_path = str(MEDIA_DIR / f"{key}_{ts}.png")
                    await page.screenshot(path=ss_path, full_page=True)

                    await _save_dashboard_analysis(page, ts)

                    dom = await _extract_metrics(page)

                    dashboard_data[key] = {
                        "screenshot_path": ss_path,
                        "dom_analysis": dom,
                        "timestamp": ts,
                        "dashboard_config": cfg,
                    }
                except Exception as e:
                    logger.error("Error capturing %s: %s", cfg["name"], e)
                    dashboard_data[key] = {
                        "error": str(e),
                        "dom_analysis": {"severity": "UNKNOWN", "values": {}},
                        "timestamp": _now_ts(),
                        "dashboard_config": cfg,
                    }
                finally:
                    await page.close()
        finally:
            await browser.close()

    return dashboard_data


async def _save_dashboard_analysis(page, timestamp):
    """Extract DOM component structure and save as text analysis file."""
    try:
        analysis = await page.evaluate("""() => {
            const a = { page_title: document.title, headings: [], metrics: [], panels: [], tables: [], charts: [], alerts: [] };
            document.querySelectorAll('h1,h2,h3,h4,h5,h6,.euiTitle').forEach(el => {
                const t = (el.innerText || '').trim();
                if (t && t.length < 200) a.headings.push({tag: el.tagName, text: t});
            });
            document.querySelectorAll('.euiStat').forEach(stat => {
                const title = (stat.querySelector('.euiStat__title')?.innerText || '').trim();
                const value = (stat.querySelector('.euiStat__value')?.innerText || '').trim();
                const desc = (stat.querySelector('.euiStat__description')?.innerText || '').trim();
                if (title || value) a.metrics.push({title: title || desc, value});
            });
            document.querySelectorAll('.euiPanel').forEach((panel, idx) => {
                const title = (panel.querySelector('.euiTitle,h3,h4')?.innerText || '').trim();
                if (title && title.length < 200) a.panels.push({id: idx, title});
            });
            document.querySelectorAll('table').forEach(table => {
                const headers = [], rows = [];
                table.querySelectorAll('thead th').forEach(th => headers.push((th.innerText || '').trim()));
                table.querySelectorAll('tbody tr').forEach(row => {
                    const rd = [];
                    row.querySelectorAll('td').forEach(cell => rd.push((cell.innerText || '').trim()));
                    if (rd.length) rows.push(rd);
                });
                if (headers.length || rows.length) a.tables.push({headers, rows: rows.slice(0, 5), total_rows: rows.length});
            });
            document.querySelectorAll('.euiText,[class*="error"],[class*="warning"],[class*="alert"]').forEach(el => {
                const t = (el.innerText || '').trim();
                if (t && t.length < 500 && /no result|error|failed|timeout/i.test(t)) a.alerts.push(t);
            });
            return a;
        }""")

        txt_path = MEDIA_DIR / f"sscp_dashboard_analysis_{timestamp}.txt"
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write("SSCP DASHBOARD ANALYSIS REPORT\n")
            f.write("=" * 50 + "\n")
            f.write(f"Analysis Timestamp: {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n")
            f.write(f"Page Title: {analysis['page_title']}\n\n")

            for section, key in [("HEADINGS", "headings"), ("METRIC PANELS", "metrics"),
                                  ("PANELS", "panels"), ("CHARTS", "charts"), ("ALERTS", "alerts")]:
                f.write(f"{section}:\n" + "-" * 20 + "\n")
                for item in analysis[key]:
                    if "title" in item and "value" in item:
                        f.write(f"- {item['title']}: {item['value']}\n")
                    elif "text" in item:
                        f.write(f"- {item['tag']}: {item['text']}\n")
                    elif "title" in item:
                        f.write(f"- {item['title']}\n")
                    else:
                        f.write(f"- {item}\n")
                f.write("\n")

            for i, t in enumerate(analysis["tables"]):
                f.write(f"Table {i+1} ({t['total_rows']} rows):\n")
                if t["headers"]:
                    f.write(f"  Headers: {', '.join(t['headers'])}\n")
                for j, row in enumerate(t["rows"]):
                    f.write(f"  Row {j+1}: {', '.join(row[:5])}\n")
                if t["total_rows"] > 5:
                    f.write(f"  ... ({t['total_rows'] - 5} more rows)\n")
                f.write("\n")

    except Exception as e:
        logger.warning("Dashboard analysis extraction failed: %s", e)


# ── DOM metric extraction ─────────────────────────────────────────────

async def _extract_metrics(page):
    """Extract key metrics from dashboard DOM."""
    metrics = {
        "timestamp": datetime.datetime.now().isoformat(),
        "values": {},
        "abnormalities": [],
        "severity": "UNKNOWN",
    }

    try:
        data = await page.evaluate("""() => {
            const d = { counters: [], panels: [] };
            document.querySelectorAll('.euiStat').forEach(stat => {
                const title = (stat.querySelector('.euiStat__title')?.innerText || '').trim();
                const value = (stat.querySelector('.euiStat__value')?.innerText || '0').trim();
                const desc = (stat.querySelector('.euiStat__description')?.innerText || '').trim();
                const numVal = parseInt(value.replace(/,/g, '')) || 0;
                if (title || desc) d.counters.push({label: title || desc, value: numVal, rawValue: value});
            });
            document.querySelectorAll('.euiPanel').forEach(panel => {
                const title = (panel.querySelector('.euiTitle,h3,h4')?.innerText || '').trim();
                const largeNum = panel.querySelector('.euiStat__value,.kbnMetricValue');
                if (largeNum && title) {
                    const val = parseInt(largeNum.innerText.replace(/,/g, '')) || 0;
                    if (val > 0 || /count/i.test(title)) d.panels.push({title, value: val});
                }
            });
            const tableRows = document.querySelectorAll('table tbody tr');
            d.tableRowCount = tableRows.length;
            d.pageText = document.body.innerText.substring(0, 3000);
            return d;
        }""")

        for item in data.get("counters", []) + data.get("panels", []):
            label = item.get("label", item.get("title", "")).lower()
            value = item.get("value", 0)

            if "failed" in label or "fail" in label:
                if "batch" in label or "sscp" in label or not metrics["values"].get("batch_failed"):
                    metrics["values"]["batch_failed"] = value
            elif "timeout" in label:
                if "batch" in label or "sscp" in label or not metrics["values"].get("batch_timeout"):
                    metrics["values"]["batch_timeout"] = value
            elif "not execute" in label or "not_execute" in label:
                metrics["values"]["batch_not_execute"] = value
            elif "success" in label and "count" in label:
                metrics["values"]["schedule_success_count"] = value

        # Defaults
        for k in ("batch_failed", "batch_timeout", "batch_not_execute", "schedule_success_count"):
            metrics["values"].setdefault(k, 0)
        metrics["values"]["table_rows"] = data.get("tableRowCount", 0)

        failed = metrics["values"]["batch_failed"]
        timeout = metrics["values"]["batch_timeout"]
        not_exec = metrics["values"]["batch_not_execute"]
        metrics["values"]["total_abnormal_jobs"] = failed + timeout + not_exec

        if failed > THRESHOLDS["failed_jobs"]:
            metrics["abnormalities"].append({
                "type": "HIGH_FAILED_JOBS",
                "value": failed,
                "threshold": THRESHOLDS["failed_jobs"],
                "message": f"HIGH FAILED JOBS: {failed} (threshold: {THRESHOLDS['failed_jobs']})",
            })
        if timeout > THRESHOLDS["timeout_jobs"]:
            metrics["abnormalities"].append({
                "type": "TIMEOUT_JOBS",
                "value": timeout,
                "threshold": THRESHOLDS["timeout_jobs"],
                "message": f"TIMEOUT JOBS: {timeout} (threshold: {THRESHOLDS['timeout_jobs']})",
            })
        if not_exec > THRESHOLDS["not_execute_on_time"]:
            metrics["abnormalities"].append({
                "type": "NOT_EXECUTE_ON_TIME",
                "value": not_exec,
                "threshold": 0,
                "message": f"NOT EXECUTE ON TIME: {not_exec} (threshold: 0)",
            })

        abn_types = {a["type"] for a in metrics["abnormalities"]}
        if abn_types & {"TIMEOUT_JOBS", "NOT_EXECUTE_ON_TIME"}:
            metrics["severity"] = "CRITICAL"
        elif metrics["abnormalities"]:
            metrics["severity"] = "WARNING"
        else:
            metrics["severity"] = "NORMAL"

    except Exception as e:
        metrics["error"] = str(e)

    return metrics


# ── Report building ───────────────────────────────────────────────────

def build_single_report(dashboard_data):
    """Run AI analysis on a single dashboard screenshot and build a report dict.

    dashboard_data: {screenshot_path, dom_analysis, timestamp, dashboard_config}
    Returns report_dict.
    """
    cfg = dashboard_data["dashboard_config"]
    if "error" in dashboard_data:
        return {
            "status": "ERROR",
            "error": dashboard_data["error"],
            "timestamp": dashboard_data["timestamp"],
            "severity": "SYSTEM_ERROR",
            "dashboard_name": cfg["name"],
            "report_title": cfg.get("report_title", "SSCP Monitor Report"),
            "metrics": {},
            "abnormality_messages": [],
        }

    ss_path = dashboard_data["screenshot_path"]
    dom = dashboard_data["dom_analysis"]
    ts = dashboard_data["timestamp"]
    analysis_type = cfg.get("analysis_type", "standard")

    logger.info("AI analysis: %s (%s)", cfg["name"], analysis_type)
    ai = analyze_dashboard_with_ai(ss_path, analysis_type=analysis_type)
    logger.info("  severity=%s", ai.get("severity", "UNKNOWN"))

    values = ai if "error" not in ai else dom.get("values", {})
    severity = ai.get("severity", dom.get("severity", "UNKNOWN"))

    abnormalities = []
    if isinstance(ai.get("abnormalities"), list):
        for msg in ai["abnormalities"]:
            abnormalities.append({"type": "AI_DETECTED", "value": 0, "threshold": 0, "message": msg})

    # Build metrics section
    key = next(k for k, v in DASHBOARDS.items() if v["name"] == cfg["name"])
    if key == "sscp_dashboard":
        key_metrics = ai.get("key_metrics", {})
        api_eps = ai.get("api_endpoints", [])
        m = {"api_endpoint_count": len(api_eps), "no_results_panels": len(ai.get("no_results_panels", []))}
        if api_eps:
            high_fail = [e for e in api_eps if _parse_fail_rate(e.get("fail_rate", "0%")) > 5]
            m["high_fail_rate_count"] = len(high_fail)
            worst = max(api_eps, key=lambda e: _parse_fail_rate(e.get("fail_rate", "0%")))
            m["worst_api"] = worst["path"]
            m["worst_api_fail_rate"] = worst.get("fail_rate", "0%")
        m.update(key_metrics)
    else:
        m = {
            "schedule_success_count": values.get("schedule_success_count", ai.get("schedule_success_count", 0)),
            "batch_failed": values.get("batch_failed", ai.get("batch_failed", 0)),
            "batch_timeout": values.get("batch_timeout", ai.get("batch_timeout", 0)),
            "batch_not_execute": values.get("batch_not_execute", ai.get("batch_not_execute", 0)),
            "total_abnormal_jobs": values.get("total_abnormal_jobs", ai.get("total_abnormal_jobs", 0)),
        }
        if ai.get("top_failed_job"):
            m["top_failed_job"] = ai["top_failed_job"]
            m["top_failed_job_count"] = ai.get("top_failed_job_count", 0)
        if ai.get("timeout_job"):
            m["timeout_job"] = ai["timeout_job"]
            m["timeout_count"] = ai.get("timeout_count", 0)

    report = {
        "timestamp": ts,
        "datetime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
        "dashboard_name": cfg["name"],
        "report_title": cfg.get("report_title", "SSCP Monitor Report"),
        "severity": severity,
        "metrics": m,
        "abnormality_messages": [a["message"] for a in abnormalities],
        "ai_notes": ai.get("notes", ""),
        "screenshot_path": ss_path,
    }
    if "error" in ai:
        report["ai_error"] = ai["error"]

    return report


def build_reports(dashboard_data):
    """Run AI analysis on all screenshots and build report dicts.

    dashboard_data: {key: {screenshot_path, dom_analysis, timestamp, dashboard_config}}
    Returns {key: report_dict}.
    """
    reports = {}
    for key, data in dashboard_data.items():
        cfg = data["dashboard_config"]
        if "error" in data:
            reports[key] = {
                "status": "ERROR",
                "error": data["error"],
                "timestamp": data["timestamp"],
                "severity": "SYSTEM_ERROR",
                "dashboard_name": cfg["name"],
                "report_title": cfg.get("report_title", "SSCP Monitor Report"),
                "metrics": {},
                "abnormality_messages": [],
            }
            continue

        ss_path = data["screenshot_path"]
        dom = data["dom_analysis"]
        ts = data["timestamp"]
        analysis_type = cfg.get("analysis_type", "standard")

        logger.info("AI analysis: %s (%s)", cfg["name"], analysis_type)
        ai = analyze_dashboard_with_ai(ss_path, analysis_type=analysis_type)
        logger.info("  severity=%s", ai.get("severity", "UNKNOWN"))

        values = ai if "error" not in ai else dom.get("values", {})
        severity = ai.get("severity", dom.get("severity", "UNKNOWN"))

        abnormalities = []
        if isinstance(ai.get("abnormalities"), list):
            for msg in ai["abnormalities"]:
                abnormalities.append({"type": "AI_DETECTED", "value": 0, "threshold": 0, "message": msg})

        # Build metrics section
        if key == "sscp_dashboard":
            key_metrics = ai.get("key_metrics", {})
            api_eps = ai.get("api_endpoints", [])
            m = {"api_endpoint_count": len(api_eps), "no_results_panels": len(ai.get("no_results_panels", []))}
            if api_eps:
                high_fail = [e for e in api_eps if _parse_fail_rate(e.get("fail_rate", "0%")) > 5]
                m["high_fail_rate_count"] = len(high_fail)
                worst = max(api_eps, key=lambda e: _parse_fail_rate(e.get("fail_rate", "0%")))
                m["worst_api"] = worst["path"]
                m["worst_api_fail_rate"] = worst.get("fail_rate", "0%")
            m.update(key_metrics)
        else:
            m = {
                "schedule_success_count": values.get("schedule_success_count", ai.get("schedule_success_count", 0)),
                "batch_failed": values.get("batch_failed", ai.get("batch_failed", 0)),
                "batch_timeout": values.get("batch_timeout", ai.get("batch_timeout", 0)),
                "batch_not_execute": values.get("batch_not_execute", ai.get("batch_not_execute", 0)),
                "total_abnormal_jobs": values.get("total_abnormal_jobs", ai.get("total_abnormal_jobs", 0)),
            }
            if ai.get("top_failed_job"):
                m["top_failed_job"] = ai["top_failed_job"]
                m["top_failed_job_count"] = ai.get("top_failed_job_count", 0)
            if ai.get("timeout_job"):
                m["timeout_job"] = ai["timeout_job"]
                m["timeout_count"] = ai.get("timeout_count", 0)

        report = {
            "timestamp": ts,
            "datetime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
            "dashboard_name": cfg["name"],
            "report_title": cfg.get("report_title", "SSCP Monitor Report"),
            "severity": severity,
            "metrics": m,
            "abnormality_messages": [a["message"] for a in abnormalities],
            "ai_notes": ai.get("notes", ""),
            "screenshot_path": ss_path,
        }
        if "error" in ai:
            report["ai_error"] = ai["error"]

        reports[key] = report

    return reports


def _parse_fail_rate(rate_str):
    """Parse '98.87%' -> 98.87."""
    if isinstance(rate_str, (int, float)):
        return float(rate_str)
    if isinstance(rate_str, str):
        return float(rate_str.replace("%", "").strip())
    return 0.0


# ── DingTalk messaging ────────────────────────────────────────────────

def build_dingtalk_message(report):
    """Build markdown message content + title for DingTalk."""
    severity = report.get("severity", "UNKNOWN")
    emoji = {"NORMAL": "✅", "WARNING": "🟡", "CRITICAL": "🔴", "SYSTEM_ERROR": "❌", "UNKNOWN": "❓"}.get(severity, "❓")
    title = report.get("report_title", "SSCP Monitor Report")
    dash = report.get("dashboard_name", "SSCP Dashboard")
    now_str = report.get("datetime", "N/A")

    lines = [
        f"## {emoji} {title}",
        f"\n**Time:** {now_str}",
        f"**Dashboard:** {dash}",
        f"**Severity:** {severity}\n",
    ]

    metrics = report.get("metrics", {})
    if metrics:
        lines.append("### 📊 Key Metrics")
        for k, v in metrics.items():
            lines.append(f"- **{k.replace('_', ' ').title()}:** {v}")
        lines.append("")

    abns = report.get("abnormality_messages", [])
    if abns:
        lines.append("### 🚨 Abnormal Situations")
        for a in abns:
            lines.append(f"- {a}")
        lines.append("")
    else:
        lines.append("No abnormalities detected — All systems operating normally.\n")

    ai_notes = report.get("ai_notes", "")
    if ai_notes:
        lines.append(f"**AI Analysis:** {ai_notes}\n")

    lines.append(f"**Screenshot:** {os.path.basename(report.get('screenshot_path', ''))}")
    lines.append("---")
    lines.append("Generated by SSCP Automated Monitor (AI-powered)")

    content = "\n".join(lines)
    msg_title = f"{title} — {now_str}"
    return content, msg_title


def write_dingtalk_log(content, title, write_mode="a"):
    """Append report to hourly log file."""
    hour = datetime.datetime.now().hour
    log_file = LOG_DIR / LOG_FILENAME_FMT.format(hour=hour)
    sep = "=" * 60 + "\n"
    with open(log_file, write_mode, encoding="utf-8") as f:
        f.write(sep)
        f.write(f"Sent at: {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n")
        f.write(f"Report: {title}\n")
        f.write(sep)
        f.write(content)
        f.write("\n\n")


def send_single_dingtalk_report(key, report):
    """Save a single report to /log/ding_send_{MM}_{DD}_{HH}.txt with hardcoded format."""
    MSG_TEMPLATES = {
        "sscp_job_monitoring": "[04:00] Check the Batch Job Status — Severity: {severity}",
        "sscp_dashboard": "[06:00] Confirm CPP Payment Success — Severity: {severity}",
    }

    severity = report.get("severity", "UNKNOWN") if report and report.get("status") != "ERROR" else "SYSTEM_ERROR"
    template = MSG_TEMPLATES.get(key, f"Kibana Monitor — Severity: {{severity}}")
    content = template.format(severity=severity)
    write_dingtalk_log(content, key, write_mode="w")

    result = send_via_webhook(content, at_all=False)
    logger.info("[OK] %s saved - Severity: %s", DASHBOARDS[key]["name"], severity)
    if report and report.get("abnormality_messages"):
        logger.info("  Alerts: %s", report["abnormality_messages"])

    return {"dashboard_key": key, "success": True, "result": result, "report": report}


def send_dingtalk_reports(reports):
    """Save reports to /log/ding_send_{MM}_{DD}_{HH}.txt with hardcoded format."""
    MSG_TEMPLATES = {
        "sscp_job_monitoring": "[04:00] Check the Batch Job Status — Severity: {severity}",
        "sscp_dashboard": "[06:00] Confirm CPP Payment Success — Severity: {severity}",
    }

    # Only process keys that are actually present in reports (supports filtering)
    ordered_keys = [k for k in DASHBOARDS.keys() if k in reports]
    send_items = []

    for i, dk in enumerate(ordered_keys):
        rpt = reports.get(dk)
        severity = rpt.get("severity", "UNKNOWN") if rpt and rpt.get("status") != "ERROR" else "SYSTEM_ERROR"
        template = MSG_TEMPLATES.get(dk, f"Kibana Monitor — Severity: {{severity}}")
        content = template.format(severity=severity)
        write_dingtalk_log(content, dk, write_mode="w" if i == 0 else "a")
        send_items.append((dk, rpt, content))

    results = {}
    for dk, rpt, content in send_items:
        result = send_via_webhook(content, at_all=False)
        sev = rpt.get("severity", "UNKNOWN") if rpt else "UNKNOWN"
        results[dk] = {"dashboard_key": dk, "success": True, "result": result, "report": rpt}
        logger.info("[OK] %s saved - Severity: %s", DASHBOARDS[dk]["name"], sev)
        if rpt and rpt.get("abnormality_messages"):
            logger.info("  Alerts: %s", rpt["abnormality_messages"])

    return results


# ── Media cleanup ─────────────────────────────────────────────────────

def cleanup_old_media(days=None):
    """Delete media files older than `days` (default: MEDIA_RETENTION_DAYS)."""
    if days is None:
        days = MEDIA_RETENTION_DAYS
    logger.info("Cleaning up media files older than %d day(s)...", days)
    now = datetime.datetime.now()
    deleted = 0
    freed = 0

    for name in os.listdir(MEDIA_DIR):
        fpath = MEDIA_DIR / name
        age = (now - datetime.datetime.fromtimestamp(fpath.stat().st_mtime)).days
        if age >= days:
            try:
                size = fpath.stat().st_size
                if fpath.is_file():
                    fpath.unlink()
                elif fpath.is_dir():
                    import shutil
                    shutil.rmtree(fpath)
                deleted += 1
                freed += size
                logger.debug("  Deleted: %s (%d days old)", name, age)
            except Exception as e:
                logger.warning("  Error deleting %s: %s", name, e)

    logger.info("Cleanup: %d files deleted, %d bytes freed", deleted, freed)
    return deleted, freed


# ── Helpers ───────────────────────────────────────────────────────────

def _now_ts():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


# ── Main entry point (single run) ─────────────────────────────────────

async def run_single_cycle(dashboard_filter=None):
    """Execute one complete monitoring cycle: login -> capture -> analyze -> send.

    dashboard_filter: optional single dashboard key (e.g. 'sscp_job_monitoring').
                      If None, captures all dashboards (legacy behavior).
    """
    if dashboard_filter:
        logger.info("Starting Kibana monitor cycle — dashboard: %s", dashboard_filter)
    else:
        logger.info("Starting Kibana monitor cycle — all dashboards")

    # Step 1: Login
    success, url = await login_and_capture_tokens()
    if not success:
        logger.error("Login failed. Exiting.")
        raise SystemExit(1)

    # Step 2: Load fresh tokens (may refresh if needed)
    manager = KibanaTokenManager()
    auth_data = await manager.ensure_fresh_token()

    # Step 3: Capture dashboards
    if dashboard_filter:
        dashboard_data = {dashboard_filter: await capture_single_dashboard(dashboard_filter, auth_data)}
    else:
        dashboard_data = await capture_all_dashboards(auth_data)

    # Step 4: Build reports with AI analysis
    reports = build_reports(dashboard_data)

    # Step 5: Send to DingTalk
    results = send_dingtalk_reports(reports)

    # Step 6: Save AI responses to /log
    try:
        save_ai_responses(reports)
    except Exception as e:
        logger.warning("Failed to save AI responses: %s", e)

    logger.info("Cycle complete.")
    return reports, results


# ── AI response logging ───────────────────────────────────────────────

def save_ai_responses(reports):
    """Save AI analysis responses to /log directory for each report."""
    now = datetime.datetime.now()
    log_file = LOG_DIR / f"ai_analysis_{now:%Y%m%d_%H%M%S}.txt"
    lines = []

    for key, report in reports.items():
        cfg = DASHBOARDS.get(key, {})
        name = cfg.get("name", key)
        lines.append(f"{'=' * 60}")
        lines.append(f"Dashboard: {name} ({key})")
        lines.append(f"Time: {report.get('timestamp', 'N/A')}")
        lines.append(f"Severity: {report.get('severity', 'UNKNOWN')}")
        lines.append(f"Status: {report.get('status', 'N/A')}")
        lines.append(f"{'=' * 60}")

        ai_notes = report.get("ai_notes", "")
        if ai_notes:
            lines.append(f"\nAI Analysis:\n{ai_notes}\n")
        else:
            lines.append("\nAI Analysis: No AI notes generated.\n")

        metrics = report.get("metrics", {})
        if metrics:
            lines.append("\nKey Metrics:")
            for k, v in metrics.items():
                lines.append(f"  {k}: {v}")
            lines.append("")

        abns = report.get("abnormality_messages", [])
        if abns:
            lines.append("\nAbnormalities:")
            for a in abns:
                lines.append(f"  - {a}")
            lines.append("")
        else:
            lines.append("\nNo abnormalities detected.\n")

        lines.append("")

    with open(log_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    logger.info("AI responses saved to %s", log_file)
    return str(log_file)
