"""SSCP Auth Manager - Handles cookie-based auth refresh and validation with CAPTCHA solving."""

import asyncio
import json
import base64
import datetime
import logging
import os
import re
from pathlib import Path
from playwright.async_api import async_playwright
from openai import OpenAI

from config import (
    SSCP_LOGIN,
    DEFAULT_USERNAME,
    DEFAULT_PASSWORD,
    AUTH_COOKIE_FILE,
    AUTH_EXPIRY_SECONDS,
    BROWSER_CONFIG,
    AUTH_WAIT,
)

logger = logging.getLogger(__name__)


def _load_dashscope2_api_key():
    """Load DASHSCOPE2_API_KEY from ~/.bashrc or env."""
    bashrc = os.path.expanduser("~/.bashrc")
    if os.path.exists(bashrc):
        with open(bashrc, "r") as f:
            for line in f:
                m = re.search(r'export\s+DASHSCOPE2_API_KEY=["\']?([^"\'\s]+)["\']?', line)
                if m:
                    return m.group(1)
    return os.getenv("DASHSCOPE2_API_KEY")


def _solve_captcha(captcha_b64):
    """Solve CAPTCHA using DashScope multimodal model.
    
    Args:
        captcha_b64: Base64-encoded captcha image (without data URI prefix).
    
    Returns:
        The captcha text string.
    """
    api_key = _load_dashscope2_api_key()
    if not api_key:
        raise ValueError("DASHSCOPE2_API_KEY not configured")
    
    client = OpenAI(
        api_key=api_key,
        base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
    )
    
    data_uri = f"data:image/jpeg;base64,{captcha_b64}"
    
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": data_uri}},
                {"type": "text", "text": "Read the captcha code. Return ONLY the 4 characters, nothing else."},
            ],
        }
    ]
    
    completion = client.chat.completions.create(
        model="qwen3.5-flash",
        messages=messages,
        max_tokens=10,
    )
    
    result = completion.choices[0].message.content.strip()
    # Clean up - remove any quotes, spaces, or extra chars
    result = re.sub(r'[^a-zA-Z0-9]', '', result)
    logger.info("CAPTCHA solved: %s", result)
    return result


async def _solve_captcha_from_screenshot(page, captcha_selector="img[src*='data:image']"):
    """Take a screenshot of the CAPTCHA element, crop it, and solve via AI.
    
    This is used when the base64 extraction from img src fails or when
    we need to capture the CAPTCHA visually from the page.
    
    Args:
        page: Playwright page object.
        captcha_selector: CSS selector for the CAPTCHA image element.
    
    Returns:
        The captcha text string, or None if solving fails.
    """
    import tempfile
    import os
    
    try:
        # Find the CAPTCHA element
        captcha_element = await page.query_selector(captcha_selector)
        if not captcha_element:
            logger.warning("CAPTCHA element not found with selector: %s", captcha_selector)
            return None
        
        # Get element bounding box for cropping
        box = await captcha_element.bounding_box()
        if not box:
            logger.warning("Could not get CAPTCHA bounding box")
            return None
        
        # Take a screenshot of just the CAPTCHA element
        # Add some padding to ensure we capture the full image
        padding = 5
        clip = {
            "x": max(0, box["x"] - padding),
            "y": max(0, box["y"] - padding),
            "width": box["width"] + padding * 2,
            "height": box["height"] + padding * 2,
        }
        
        # Save to temp file
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            temp_path = f.name
        
        await page.screenshot(path=temp_path, clip=clip)
        logger.info("CAPTCHA screenshot saved to: %s (clip: %s)", temp_path, clip)
        
        # Read the screenshot and convert to base64
        with open(temp_path, "rb") as f:
            img_bytes = f.read()
        
        captcha_b64 = base64.b64encode(img_bytes).decode("utf-8")
        
        # Clean up temp file
        try:
            os.unlink(temp_path)
        except Exception:
            pass
        
        # Solve via AI
        captcha_text = _solve_captcha(captcha_b64)
        return captcha_text
        
    except Exception as e:
        logger.error("Error solving CAPTCHA from screenshot: %s", e)
        return None


class SscpAuthManager:
    """Manages SSCP authentication cookies with daily refresh capability"""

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
        """Fill UserID, Password, and Verify Code fields. Returns True on success."""
        # Fill UserID (placeholder: "Please enter the UserID")
        username_filled = False
        try:
            inputs = await page.query_selector_all('input[type="text"]')
            for inp in inputs:
                placeholder = await inp.get_attribute("placeholder") or ""
                if "UserID" in placeholder or "userid" in placeholder.lower():
                    await inp.fill(DEFAULT_USERNAME)
                    logger.info("UserID filled")
                    username_filled = True
                    break
        except Exception as e:
            logger.warning("Error filling UserID: %s", e)

        if not username_filled:
            # Fallback: first text input
            try:
                inputs = await page.query_selector_all('input[type="text"]')
                if inputs:
                    await inputs[0].fill(DEFAULT_USERNAME)
                    logger.info("UserID filled in first text input")
                    username_filled = True
            except Exception as e:
                logger.error("Fallback UserID failed: %s", e)

        if not username_filled:
            logger.error("Could not find UserID field")
            return False

        # Fill Password
        password_filled = False
        try:
            pw_inputs = await page.query_selector_all('input[type="password"]')
            if pw_inputs:
                await pw_inputs[0].fill(DEFAULT_PASSWORD)
                logger.info("Password filled")
                password_filled = True
        except Exception as e:
            logger.warning("Error filling Password: %s", e)

        if not password_filled:
            logger.error("Could not find Password field")
            return False

        # Fill Verify Code (CAPTCHA)
        captcha_filled = False
        try:
            # Find captcha input by placeholder
            captcha_input = None
            text_inputs = await page.query_selector_all('input[type="text"]')
            for inp in text_inputs:
                placeholder = await inp.get_attribute("placeholder") or ""
                if "Verify" in placeholder or "verify" in placeholder.lower() or "code" in placeholder.lower():
                    captcha_input = inp
                    break

            if not captcha_input:
                # Fallback: third text input (after UserID)
                text_inputs = await page.query_selector_all('input[type="text"]')
                if len(text_inputs) >= 2:
                    captcha_input = text_inputs[1]

            if captcha_input:
                # Try method 1: Find captcha image base64 data URI
                imgs = await page.query_selector_all("img")
                captcha_b64 = None
                for img in imgs:
                    src = await img.get_attribute("src") or ""
                    if src.startswith("data:image"):
                        captcha_b64 = src.split(",", 1)[1]
                        break

                if captcha_b64:
                    captcha_text = _solve_captcha(captcha_b64)
                    await captcha_input.fill(captcha_text)
                    logger.info("CAPTCHA filled (from base64 src): %s", captcha_text)
                    captcha_filled = True
                else:
                    # Method 2: Take screenshot of CAPTCHA element, crop, and solve
                    logger.info("No base64 CAPTCHA found, trying screenshot-based solving...")
                    captcha_text = await _solve_captcha_from_screenshot(page)
                    if captcha_text:
                        await captcha_input.fill(captcha_text)
                        logger.info("CAPTCHA filled (from screenshot): %s", captcha_text)
                        captcha_filled = True
                    else:
                        logger.warning("CAPTCHA solving failed - no base64 and screenshot approach failed")
            else:
                logger.warning("No CAPTCHA input field found")
        except Exception as e:
            logger.warning("Error filling CAPTCHA: %s", e)

        if not captcha_filled:
            logger.error("Could not fill CAPTCHA")
            return False

        return True

    async def _click_login(self, page):
        """Click the Sign in button. Returns True on success."""
        try:
            # Look for "Sign in" button (could be <button> or <input type="button">)
            buttons = await page.query_selector_all("button, input[type='button'], input[type='submit']")
            for btn in buttons:
                tag = await btn.evaluate("el => el.tagName")
                if tag == "INPUT":
                    text = await btn.get_attribute("value") or ""
                else:
                    text = await btn.inner_text()
                if any(kw in text for kw in ["Sign in", "Sign In", "Login", "登录"]):
                    await btn.click()
                    logger.info("Login button clicked: %s", text)
                    return True
        except Exception as e:
            logger.warning("Error clicking login button: %s", e)

        # Fallback: first input[type=button] that's not "Register"
        try:
            buttons = await page.query_selector_all("input[type='button']")
            for btn in buttons:
                text = await btn.get_attribute("value") or ""
                if "Register" not in text and "register" not in text.lower():
                    await btn.click()
                    logger.info("Fallback button clicked: %s", text)
                    return True
        except Exception as e:
            logger.error("Fallback button failed: %s", e)

        logger.error("Could not find login button")
        return False

    async def refresh_auth(self):
        """Refresh the authentication by logging in again"""
        logger.info("=" * 60)
        logger.info("REFRESHING SSCP AUTHENTICATION")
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
                # Try to restore session first
                auth_data = self._read_auth_data()
                session_restored = False
                
                if auth_data and "storage" in auth_data:
                    logger.info("[1/7] Attempting to restore saved session...")
                    storage = auth_data["storage"]
                    
                    # Navigate to login URL first to establish origin
                    await page.goto(SSCP_LOGIN, wait_until="domcontentloaded", timeout=30000)
                    await page.wait_for_load_state("networkidle", timeout=30000)
                    await asyncio.sleep(2)
                    
                    # Restore localStorage
                    local_storage = storage.get("localStorage", {})
                    if local_storage:
                        for key, value in local_storage.items():
                            await page.evaluate(f"localStorage.setItem('{key}', {json.dumps(value)})")
                        logger.info("Restored localStorage: %s", list(local_storage.keys()))
                    
                    # Restore sessionStorage
                    session_storage = storage.get("sessionStorage", {})
                    if session_storage:
                        for key, value in session_storage.items():
                            await page.evaluate(f"sessionStorage.setItem('{key}', {json.dumps(value)})")
                        logger.info("Restored sessionStorage: %s", list(session_storage.keys()))
                    
                    # Restore cookies
                    cookies = storage.get("cookies", [])
                    if cookies:
                        await context.add_cookies(cookies)
                        logger.info("Restored %d cookies", len(cookies))
                    
                    # Wait for SPA to process restored storage
                    await asyncio.sleep(5)
                    
                    # Navigate to dashboard to verify session
                    from config import SSCP_DASHBOARD
                    await page.goto(SSCP_DASHBOARD, wait_until="domcontentloaded", timeout=60000)
                    await asyncio.sleep(10)
                    
                    # Check if session was restored successfully
                    current_url = page.url
                    title = await page.title()
                    logger.info("After restore - URL: %s, Title: %s", current_url, title)
                    
                    if "login" not in current_url.lower() and not current_url.rstrip("/").endswith("#/"):
                        session_restored = True
                        logger.info("Session restored successfully!")
                    else:
                        logger.info("Session restore failed - will perform fresh login")
                
                if not session_restored:
                    logger.info("[1/6] Session expired/invalid - performing fresh login")
                    await page.goto(SSCP_LOGIN, wait_until="domcontentloaded", timeout=60000)
                    await page.wait_for_load_state("networkidle", timeout=60000)
                    await asyncio.sleep(5)
                    
                    logger.info("[2/6] Filling login credentials (UserID + Password + CAPTCHA)...")
                    credentials_ok = await self._fill_credentials(page)
                    if not credentials_ok:
                        raise RuntimeError("Failed to fill login credentials")
                    
                    logger.info("[3/6] Clicking Sign in...")
                    login_ok = await self._click_login(page)
                    if not login_ok:
                        raise RuntimeError("Failed to click login button")
                    
                    logger.info("[4/6] Waiting for login response...")
                    await asyncio.sleep(AUTH_WAIT)
                    
                    # Verify login succeeded
                    current_url = page.url
                    title = await page.title()
                    if "login" in current_url.lower() or current_url.rstrip("/").endswith("#/"):
                        logger.warning("Login may have failed - still on login page: %s", current_url)
                        # Wait longer and retry
                        await asyncio.sleep(20)
                        current_url = page.url
                        title = await page.title()
                        if "login" in current_url.lower() or current_url.rstrip("/").endswith("#/"):
                            logger.error("Login failed after retry. URL: %s", current_url)
                            raise RuntimeError(f"Login failed: still on login page at {current_url}")
                    
                    logger.info("[5/6] Login successful!")
                    logger.info("[6/6] Capturing session cookies and localStorage...")
                else:
                    logger.info("[2/2] Session already valid, capturing current state...")

                cookies = await context.cookies()
                user_agent = await page.evaluate("navigator.userAgent")
                
                # Capture localStorage and sessionStorage
                local_storage = await page.evaluate(
                    "() => { const d = {}; for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); d[k] = localStorage.getItem(k); } return d; }"
                )
                session_storage = await page.evaluate(
                    "() => { const d = {}; for (let i = 0; i < sessionStorage.length; i++) { const k = sessionStorage.key(i); d[k] = sessionStorage.getItem(k); } return d; }"
                )
                
                logger.info("localStorage keys: %s", list(local_storage.keys()))
                logger.info("sessionStorage keys: %s", list(session_storage.keys()))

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
                        "localStorage": local_storage,
                        "sessionStorage": session_storage,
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
                logger.info("Session URL: %s", page.url)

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
async def refresh_sscp_auth():
    """Convenience function to refresh SSCP auth"""
    manager = SscpAuthManager()
    return await manager.refresh_auth()


async def ensure_fresh_sscp_auth():
    """Convenience function to ensure we have fresh auth"""
    manager = SscpAuthManager()
    return await manager.ensure_fresh_auth()


def is_sscp_auth_valid():
    """Check if current auth is valid"""
    manager = SscpAuthManager()
    return not manager.is_auth_expired()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    logger.info("Running SSCP auth refresh...")
    asyncio.run(refresh_sscp_auth())
