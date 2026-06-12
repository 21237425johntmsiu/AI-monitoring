"""Kibana login flow via Playwright."""

import asyncio
import datetime
import json
import logging

from ..config import (
    AUTH_WAIT,
    KIBANA_LOGIN,
    NAVIGATION_TIMEOUT,
    SPA_RENDER_WAIT,
    TOKEN_FILE,
    USERNAME,
    PASSWORD,
)
from .browser import managed_browser

logger = logging.getLogger(__name__)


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


async def login_and_capture_tokens():
    """Login to Kibana and save auth tokens to TOKEN_FILE.

    Returns (success: bool, final_url: str).
    Retries up to 3 times on EPIPE / Target closed errors.
    """
    logger.info("Logging into Kibana...")

    max_retries = 3
    for attempt in range(max_retries):
        try:
            return await _login_attempt()
        except Exception as e:
            error_msg = str(e)
            if ("EPIPE" in error_msg or "Target closed" in error_msg) and attempt < max_retries - 1:
                logger.warning("[EPIPE recovery] Login attempt %d failed: %s — retrying in 3s",
                               attempt + 1, error_msg)
                await asyncio.sleep(3)
            else:
                logger.error("Login error (attempt %d/%d): %s", attempt + 1, max_retries, e, exc_info=True)
                return False, error_msg

    return False, "Max retries exceeded"


async def _login_attempt():
    """Single login attempt. Raises on EPIPE / browser crash."""

    async with managed_browser() as (browser, context):
        page = await context.new_page()

        try:
            await page.goto(KIBANA_LOGIN, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT)
            await page.wait_for_load_state("networkidle", timeout=60000)
            await asyncio.sleep(SPA_RENDER_WAIT)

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
            error_msg = str(e)
            if "EPIPE" in error_msg or "Target closed" in error_msg:
                raise  # Let outer retry loop handle EPIPE
            logger.error("Login error: %s", e, exc_info=True)
            return False, error_msg
