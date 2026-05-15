#!/usr/bin/env python3
"""
Test the improved login functionality with correct selectors
"""

import asyncio
from playwright.async_api import async_playwright
import datetime
import json
from pathlib import Path

# Configuration - same as in the actual scripts
ZABBIX_LOGIN = "https://zabbix001.sscp.mtr.com.hk/index.php"
USERNAME = "aliops4"
PASSWORD = "Z@bbix001"
MEDIA_DIR = Path(__file__).parent / "media"
TOKEN_FILE = Path(__file__).parent / "zabbix_auth_cookies.json"
MEDIA_DIR.mkdir(exist_ok=True)

async def test_improved_login():
    """Test the improved login with specific Zabbix selectors"""
    print("Testing improved Zabbix login with specific selectors...")
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={'width': 1920, 'height': 1080}
        )
        page = await context.new_page()
        
        try:
            print(f"Navigating to {ZABBIX_LOGIN}...")
            await page.goto(ZABBIX_LOGIN, wait_until='networkidle', timeout=120000)
            
            # Wait for page to render
            await asyncio.sleep(5)
            
            # Take screenshot
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            screenshot_path = f"{MEDIA_DIR}/test_login_page_{ts}.png"
            await page.screenshot(path=screenshot_path, full_page=True)
            print(f"Screenshot saved: {screenshot_path}")
            
            print("Filling credentials with specific Zabbix selectors...")
            
            # Use the specific selectors that we identified
            try:
                # Look for username field by name attribute
                username_input = await page.wait_for_selector('input[name="name"]', timeout=10000)
                await username_input.fill(USERNAME)
                print(f"   ✓ Username filled: {USERNAME}")
            except Exception as e:
                print(f"   ⚠ Error filling username: {e}")
                # Fallback
                text_inputs = await page.query_selector_all('input[type="text"], input:not([type])')
                if text_inputs:
                    await text_inputs[0].fill(USERNAME)
                    print(f"   ✓ Username filled in first text input: {USERNAME}")
            
            try:
                # Look for password field by name attribute
                password_input = await page.wait_for_selector('input[name="password"]', timeout=10000)
                await password_input.fill(PASSWORD)
                print(f"   ✓ Password filled")
            except Exception as e:
                print(f"   ⚠ Error filling password: {e}")
                # Fallback
                password_inputs = await page.query_selector_all('input[type="password"]')
                if password_inputs:
                    await password_inputs[0].fill(PASSWORD)
                    print(f"   ✓ Password filled in password input")
            
            try:
                # Look for login button by id
                login_button = await page.wait_for_selector('button#enter', timeout=10000)
                await login_button.click()
                print(f"   ✓ Login button clicked")
            except Exception as e:
                print(f"   ⚠ Error clicking login button: {e}")
                # Fallback
                buttons = await page.query_selector_all('button[type="submit"], button:has-text("Login"), button:not([disabled])')
                if buttons:
                    await buttons[0].click()
                    print(f"   ✓ First available button clicked")
            
            # Wait for authentication
            print("Waiting for authentication...")
            await asyncio.sleep(15)
            
            # Check the final URL and title
            final_url = page.url
            final_title = await page.title()
            print(f"Final URL: {final_url}")
            print(f"Final title: {final_title}")
            
            # Determine if login was successful
            logged_in = "login" not in final_url.lower() and "auth" not in final_url.lower()
            print(f"Login status: {'SUCCESS' if logged_in else 'FAILED - still on login page'}")
            
            # Capture tokens if successful
            if logged_in:
                cookies = await context.cookies()
                
                token_data = {
                    "timestamp": datetime.datetime.now().isoformat(),
                    "cookies": cookies,
                    "headers": {"User-Agent": await page.evaluate("() => navigator.userAgent")},
                    "session_info": {"url": final_url, "title": final_title},
                    "storage": await context.storage_state(),
                    "session_id": str(datetime.datetime.now().timestamp()),
                    "url_at_capture": final_url,
                }
                
                with open(TOKEN_FILE, 'w') as f:
                    json.dump(token_data, f, indent=2)
                
                print(f"✓ Tokens saved to {TOKEN_FILE}")
                
                # Take final screenshot
                final_screenshot = f"{MEDIA_DIR}/post_login_{ts}.png"
                await page.screenshot(path=final_screenshot, full_page=True)
                print(f"✓ Post-login screenshot saved: {final_screenshot}")
            else:
                # Take error screenshot
                error_screenshot = f"{MEDIA_DIR}/login_failed_{ts}.png"
                await page.screenshot(path=error_screenshot, full_page=True)
                print(f"⚠ Login failed screenshot saved: {error_screenshot}")
            
            return logged_in, final_url
            
        except Exception as e:
            print(f"Error during login test: {e}")
            # Take error screenshot
            try:
                error_screenshot = f"{MEDIA_DIR}/login_error_{ts}.png"
                await page.screenshot(path=error_screenshot, full_page=True)
                print(f"Error screenshot saved: {error_screenshot}")
            except:
                pass
            return False, str(e)
        finally:
            await browser.close()

if __name__ == "__main__":
    success, url = asyncio.run(test_improved_login())
    print(f"\nTest result: {'PASS' if success else 'FAIL'} - URL: {url}")
