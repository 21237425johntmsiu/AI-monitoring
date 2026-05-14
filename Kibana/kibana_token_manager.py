"""Kibana Token Manager - Handles daily token refresh and validation."""

import asyncio
import datetime
import json
import logging
from pathlib import Path

from playwright.async_api import async_playwright

from config import (
    AUTH_WAIT,
    BROWSER_CONFIG,
    KIBANA_LOGIN,
    PASSWORD,
    SPA_RENDER_WAIT,
    TOKEN_FILE,
    USERNAME,
)

logger = logging.getLogger(__name__)


class KibanaTokenManager:
    """Manages Kibana authentication tokens with daily refresh capability."""

    def __init__(self):
        self.token_file = Path(TOKEN_FILE)

    def is_token_expired(self):
        """Check if the saved token is expired (older than 24 hours)."""
        if not self.token_file.exists():
            return True
        try:
            with open(self.token_file, "r") as f:
                auth_data = json.load(f)
            saved_ts = datetime.datetime.fromisoformat(auth_data.get("timestamp"))
            age = (datetime.datetime.now() - saved_ts).total_seconds()
            return age > 24 * 3600
        except Exception as e:
            logger.warning("Token expiration check failed: %s", e)
            return True

    def get_current_token_age_hours(self):
        """Get how many hours since the token was created."""
        if not self.token_file.exists():
            return float("inf")
        try:
            with open(self.token_file, "r") as f:
                auth_data = json.load(f)
            saved_ts = datetime.datetime.fromisoformat(auth_data.get("timestamp"))
            return (datetime.datetime.now() - saved_ts).total_seconds() / 3600
        except Exception:
            return float("inf")

    async def refresh_token(self):
        """Refresh the authentication token by logging in again."""
        logger.info("Refreshing Kibana authentication token...")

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
                await page.goto(KIBANA_LOGIN, wait_until="domcontentloaded", timeout=60000)
                await page.wait_for_load_state("networkidle", timeout=60000)
                await asyncio.sleep(5)

                # Fill credentials
                await _safe_fill(page, 'input[name="username"]', USERNAME,
                                 fallback="input[type='text'], input:not([type])")
                await _safe_fill(page, 'input[name="password"]', PASSWORD,
                                 fallback="input[type='password']")

                # Track API response
                api_response_holder = {"response": None}

                def _capture(response):
                    if "/api/security/v1/login" in response.url:
                        api_response_holder["response"] = response

                page.on("response", _capture)

                # Click login
                try:
                    btn = await page.wait_for_selector(
                        "button.euiButton--primary.euiButton--fill", timeout=10000
                    )
                    await btn.click()
                except Exception:
                    buttons = await page.query_selector_all(
                        'button[type="submit"], button:not([disabled])'
                    )
                    if buttons:
                        await buttons[0].click()

                # Wait for API auth
                api_login_success = False
                for _ in range(10):
                    await asyncio.sleep(1)
                    resp = api_response_holder["response"]
                    if resp is not None:
                        api_login_success = resp.status == 204
                        break

                await asyncio.sleep(AUTH_WAIT)

                cookies = await context.cookies()
                user_agent = await page.evaluate("navigator.userAgent")

                auth_data = {
                    "timestamp": datetime.datetime.now().isoformat(),
                    "cookies": cookies,
                    "headers": {"User-Agent": user_agent},
                    "session_info": {"url": page.url, "title": await page.title()},
                    "storage": {"cookies": cookies, "origins": []},
                    "session_id": f"{int(datetime.datetime.now().timestamp())}.{hash(str(cookies)) % 1000000}",
                    "url_at_capture": page.url,
                }

                self.token_file.parent.mkdir(parents=True, exist_ok=True)
                with open(self.token_file, "w") as f:
                    json.dump(auth_data, f, indent=2, ensure_ascii=False)

                logger.info("Token refreshed and saved to %s", self.token_file)
                return auth_data

            except Exception as e:
                logger.error("Token refresh failed: %s", e)
                raise
            finally:
                await browser.close()

    def load_token(self):
        """Load the current authentication token."""
        if not self.token_file.exists():
            raise FileNotFoundError(f"Token file not found: {self.token_file}")
        with open(self.token_file, "r") as f:
            return json.load(f)

    async def ensure_fresh_token(self):
        """Ensure we have a fresh token -- refresh if needed."""
        if self.is_token_expired():
            logger.info("Token expired, refreshing...")
            return await self.refresh_token()
        else:
            age = self.get_current_token_age_hours()
            logger.info("Token is %.1f hours old (still valid)", age)
            return self.load_token()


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


# Convenience functions
async def refresh_kibana_token():
    manager = KibanaTokenManager()
    return await manager.refresh_token()


async def ensure_fresh_kibana_token():
    manager = KibanaTokenManager()
    return await manager.ensure_fresh_token()


def is_kibana_token_valid():
    manager = KibanaTokenManager()
    return not manager.is_token_expired()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    asyncio.run(refresh_kibana_token())
