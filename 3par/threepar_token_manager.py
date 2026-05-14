"""3PAR Token Manager - Handles session cookie management and refresh."""

import asyncio
import json
import datetime
import os
from pathlib import Path
from playwright.async_api import async_playwright

from config import (
    THREEPAR_LOGIN,
    THREEPAR_HOST,
    DEFAULT_USERNAME,
    DEFAULT_PASSWORD,
    SESSION_FILE,
    SYSTEMS,
    BROWSER_CONFIG,
    AUTH_WAIT,
)


class ThreeParTokenManager:
    """Manages 3PAR SSMC authentication sessions with refresh capability."""

    def __init__(self, system_key="PROD"):
        sys_config = SYSTEMS.get(system_key, SYSTEMS["PROD"])
        self.system_key = system_key
        self.host = sys_config["host"]
        self.login_url = f"{self.host}/#/login"
        self.session_file = Path(sys_config["session_file"])

    def is_session_expired(self):
        """Check if the saved session is expired (older than 8 hours)."""
        if not self.session_file.exists():
            return True

        try:
            with open(self.session_file, 'r') as f:
                session_data = json.load(f)

            saved_timestamp = datetime.datetime.fromisoformat(session_data.get('timestamp'))
            current_time = datetime.datetime.now()
            time_diff = current_time - saved_timestamp
            return time_diff.total_seconds() > 8 * 3600
        except Exception as e:
            print(f"Error checking session expiration: {e}")
            return True

    def get_current_session_age_hours(self):
        """Get how many hours since the session was created."""
        if not self.session_file.exists():
            return float('inf')

        try:
            with open(self.session_file, 'r') as f:
                session_data = json.load(f)

            saved_timestamp = datetime.datetime.fromisoformat(session_data.get('timestamp'))
            current_time = datetime.datetime.now()
            time_diff = current_time - saved_timestamp
            return time_diff.total_seconds() / 3600
        except Exception:
            return float('inf')

    async def refresh_session(self):
        """Refresh the session by logging in again."""
        label = self.system_key
        print("=" * 60)
        print(f"REFRESHING 3PAR SSMC SESSION ({label})")
        print(f"URL: {self.host}")
        print("=" * 60)

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=BROWSER_CONFIG['headless'],
                args=['--no-sandbox', '--disable-setuid-sandbox', '--ignore-certificate-errors']
            )
            context = await browser.new_context(
                ignore_https_errors=BROWSER_CONFIG['ignore_https_errors'],
                viewport=BROWSER_CONFIG['viewport']
            )
            page = await context.new_page()

            try:
                print(f"[1/5] Navigating to login page: {self.login_url}")
                await page.goto(self.login_url, wait_until='networkidle', timeout=60000)
                await asyncio.sleep(5)

                print("[2/5] Filling credentials...")
                try:
                    username_input = await page.wait_for_selector('input[name="username"]', timeout=10000)
                    await username_input.fill(DEFAULT_USERNAME)
                    print(f"   Username entered: {DEFAULT_USERNAME}")
                except Exception as e:
                    print(f"   Error filling username: {e}")
                    text_inputs = await page.query_selector_all('input[type="text"]')
                    if text_inputs:
                        await text_inputs[0].fill(DEFAULT_USERNAME)
                        print(f"   Username entered via fallback")

                try:
                    password_input = await page.wait_for_selector('input[name="password"]', timeout=10000)
                    await password_input.fill(DEFAULT_PASSWORD)
                    print("   Password entered")
                except Exception as e:
                    print(f"   Error filling password: {e}")
                    password_inputs = await page.query_selector_all('input[type="password"]')
                    if password_inputs:
                        await password_inputs[0].fill(DEFAULT_PASSWORD)
                        print("   Password entered via fallback")

                print("[3/5] Clicking login button...")
                try:
                    login_button = await page.wait_for_selector('button:has-text("Login")', timeout=10000)
                    await login_button.click()
                    print("   Login button clicked")
                except Exception as e:
                    print(f"   Error clicking login: {e}")
                    buttons = await page.query_selector_all('button:not([disabled])')
                    if buttons:
                        await buttons[0].click()
                        print("   First button clicked (fallback)")

                print("[4/5] Waiting for authentication...")
                await asyncio.sleep(AUTH_WAIT)

                final_url = page.url
                print(f"   Final URL: {final_url}")

                print("[5/5] Saving session data...")
                cookies = await context.cookies()
                storage = await context.storage_state()
                user_agent = await page.evaluate("navigator.userAgent")

                session_data = {
                    "timestamp": datetime.datetime.now().isoformat(),
                    "host": self.host,
                    "system_key": self.system_key,
                    "cookies": cookies,
                    "headers": {"User-Agent": user_agent},
                    "session_info": {
                        "url": final_url,
                        "title": await page.title()
                    },
                    "storage": storage,
                    "session_id": f"{int(datetime.datetime.now().timestamp())}.{hash(str(cookies)) % 1000000}",
                    "url_at_capture": final_url,
                }

                self.session_file.parent.mkdir(parents=True, exist_ok=True)
                with open(self.session_file, 'w') as f:
                    json.dump(session_data, f, indent=2, ensure_ascii=False)

                logged_in = "/login" not in final_url.lower()
                print(f"   Session saved. Login status: {'SUCCESS' if logged_in else 'MAY NEED INTERVENTION'}")

                return session_data

            except Exception as e:
                print(f"Error refreshing session: {e}")
                raise
            finally:
                await browser.close()

    def load_session(self):
        """Load the current session data."""
        if not self.session_file.exists():
            raise FileNotFoundError(f"Session file not found: {self.session_file}")

        with open(self.session_file, 'r') as f:
            return json.load(f)

    async def verify_session_valid(self, auth_data):
        """Verify session cookies are actually accepted by the server."""
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=BROWSER_CONFIG['headless'],
                args=['--no-sandbox', '--disable-setuid-sandbox', '--ignore-certificate-errors']
            )
            try:
                context = await browser.new_context(
                    ignore_https_errors=BROWSER_CONFIG['ignore_https_errors'],
                    viewport=BROWSER_CONFIG['viewport']
                )
                await context.add_cookies(auth_data['cookies'])
                page = await context.new_page()

                dashboard_url = self.login_url.replace('/login', '/#/dashboard')
                await page.goto(dashboard_url,
                               wait_until='domcontentloaded', timeout=30000)
                await asyncio.sleep(3)

                final_url = page.url
                is_logged_in = '/login' not in final_url.lower() and '/dashboard' in final_url.lower()

                title = await page.title()
                print(f"   Session verification: URL={final_url}, Title={title}, LoggedIn={is_logged_in}")

                return is_logged_in
            finally:
                await browser.close()

    async def ensure_fresh_session(self):
        """Ensure we have a fresh session - refresh if needed."""
        if self.is_session_expired():
            print("Session is expired or doesn't exist. Refreshing...")
            return await self.refresh_session()
        else:
            hours_old = self.get_current_session_age_hours()
            print(f"Session is {hours_old:.1f} hours old, verifying with server...")

            auth_data = self.load_session()
            is_valid = await self.verify_session_valid(auth_data)

            if not is_valid:
                print("Server rejected session cookies. Refreshing...")
                return await self.refresh_session()
            else:
                print("Session verified successfully.")
                return auth_data


async def refresh_threepar_session(system_key="PROD"):
    """Convenience function to refresh 3PAR session."""
    manager = ThreeParTokenManager(system_key)
    return await manager.refresh_session()


async def ensure_fresh_threepar_session(system_key="PROD"):
    """Convenience function to ensure we have a fresh session."""
    manager = ThreeParTokenManager(system_key)
    return await manager.ensure_fresh_session()


def is_threepar_session_valid(system_key="PROD"):
    """Check if current session is valid."""
    manager = ThreeParTokenManager(system_key)
    return not manager.is_session_expired()


if __name__ == "__main__":
    print("Running 3PAR session refresh...")
    asyncio.run(refresh_threepar_session())
