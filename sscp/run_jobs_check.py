#!/usr/bin/env python3
"""
SSCP Schedule Jobs Monitor - Check specific jobs and verify their latest execution.

Checks these jobs one by one:
  1. mepArDailyUpload - AFC日终文件上送
  2. brDailyFix - 日终定时任务(系统补录等)
  3. compensateClean - transaction日终容量清理
  4. channelCover - 支付渠道覆盖，日终2点30分执行
  5. channelRelease - 支付渠道解约，日终2点15分执行
  6. eodParam - payment获取eod参数定时调度
  7. processTimeOutOrder - 处理超时订单
  8. report (microservice filter) - schedule 所有报表的任务

For each job, navigates to Detail page, reads first row of Detail List,
and verifies the Task Status is "Succeeded".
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
    DEFAULT_USERNAME,
)
from dingtalk_sender import send_via_webhook
from sscp_auth_manager import SscpAuthManager

MEDIA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

# Jobs to check: (job_name, display_name, is_microservice_filter)
JOBS = [
    ("mepArDailyUpload", "mepArDailyUpload - AFC日终文件上送", False),
    ("brDailyFix", "brDailyFix - 日终定时任务(系统补录等)", False),
    ("compensateClean", "compensateClean - transaction日终容量清理", False),
    ("channelCover", "channelCover - 支付渠道覆盖", False),
    ("channelRelease", "channelRelease - 支付渠道解约", False),
    ("eodParam", "eodParam - payment获取eod参数定时调度", False),
    ("processTimeOutOrder", "processTimeOutOrder", False),
    ("report", "report - schedule 所有报表的任务", True),  # microservice filter
]


async def setup_page(ctx, auth_data):
    """Create a page with auth restored."""
    storage = auth_data.get("storage", {})
    ls = storage.get("localStorage", {})
    ss = storage.get("sessionStorage", {})

    page = await ctx.new_page()

    # First navigate to base URL
    await page.goto(SSCP_LOGIN, wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_load_state("networkidle", timeout=60000)

    # Restore storage before SPA processes the session
    for k, v in ls.items():
        await page.evaluate(f"() => localStorage.setItem({json.dumps(k)}, {json.dumps(v)})")
    for k, v in ss.items():
        await page.evaluate(f"() => sessionStorage.setItem({json.dumps(k)}, {json.dumps(v)})")

    # Wait for SPA to process the restored storage
    await asyncio.sleep(5)

    # Now navigate to dashboard
    await page.goto(SSCP_DASHBOARD, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT)
    await page.wait_for_load_state("networkidle", timeout=NAVIGATION_TIMEOUT)
    await asyncio.sleep(15)

    return page


async def reset_search(page):
    """Click Reset button to clear search filters."""
    buttons = await page.query_selector_all("button")
    for btn in buttons:
        text = await btn.inner_text()
        if "Reset" in text:
            await btn.click()
            await asyncio.sleep(2)
            return True
    return False


async def search_by_job_name(page, job_name):
    """Search for a job by name."""
    await reset_search(page)

    inputs = await page.query_selector_all("input")
    for inp in inputs:
        tp = await inp.get_attribute("type") or ""
        ph = await inp.get_attribute("placeholder") or ""
        label = await inp.evaluate("""el => {
            const p = el.closest('.el-form-item');
            const l = p ? p.querySelector('label') : null;
            return l ? l.innerText.trim() : '';
        }""") or ""
        if label == "Job Name：":
            await inp.fill(job_name)
            break

    buttons = await page.query_selector_all("button")
    for btn in buttons:
        text = await btn.inner_text()
        if "Search" in text:
            await btn.click()
            break

    await asyncio.sleep(5)


async def search_by_microservice(page, microservice):
    """Search by microservice filter."""
    await reset_search(page)

    inputs = await page.query_selector_all("input")
    for inp in inputs:
        label = await inp.evaluate("""el => {
            const p = el.closest('.el-form-item');
            const l = p ? p.querySelector('label') : null;
            return l ? l.innerText.trim() : '';
        }""") or ""
        if label == "Micro Service：":
            await inp.click()
            await asyncio.sleep(2)
            # Click on the dropdown option
            options = await page.query_selector_all(".el-select-dropdown__item, [role=\"option\"]")
            for opt in options:
                text = await opt.inner_text()
                if text.strip() == microservice:
                    await opt.click()
                    break
            await asyncio.sleep(2)
            break

    buttons = await page.query_selector_all("button")
    for btn in buttons:
        text = await btn.inner_text()
        if "Search" in text:
            await btn.click()
            break

    await asyncio.sleep(5)


async def click_view_and_get_detail(page, job_name):
    """Click View for the first matching job and navigate to detail page."""
    rows = await page.query_selector_all("table tbody tr")
    for row in rows:
        cells = await row.query_selector_all("td")
        if len(cells) >= 8:
            jn = (await cells[1].inner_text()).strip()
            if jn and job_name in jn:
                # Try multiple strategies to click View
                view_result = await page.evaluate("""() => {
                    // Strategy 1: .but_view class
                    let views = document.querySelectorAll('.but_view');
                    for (const v of views) {
                        if (v.innerText.trim() === 'View') { v.click(); return 'clicked'; }
                    }
                    // Strategy 2: <a> with onclick containing 'view'
                    let links = document.querySelectorAll('a[onclick*="view"], a[onclick*="View"]');
                    for (const l of links) { if (l.innerText.trim() === 'View') { l.click(); return 'clicked'; } }
                    // Strategy 3: any element with text 'View' in the last cell
                    let tds = document.querySelectorAll('td');
                    for (const td of tds) {
                        if (td.innerText.trim().endsWith('View')) {
                            let clickable = td.querySelector('a, button, span[onclick]');
                            if (clickable) { clickable.click(); return 'clicked'; }
                        }
                    }
                    return 'not_found';
                }""")
                if view_result == "clicked":
                    await asyncio.sleep(10)
                    return await parse_detail_page(page)
    return None


async def parse_detail_page(page):
    """Parse the BusinessDaySwitchQueryDetail page and return first row data."""
    current_url = page.url
    if "BusinessDaySwitchQueryDetail" not in current_url:
        return {"error": f"Not on detail page. URL: {current_url}"}

    body_text = await page.inner_text("body")

    first_row = await page.evaluate("""() => {
        const tables = document.querySelectorAll('table');
        if (tables.length < 2) return null;
        const detailTable = tables[1];
        const tbody = detailTable.querySelector('tbody');
        if (!tbody) return null;
        const firstRow = tbody.querySelector('tr');
        if (!firstRow) return null;
        const cells = firstRow.querySelectorAll('td');
        const cellTexts = [];
        cells.forEach(td => { cellTexts.push(td.innerText.trim()); });
        return cellTexts;
    }""")

    if not first_row:
        lines = body_text.split("\n")
        detail_start = None
        for i, line in enumerate(lines):
            if "Detail List" in line:
                detail_start = i
                break
        if detail_start:
            data_lines = []
            for line in lines[detail_start + 1:]:
                if line.strip() and "Total" not in line and "Go to" not in line:
                    data_lines.append(line.strip())
                    if len(data_lines) >= 7:
                        break
            if data_lines:
                return {"raw_lines": data_lines, "first_row_text": "\n".join(data_lines[:7])}
        return {"error": "No detail rows found"}

    return {
        "execute_times": first_row[1] if len(first_row) > 1 else "",
        "fail_times": first_row[2] if len(first_row) > 2 else "",
        "task_status": first_row[3] if len(first_row) > 3 else "",
        "create_time": first_row[4] if len(first_row) > 4 else "",
        "last_execute_time": first_row[5] if len(first_row) > 5 else "",
        "last_callback_time": first_row[6] if len(first_row) > 6 else "",
    }


async def check_job(page, job_name, display_name, is_microservice):
    """Check a single job and return results."""
    print(f"\n--- Checking: {display_name} ---", flush=True)

    # Navigate back to the main query page first
    await page.goto(SSCP_DASHBOARD, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT)
    await page.wait_for_load_state("networkidle", timeout=NAVIGATION_TIMEOUT)
    await asyncio.sleep(5)

    if is_microservice:
        await search_by_microservice(page, job_name)
    else:
        await search_by_job_name(page, job_name)

    result = await click_view_and_get_detail(page, job_name)

    if not result:
        return {
            "job": display_name,
            "status": "NOT_FOUND",
            "detail": None,
            "succeeded": False,
            "task_status": "",
            "datetime_msg": "Job or detail not found",
        }

    if "error" in result:
        return {
            "job": display_name,
            "status": "ERROR",
            "detail": result,
            "succeeded": False,
            "task_status": "",
            "datetime_msg": result.get("error", "Unknown error"),
        }

    # Check task status
    task_status = result.get("task_status", "")
    is_succeeded = task_status == "Succeeded"

    return {
        "job": display_name,
        "status": "OK" if is_succeeded else "FAIL",
        "detail": result,
        "succeeded": is_succeeded,
        "task_status": task_status,
        "datetime_msg": f"Last Execute Time: {result.get('last_execute_time', '')} | Task Status: {task_status}",
    }


async def check_report_jobs(page):
    """Special handling for report microservice: check all report jobs' Succeeded status."""
    print("\n--- Checking: report - schedule 所有报表的任务 ---")

    # Navigate back to main page first
    await page.goto(SSCP_DASHBOARD, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT)
    await page.wait_for_load_state("networkidle", timeout=NAVIGATION_TIMEOUT)
    await asyncio.sleep(5)

    await search_by_microservice(page, "report")

    # Get all job names from the table
    rows = await page.query_selector_all("table tbody tr")
    job_names = []
    for row in rows:
        cells = await row.query_selector_all("td")
        if len(cells) >= 8:
            jn = (await cells[1].inner_text()).strip()
            if jn:
                job_names.append(jn)

    # Check each report job's detail
    results = []
    for job_name in job_names:
        result = await check_job_single(page, job_name, job_name)
        results.append(result)

    return {
        "job": "report - schedule 所有报表的任务",
        "status": "OK" if results else "NOT_FOUND",
        "is_report_group": True,
        "succeeded": all(r.get("succeeded", False) for r in results),
        "datetime_msg": f"Checked {len(results)}/{len(job_names)} report jobs",
        "sub_jobs": results,
        "job_count": len(job_names),
        "job_names": job_names,
    }


async def check_job_single(page, job_name, display_name):
    """Check a single job (helper for report sub-jobs)."""
    # Navigate back to main page first
    await page.goto(SSCP_DASHBOARD, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT)
    await page.wait_for_load_state("networkidle", timeout=NAVIGATION_TIMEOUT)
    await asyncio.sleep(5)

    await search_by_job_name(page, job_name)
    result = await click_view_and_get_detail(page, job_name)

    if not result or "error" in result:
        return {"job": display_name, "status": "ERROR", "detail": result, "succeeded": False, "task_status": "", "datetime_msg": result.get("error", "Unknown error") if result else "No result"}

    task_status = result.get("task_status", "")
    is_succeeded = task_status == "Succeeded"
    return {
        "job": display_name,
        "status": "OK" if is_succeeded else "FAIL",
        "detail": result,
        "succeeded": is_succeeded,
        "task_status": task_status,
        "datetime_msg": f"Last Execute Time: {result.get('last_execute_time', '')} | Task Status: {task_status}",
    }


async def _check_all_jobs(auth_data, start_idx=0):
    """Check all jobs from start_idx in a single browser session. Raises on EPIPE."""
    results = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
        )
        ctx = await browser.new_context(
            ignore_https_errors=True,
            viewport={"width": 1920, "height": 1080},
        )
        await ctx.add_cookies(auth_data["cookies"])
        page = await setup_page(ctx, auth_data)

        for i in range(start_idx, len(JOBS)):
            job_name, display_name, is_microservice = JOBS[i]
            print(f"\n{'='*60}")
            print(f"STEP 2.{i+1}: {display_name}")
            print(f"{'='*60}", flush=True)
            result = await check_job(page, job_name, display_name, is_microservice) if not is_microservice else await check_report_jobs(page)
            results.append((i, result))

        # Screenshot
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        screenshot_path = str(MEDIA_DIR / f"sscp_jobs_{ts}.png")
        try:
            await page.screenshot(path=screenshot_path, full_page=True)
            print(f"\nScreenshot saved: {os.path.basename(screenshot_path)}", flush=True)
        except Exception:
            pass

        await browser.close()
    return results


async def run_monitor():
    """Main monitoring function with EPIPE recovery."""
    print("Starting SSCP Schedule Jobs Monitor...")

    # Step 1: Login
    print("\n" + "=" * 60)
    print("STEP 1: Logging into SSCP...")
    print("=" * 60)

    try:
        manager = SscpAuthManager()
        auth_data = await manager.refresh_auth()
        print(f"   Login status: SUCCESS")
        print(f"   Session URL: {auth_data['session_info']['url']}")
    except Exception as e:
        print(f"   ERROR: {e}")
        sys.exit(1)

    # Step 2: Check all jobs, restarting playwright context on EPIPE
    result_map = {}  # job_idx -> result
    next_idx = 0
    max_retries = 3

    for attempt in range(max_retries):
        if next_idx >= len(JOBS):
            break
        if attempt > 0:
            print(f"\n[EPIPE recovery] Retrying from job {next_idx+1}, attempt {attempt+1}", flush=True)
        try:
            results = await _check_all_jobs(auth_data, start_idx=next_idx)
            for idx, result in results:
                result_map[idx] = result
            next_idx = len(JOBS)  # All done
        except Exception as e:
            error_msg = str(e)
            print(f"\n  ERROR in playwright context: {error_msg}", flush=True)
            if "EPIPE" in error_msg or "Target closed" in error_msg:
                # Find the last successful index and retry from there
                last_ok = max(result_map.keys()) if result_map else next_idx
                next_idx = last_ok + 1
                continue
            else:
                # Non-recoverable error — record it and continue
                for i in range(next_idx, len(JOBS)):
                    if i not in result_map:
                        result_map[i] = {
                            "job": JOBS[i][1], "status": "ERROR", "detail": None,
                            "succeeded": False, "task_status": "", "datetime_msg": error_msg,
                        }
                next_idx = len(JOBS)

    # Fill in any missing results
    for i in range(len(JOBS)):
        if i not in result_map:
            result_map[i] = {
                "job": JOBS[i][1], "status": "ERROR", "detail": None,
                "succeeded": False, "task_status": "", "datetime_msg": "Not checked (max retries exceeded)",
            }

    results = [result_map[i] for i in range(len(JOBS))]

    # Step 3: Build report
    report = build_report(results)
    save_report(report)
    send_dingtalk_alert(report)

    print("\n" + "=" * 60)
    print("COMPLETE")
    print("=" * 60)

    return report




def build_report(results):
    """Build report from job check results."""
    all_ok = True
    job_summaries = []

    for r in results:
        if r.get("is_report_group"):
            # Report microservice group
            sub_jobs = r.get("sub_jobs", [])
            sub_ok = all(j.get("succeeded", False) for j in sub_jobs)
            if not sub_ok:
                all_ok = False
            job_summaries.append({
                "name": r["job"],
                "status": "OK" if sub_ok else "FAIL",
                "detail": f"{r.get('job_count', 0)} report jobs found",
                "succeeded": sub_ok,
                "datetime_msg": f"Checked {len(sub_jobs)} sub-jobs",
                "sub_jobs": sub_jobs,
            })
        else:
            ok = r.get("succeeded", False)
            if not ok:
                all_ok = False
            job_summaries.append(r)

    severity = "NORMAL" if all_ok else "WARNING"

    return {
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S CST"),
        "severity": severity,
        "jobs": job_summaries,
    }


def save_report(report):
    """Save report to logs/ directory."""
    now = datetime.datetime.now()
    log_file = LOG_DIR / f"sscp_jobs_{now:%Y%m%d_%H%M%S}.txt"

    lines = [
        "=" * 60,
        "SSCP Schedule Jobs Monitor Report",
        f"Time: {report['timestamp']}",
        f"Severity: {report['severity']}",
        "=" * 60,
    ]

    for job in report["jobs"]:
        name = job.get("name", job.get("job", "unknown"))
        lines.append(f"\n{name}:")
        lines.append(f"  Status: {job['status']}")
        lines.append(f"  Succeeded: {job.get('succeeded', False)}")
        lines.append(f"  {job['datetime_msg']}")

        detail = job.get("detail")
        if detail and isinstance(detail, dict) and "last_execute_time" in detail:
            lines.append(f"  Last Execute Time: {detail['last_execute_time']}")
            lines.append(f"  Task Status: {detail.get('task_status', '')}")
            lines.append(f"  Fail Times: {detail.get('fail_times', '')}")

        sub_jobs = job.get("sub_jobs", [])
        if sub_jobs:
            lines.append(f"\n  Sub-jobs:")
            for sj in sub_jobs:
                ts = sj.get("task_status", "")
                succeeded_mark = "Succeeded" if ts == "Succeeded" else f"NOT Succeeded ({ts})"
                lines.append(f"    {sj['job']}: {sj.get('datetime_msg', '')} — {succeeded_mark}")

    with open(log_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Report saved to {log_file}")


def send_dingtalk_alert(report):
    """Send alert to DingTalk."""
    severity = report["severity"]
    account = DEFAULT_USERNAME or "unknown"
    message = f"[06:00] Check the SSCP Schedule Jobs — Account: {account} — Severity: {severity}"

    for job in report["jobs"]:
        name = job.get("name", job.get("job", "unknown"))
        status_icon = "OK" if job.get("succeeded", False) else "FAIL"
        message += f"\n  [{status_icon}] {name}: {job['datetime_msg']}"

        # Show sub-job details for report group
        sub_jobs = job.get("sub_jobs", [])
        if sub_jobs:
            for sj in sub_jobs:
                ts = sj.get("task_status", "")
                sub_icon = "OK" if ts == "Succeeded" else "FAIL"
                let = sj.get("detail", {}).get("last_execute_time", "") if isinstance(sj.get("detail"), dict) else ""
                message += f"\n      [{sub_icon}] {sj['job']}: Last: {let} | Task Status: {ts}"

    result = send_via_webhook(message)
    print(f"\nDingTalk sent: {result}")
    return result


if __name__ == "__main__":
    asyncio.run(run_monitor())
