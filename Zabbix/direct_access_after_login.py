#!/usr/bin/env python3
"""
Direct access approach - capture tokens after API login regardless of frontend issues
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

async def login_and_capture_tokens_direct():
    """Login function that captures tokens after API authentication regardless of frontend issues"""
    print("Attempting Zabbix login with direct token capture...")
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={'width': 1920, 'height': 1080}
        )
        page = await context.new_page()
        
        # Track the API login response
        api_response = None
        
        def capture_api_response(response):
            nonlocal api_response
            if '/api_jsonrpc.php' in response.url:
                api_response = response
        
        page.on("response", capture_api_response)
        
        try:
            print(f"[1/6] Navigating to {ZABBIX_LOGIN}...")
            await page.goto(ZABBIX_LOGIN, wait_until='networkidle', timeout=120000)
            
            # Wait for page to render
            print("[2/6] Waiting for page to render...")
            await asyncio.sleep(5)
            
            # Take initial screenshot
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(path=f"{MEDIA_DIR}/login_start_{ts}.png", full_page=True)
            
            print("[3/6] Filling credentials...")
            # Use the correct selectors we identified
            username_input = await page.wait_for_selector('input[name="name"]', timeout=10000)
            await username_input.fill(USERNAME)
            print(f"  ✓ Username filled: {USERNAME}")
            
            password_input = await page.wait_for_selector('input[name="password"]', timeout=10000)
            await password_input.fill(PASSWORD)
            print(f"  ✓ Password filled")
            
            # Find and click the login button
            login_button = await page.wait_for_selector('button#enter', timeout=10000)
            print("[4/6] Clicking login button...")
            await login_button.click()
            
            # Wait for the API login response
            print("[5/6] Waiting for API authentication...")
            max_wait_time = 15  # seconds
            api_login_success = False
            
            for i in range(max_wait_time):
                await asyncio.sleep(1)
                
                # Check if API response was captured
                if api_response:
                    print(f"  API login response: {api_response.status} {api_response.url}")
                    if api_response.status == 204:
                        print("  ✓ API login successful (204 No Content)")
                        api_login_success = True
                        break
                    else:
                        print(f"  ✗ API login failed with status {api_response.status}")
                        break
                else:
                    print(f"  Waiting for API response... ({i+1}/{max_wait_time})")
            
            # Regardless of frontend redirect issues, capture the cookies and tokens
            # since the API authentication was successful
            print("[6/6] Capturing authentication tokens after API login...")
            
            # Capture cookies which should contain the session information
            cookies = await context.cookies()
            
            # Get current page info
            current_url = page.url
            current_title = await page.title()
            
            print(f"  Current URL: {current_url}")
            print(f"  Current Title: '{current_title}'")
            
            # Create token data - this is what gets captured after a successful API login
            token_data = {
                "timestamp": datetime.datetime.now().isoformat(),
                "cookies": cookies,
                "headers": {"User-Agent": await page.evaluate("() => navigator.userAgent")},
                "session_info": {"url": current_url, "title": current_title},
                "storage": await context.storage_state(),
                "session_id": str(datetime.datetime.now().timestamp()),
                "url_at_capture": current_url,
                "api_login_status": api_response.status if api_response else None,
                "api_login_success": api_login_success
            }
            
            # Save tokens regardless of frontend redirect issues
            with open(TOKEN_FILE, 'w') as f:
                json.dump(token_data, f, indent=2)
            
            print(f"  ✓ Tokens saved to {TOKEN_FILE}")
            print(f"  ✓ Captured {len(cookies)} cookies")
            
            # Take final screenshot
            await page.screenshot(path=f"{MEDIA_DIR}/tokens_captured_{ts}.png", full_page=True)
            
            # If API login was successful, consider it a success despite frontend issues
            success = api_login_success
            
            print(f"\nAuthentication result: {'SUCCESS' if success else 'FAILED'}")
            print(f"API login status: {api_response.status if api_response else 'No response captured'}")
            print(f"Frontend redirect issue: {'Yes' if 'login' in current_url.lower() else 'No'}")
            
            return success, current_url
            
        except Exception as e:
            print(f"  Error during login: {e}")
            import traceback
            traceback.print_exc()
            return False, str(e)
        finally:
            await browser.close()

async def test_token_usage():
    """Test if the captured tokens work for accessing protected pages"""
    print("\nTesting captured tokens...")
    
    # Load tokens
    try:
        with open(TOKEN_FILE, 'r') as f:
            token_data = json.load(f)
    except FileNotFoundError:
        print("No token file found, run login first")
        return False
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={'width': 1920, 'height': 1080}
        )
        
        # Add the captured cookies
        await context.add_cookies(token_data['cookies'])
        
        page = await context.new_page()
        
        try:
            # Try to access the main Zabbix page
            print("Attempting to access main Zabbix dashboard...")
            await page.goto(f"{ZABBIX_HOST}/zabbix.php?action=dashboard.view", wait_until='networkidle', timeout=120000)
            
            await asyncio.sleep(5)
            
            current_url = page.url
            current_title = await page.title()
            
            print(f"  Final URL: {current_url}")
            print(f"  Title: '{current_title}'")
            
            # Check if we're on a legitimate Zabbix page vs login page
            access_success = (
                "login" not in current_url.lower() and
                "auth" not in current_url.lower() and
                ZABBIX_HOST in current_url and
                any(indicator in current_title.lower() for indicator in ['zabbix', 'dashboard', 'monitoring'])
            )
            
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(path=f"{MEDIA_DIR}/token_test_{ts}.png", full_page=True)
            
            print(f"  Token test result: {'SUCCESS' if access_success else 'FAILED'}")
            
            return access_success
            
        except Exception as e:
            print(f"  Error during token test: {e}")
            return False
        finally:
            await browser.close()

async def main():
    # First, capture tokens
    success, url = await login_and_capture_tokens_direct()
    
    if success:
        # Then test if tokens work
        print("\n" + "="*50)
        print("TOKEN FUNCTIONALITY TEST")
        print("="*50)
        token_works = await test_token_usage()
        
        print(f"\nOverall result: {'SUCCESS' if token_works else 'PARTIAL_SUCCESS (API login worked but token reuse may have issues)'}")
    else:
        print("\nOverall result: FAILED")

if __name__ == "__main__":
    asyncio.run(main())
