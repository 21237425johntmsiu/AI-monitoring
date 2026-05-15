#!/usr/bin/env python3
"""
Fixed login handler for Zabbix authentication
"""

import asyncio
from playwright.async_api import async_playwright
import json
import datetime
from pathlib import Path

# Configuration
ZABBIX_LOGIN = "https://zabbix001.sscp.mtr.com.hk/index.php"
ZABBIX_HOST = "https://zabbix001.sscp.mtr.com.hk"
USERNAME = "aliops4"
PASSWORD = "Z@bbix001"
TOKEN_FILE = Path(__file__).parent / "zabbix_auth_cookies.json"
MEDIA_DIR = Path(__file__).parent / "media"
MEDIA_DIR.mkdir(exist_ok=True)

async def login_and_capture_tokens_fixed():
    """Fixed login function that handles the redirect issue properly"""
    print("Attempting Zabbix login with fixed redirect handling...")
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={'width': 1920, 'height': 1080}
        )
        page = await context.new_page()
        
        # Track navigation to catch the redirect pattern
        navigation_history = []
        
        def track_navigation(response):
            nav_entry = {
                'url': response.url,
                'status': response.status,
                'timestamp': datetime.datetime.now().isoformat()
            }
            navigation_history.append(nav_entry)
            print(f"  Navigation: {response.status} -> {response.url}")
        
        page.on("response", track_navigation)
        
        try:
            print(f"[1/5] Navigating to {ZABBIX_LOGIN}...")
            await page.goto(ZABBIX_LOGIN, wait_until='networkidle', timeout=120000)
            
            # Wait for page to render
            print("[2/5] Waiting for page to render...")
            await asyncio.sleep(5)
            
            # Take initial screenshot
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(path=f"{MEDIA_DIR}/login_start_{ts}.png", full_page=True)
            
            print("[3/5] Filling credentials...")
            # Use the correct selectors we identified
            username_input = await page.wait_for_selector('input[name="name"]', timeout=10000)
            await username_input.fill(USERNAME)
            print(f"  ✓ Username filled: {USERNAME}")
            
            password_input = await page.wait_for_selector('input[name="password"]', timeout=10000)
            await password_input.fill(PASSWORD)
            print(f"  ✓ Password filled")
            
            # Find and click the login button
            login_button = await page.wait_for_selector('button#enter', timeout=10000)
            print("[4/5] Clicking login button...")
            await login_button.click()
            
            # The critical part: Wait and monitor for successful authentication
            print("[5/5] Waiting for authentication completion...")
            
            # Wait longer than before to allow for any delayed redirects
            max_wait_time = 20  # seconds
            success_detected = False
            
            for i in range(max_wait_time):
                await asyncio.sleep(1)
                
                current_url = page.url
                current_title = await page.title()
                
                print(f"  Check {i+1}/{max_wait_time}: URL={current_url}, Title='{current_title}'")
                
                # Check for successful authentication indicators
                # If we're no longer on the login page, or if we're on the main Zabbix page
                if (ZABBIX_HOST in current_url and 
                    "login" not in current_url.lower() and 
                    "auth" not in current_url.lower()):
                    success_detected = True
                    print(f"  ✓ Success detected! New URL: {current_url}")
                    break
                
                # Also check if we've moved beyond the problematic redirect
                if current_url != ZABBIX_LOGIN and not current_url.endswith("/index.php"):
                    # Check if it's a valid Zabbix page (not an error page)
                    page_content = await page.content()
                    if any(indicator in page_content.lower() for indicator in ['zabbix', 'dashboard', 'monitoring', 'overview']):
                        success_detected = True
                        print(f"  ✓ Success detected! Moved to Zabbix main page: {current_url}")
                        break
            
            # Final state evaluation
            final_url = page.url
            final_title = await page.title()
            
            print(f"\nFinal state:")
            print(f"  URL: {final_url}")
            print(f"  Title: '{final_title}'")
            print(f"  Success detected: {success_detected}")
            
            # Check for error content in page
            page_content = await page.content()
            has_error = any(error_indicator in page_content.lower() for error_indicator in 
                          ['404', 'not found', 'error', 'statuscode'])
            
            # Determine if login was actually successful
            logged_in = (success_detected and not has_error and 
                        "login" not in final_url.lower() and 
                        ZABBIX_HOST in final_url and
                        not final_url.endswith("/index.php"))
            
            print(f"  Actual login status: {'SUCCESS' if logged_in else 'FAILED'}")
            
            if logged_in:
                # Capture authentication tokens
                print("  Capturing authentication tokens...")
                cookies = await context.cookies()
                
                token_data = {
                    "timestamp": datetime.datetime.now().isoformat(),
                    "cookies": cookies,
                    "headers": {"User-Agent": await page.evaluate("() => navigator.userAgent")},
                    "session_info": {"url": final_url, "title": final_title},
                    "storage": await context.storage_state(),
                    "session_id": str(datetime.datetime.now().timestamp()),
                    "url_at_capture": final_url,
                    "navigation_history": navigation_history
                }
                
                # Save tokens
                with open(TOKEN_FILE, 'w') as f:
                    json.dump(token_data, f, indent=2)
                
                print(f"  ✓ Tokens saved to {TOKEN_FILE}")
                
                # Take success screenshot
                await page.screenshot(path=f"{MEDIA_DIR}/login_success_{ts}.png", full_page=True)
                
                return True, final_url
            else:
                # Login failed - capture error information
                print("  Login failed - capturing error information...")
                
                # Check for specific error messages
                error_selectors = ['.euiCallOut', '[role="alert"]', '.error', '*']
                for selector in error_selectors:
                    elements = await page.query_selector_all(selector)
                    for elem in elements:
                        try:
                            text = await elem.inner_text()
                            if text and any(err_word in text.lower() for err_word in 
                                          ['error', 'invalid', 'incorrect', 'failed', '404', 'not found']):
                                print(f"  Found error message: '{text.strip()[:200]}...'")
                        except:
                            continue
                
                # Take failure screenshot
                await page.screenshot(path=f"{MEDIA_DIR}/login_failed_{ts}.png", full_page=True)
                
                print(f"  Navigation history:")
                for nav in navigation_history[-5:]:  # Last 5 navigations
                    print(f"    {nav['status']} -> {nav['url']}")
                
                return False, final_url
                
        except Exception as e:
            print(f"  Error during login: {e}")
            import traceback
            traceback.print_exc()
            return False, str(e)
        finally:
            await browser.close()

async def main():
    success, url = await login_and_capture_tokens_fixed()
    print(f"\nLogin result: {'SUCCESS' if success else 'FAILED'}")
    print(f"Final URL: {url}")

if __name__ == "__main__":
    asyncio.run(main())
