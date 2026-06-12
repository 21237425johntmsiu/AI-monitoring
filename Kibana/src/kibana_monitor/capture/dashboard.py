"""Dashboard navigation, screenshot, and DOM extraction orchestration."""

import asyncio
import datetime
import logging

from ..config import DASHBOARDS, MEDIA_DIR, NAVIGATION_TIMEOUT
from .browser import managed_browser_with_cookies
from .dom_extractor import extract_metrics, save_dashboard_analysis

logger = logging.getLogger(__name__)


def _now_ts():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


async def capture_single_dashboard(key, auth_data):
    """Navigate to one dashboard, screenshot + extract DOM metrics.

    Returns {screenshot_path, dom_analysis, timestamp, dashboard_config}
    or {error, dom_analysis, timestamp, dashboard_config} on failure.
    """
    cfg = DASHBOARDS[key]
    logger.info("Capturing: %s", cfg["name"])

    async with managed_browser_with_cookies(auth_data["cookies"]) as (browser, context):
        try:
            page = await context.new_page()
            await page.goto(cfg["url"], wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT)
            try:
                await page.wait_for_load_state("networkidle", timeout=60000)
            except Exception:
                logger.warning("networkidle timeout — proceeding with render wait")
            render_wait = cfg.get("render_wait", 15)
            logger.info("  waiting %ds for render...", render_wait)
            await asyncio.sleep(render_wait)

            ts = _now_ts()
            ss_path = str(MEDIA_DIR / f"{key}_{ts}.png")
            await page.screenshot(path=ss_path, full_page=True)

            await save_dashboard_analysis(page, ts)

            dom = await extract_metrics(page)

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


async def capture_all_dashboards(auth_data):
    """Navigate to every dashboard, screenshot + extract DOM metrics."""
    dashboard_data = {}

    async with managed_browser_with_cookies(auth_data["cookies"]) as (browser, context):
        for key, cfg in DASHBOARDS.items():
            logger.info("Capturing: %s", cfg["name"])
            page = await context.new_page()
            try:
                await page.goto(cfg["url"], wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT)
                try:
                    await page.wait_for_load_state("networkidle", timeout=60000)
                except Exception:
                    logger.warning("networkidle timeout — proceeding with render wait")
                render_wait = cfg.get("render_wait", 15)
                logger.info("  waiting %ds for render...", render_wait)
                await asyncio.sleep(render_wait)

                ts = _now_ts()
                ss_path = str(MEDIA_DIR / f"{key}_{ts}.png")
                await page.screenshot(path=ss_path, full_page=True)

                await save_dashboard_analysis(page, ts)

                dom = await extract_metrics(page)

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

    return dashboard_data
