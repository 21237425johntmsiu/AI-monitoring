"""Grafana authentication cookie management with auto-refresh."""

import asyncio
import datetime
import json
import os
from pathlib import Path

from config import (
    AUTH_EXPIRY_SECONDS,
    AUTH_WAIT,
    BROWSER_CONFIG,
    COOKIE_FILE,
    GRAFANA_LOGIN,
    NAVIGATION_TIMEOUT,
    PASSWORD,
    SPA_RENDER_WAIT,
    USERNAME,
)


class GrafanaAuthManager:
    """Manages Grafana session cookies with automatic refresh."""

    def __init__(self, cookie_file=None):
        self.cookie_file = cookie_file or COOKIE_FILE

    def _load_cookies(self):
        """Load saved cookies from disk."""
        if not self.cookie_file.exists():
            return None
        try:
            with open(self.cookie_file, "r") as f:
                data = json.load(f)
            saved_at = data.get("saved_at", "")
            cookies = data.get("cookies", [])
            if saved_at and cookies:
                saved_time = datetime.datetime.fromisoformat(saved_at)
                age = (datetime.datetime.now() - saved_time).total_seconds()
                if age < AUTH_EXPIRY_SECONDS:
                    return cookies
                print(f"[GrafanaAuth] Saved cookies expired ({age/3600:.1f}h old)")
        except Exception as e:
            print(f"[GrafanaAuth] Failed to load cookies: {e}")
        return None

    def _save_cookies(self, cookies):
        """Save cookies to disk with timestamp."""
        data = {
            "saved_at": datetime.datetime.now().isoformat(),
            "cookies": cookies,
        }
        with open(self.cookie_file, "w") as f:
            json.dump(data, f, indent=2)
        print(f"[GrafanaAuth] Cookies saved to {self.cookie_file}")

    async def refresh_auth(self):
        """Perform a fresh login and save cookies."""
        print("[GrafanaAuth] Refreshing authentication...")
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-setuid-sandbox"],
            )
            context = await browser.new_context(
                ignore_https_errors=True,
                viewport={"width": 1920, "height": 1080},
            )
            page = await context.new_page()

            try:
                await page.goto(
                    GRAFANA_LOGIN,
                    wait_until="networkidle",
                    timeout=NAVIGATION_TIMEOUT,
                )
                await asyncio.sleep(SPA_RENDER_WAIT)

                await page.fill('input[name="user"]', USERNAME)
                await page.fill('input[name="password"]', PASSWORD)
                await page.click('button[type="submit"]')
                await asyncio.sleep(AUTH_WAIT)

                # Verify login succeeded
                current_url = page.url
                if "login" in current_url and "orgId" not in current_url:
                    # Still on login page — check if it's the redirect or actual failure
                    await asyncio.sleep(3)
                    current_url = page.url

                cookies = await context.cookies()
                self._save_cookies(cookies)
                print(f"[GrafanaAuth] Login successful, {len(cookies)} cookies saved")
                return cookies

            finally:
                await browser.close()

    async def ensure_fresh_auth(self):
        """Load saved cookies or refresh if missing/expired."""
        cookies = self._load_cookies()
        if cookies:
            print(f"[GrafanaAuth] Using saved cookies ({len(cookies)} cookies)")
            return cookies
        return await self.refresh_auth()


async def refresh_grafana_session():
    """Convenience function for manual auth refresh."""
    manager = GrafanaAuthManager()
    return await manager.refresh_auth()


if __name__ == "__main__":
    asyncio.run(refresh_grafana_session())
