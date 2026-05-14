"""Zabbix Auth Manager - Handles cookie-based auth refresh and validation"""

import asyncio
import json
import datetime
import logging
from pathlib import Path
from playwright.async_api import async_playwright

from config import (
    ZABBIX_LOGIN,
    DEFAULT_USERNAME,
    DEFAULT_PASSWORD,
    AUTH_COOKIE_FILE,
    AUTH_EXPIRY_SECONDS,
    BROWSER_CONFIG,
    AUTH_WAIT,
)

logger = logging.getLogger(__name__)


class ZabbixAuthManager:
    """Manages Zabbix authentication cookies with daily refresh capability"""

    def __init__(self):
        self.cookie_file = Path(AUTH_COOKIE_FILE)

    def _read_auth_data(self):
        """Read and parse the auth cookie file. Returns dict or None."""
        if not self.cookie_file.exists():
            return None
        try:
            with open(self.cookie_file, "r") as f:
                return json.load(f)
        except Exception as e:
            logger.error("Error reading auth data: %s", e)
            return None

    def is_auth_expired(self):
        """Check if the saved auth is expired (older than configured expiry)"""
        auth_data = self._read_auth_data()
        if auth_data is None:
            return True

        try:
            saved_timestamp = datetime.datetime.fromisoformat(
                auth_data.get("timestamp")
            )
            if saved_timestamp.tzinfo is None:
                saved_timestamp = saved_timestamp.replace(
                    tzinfo=datetime.timezone.utc
                )
            current_time = datetime.datetime.now(datetime.timezone.utc)

            time_diff = current_time - saved_timestamp
            return time_diff.total_seconds() > AUTH_EXPIRY_SECONDS
        except Exception as e:
            logger.error("Error checking auth expiration: %s", e)
            return True

    def get_current_auth_age_hours(self):
        """Get how many hours since the auth was created"""
        auth_data = self._read_auth_data()
        if auth_data is None:
            return float("inf")

        try:
            saved_timestamp = datetime.datetime.fromisoformat(
                auth_data.get("timestamp")
            )
            if saved_timestamp.tzinfo is None:
                saved_timestamp = saved_timestamp.replace(
                    tzinfo=datetime.timezone.utc
                )
            current_time = datetime.datetime.now(datetime.timezone.utc)
            time_diff = current_time - saved_timestamp
            return time_diff.total_seconds() / 3600
        except Exception:
            return float("inf")

    async def _fill_credentials(self, page):
        """Fill username and password fields. Returns True on success."""
        username_filled = False
        try:
            username_input = await page.wait_for_selector(
                'input[name="name"]', timeout=10000
            )
            await username_input.fill(DEFAULT_USERNAME)
            logger.info("Username entered: %s", DEFAULT_USERNAME)
            username_filled = True
        except Exception as e:
            logger.warning("Error filling username: %s", e)
            try:
                text_inputs = await page.query_selector_all(
                    'input[type="text"], input:not([type])'
                )
                if text_inputs:
                    await text_inputs[0].fill(DEFAULT_USERNAME)
                    logger.info(
                        "Username entered in first text input: %s",
                        DEFAULT_USERNAME,
                    )
                    username_filled = True
                else:
                    logger.error("No username field found")
            except Exception as e2:
                logger.error("Fallback username approach failed: %s", e2)

        if not username_filled:
            return False

        password_filled = False
        try:
            password_input = await page.wait_for_selector(
                'input[name="password"]', timeout=10000
            )
            await password_input.fill(DEFAULT_PASSWORD)
            logger.info("Password entered")
            password_filled = True
        except Exception as e:
            logger.warning("Error filling password: %s", e)
            try:
                password_inputs = await page.query_selector_all(
                    'input[type="password"]'
                )
                if password_inputs:
                    await password_inputs[0].fill(DEFAULT_PASSWORD)
                    logger.info("Password entered in password input")
                    password_filled = True
                else:
                    logger.error("No password field found")
            except Exception as e2:
                logger.error("Fallback password approach failed: %s", e2)

        return password_filled

    async def _click_login(self, page):
        """Click the login button. Returns True on success."""
        try:
            login_button = await page.wait_for_selector(
                "button#enter", timeout=10000
            )
            await login_button.click()
            logger.info("Login button clicked")
            return True
        except Exception as e:
            logger.warning("Error clicking login button: %s", e)
            try:
                buttons = await page.query_selector_all(
                    'button[type="submit"], button:not([disabled])'
                )
                if buttons:
                    await buttons[0].click()
                    logger.info("First available button clicked")
                    return True
                else:
                    logger.error("No button found to click")
                    return False
            except Exception as e2:
                logger.error("Fallback button approach failed: %s", e2)
                return False

    async def refresh_auth(self):
        """Refresh the authentication by logging in again"""
        logger.info("=" * 60)
        logger.info("REFRESHING ZABBIX AUTHENTICATION")
        logger.info("=" * 60)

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
                logger.info("[1/5] Navigating to login page: %s", ZABBIX_LOGIN)
                await page.goto(
                    ZABBIX_LOGIN,
                    wait_until="domcontentloaded",
                    timeout=60000,
                )

                logger.info("[2/5] Waiting for page to render...")
                await page.wait_for_load_state("networkidle", timeout=60000)
                await asyncio.sleep(5)

                logger.info("[3/5] Filling login credentials...")
                credentials_ok = await self._fill_credentials(page)
                if not credentials_ok:
                    raise RuntimeError("Failed to fill login credentials")

                logger.info("[4/5] Clicking login button...")
                login_ok = await self._click_login(page)
                if not login_ok:
                    raise RuntimeError("Failed to click login button")

                logger.info("[5/5] Waiting for login response...")
                await asyncio.sleep(AUTH_WAIT)

                cookies = await context.cookies()
                user_agent = await page.evaluate("navigator.userAgent")

                now = datetime.datetime.now(datetime.timezone.utc)
                auth_data = {
                    "timestamp": now.isoformat(),
                    "cookies": cookies,
                    "headers": {
                        "User-Agent": user_agent,
                    },
                    "session_info": {
                        "url": page.url,
                        "title": await page.title(),
                    },
                    "storage": {
                        "cookies": cookies,
                        "origins": [],
                    },
                    "session_id": f"{int(now.timestamp())}.{hash(str(cookies)) % 1000000}",
                    "url_at_capture": page.url,
                }

                self.cookie_file.parent.mkdir(parents=True, exist_ok=True)
                with open(self.cookie_file, "w") as f:
                    json.dump(auth_data, f, indent=2, ensure_ascii=False)

                logger.info(
                    "Auth refreshed and saved to: %s", self.cookie_file
                )
                logger.info("New auth timestamp: %s", auth_data["timestamp"])

                return auth_data

            except Exception as e:
                logger.error("Error refreshing auth: %s", e)
                raise
            finally:
                await browser.close()

    def load_auth(self):
        """Load the current authentication data"""
        if not self.cookie_file.exists():
            raise FileNotFoundError(
                f"Auth cookie file not found: {self.cookie_file}"
            )

        with open(self.cookie_file, "r") as f:
            return json.load(f)

    async def ensure_fresh_auth(self):
        """Ensure we have fresh auth - refresh if needed"""
        if self.is_auth_expired():
            logger.info("Auth is expired or doesn't exist. Refreshing...")
            return await self.refresh_auth()
        else:
            hours_old = self.get_current_auth_age_hours()
            logger.info(
                "Auth is %.1f hours old (still valid, < 24 hours)", hours_old
            )
            return self.load_auth()


# Convenience functions for direct use
async def refresh_zabbix_auth():
    """Convenience function to refresh Zabbix auth"""
    manager = ZabbixAuthManager()
    return await manager.refresh_auth()


async def ensure_fresh_zabbix_auth():
    """Convenience function to ensure we have fresh auth"""
    manager = ZabbixAuthManager()
    return await manager.ensure_fresh_auth()


def is_zabbix_auth_valid():
    """Check if current auth is valid"""
    manager = ZabbixAuthManager()
    return not manager.is_auth_expired()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    logger.info("Running Zabbix auth refresh...")
    asyncio.run(refresh_zabbix_auth())
