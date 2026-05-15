#!/usr/bin/env python3
"""
Detailed debug script to see what happens after login attempt
"""

import asyncio
from playwright.async_api import async_playwright
import datetime
from pathlib import Path

# Configuration
ZABBIX_LOGIN = "https://zabbix001.sscp.mtr.com.hk/index.php"
USERNAME = "aliops4"
PASSWORD = "Z@bbix001"
MEDIA_DIR = Path(__file__).parent / "media"
MEDIA_DIR.mkdir(exist_ok=True)

async def debug_post_login_behavior():
    """Debug what happens after login attempt"""
    print("Debugging post-login behavior...")
    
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
            
            # Take initial screenshot
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(path=f"{MEDIA_DIR}/before_login_{ts}.png", full_page=True)
            print(f"Before login screenshot saved")
            
            # Fill credentials using the correct selectors
            print("Filling credentials...")
            username_input = await page.wait_for_selector('input[name="name"]', timeout=10000)
            await username_input.fill(USERNAME)
            print(f"  Username filled: {USERNAME}")
            
            password_input = await page.wait_for_selector('input[name="password"]', timeout=10000)
            await password_input.fill(PASSWORD)
            print(f"  Password filled")
            
            # Before clicking, let's check if the form has an action attribute
            form = await page.query_selector('form')
            if form:
                action_attr = await form.get_attribute('action')
                method_attr = await form.get_attribute('method')
                print(f"Form action: {action_attr}, method: {method_attr}")
            
            # Take screenshot before click
            await page.screenshot(path=f"{MEDIA_DIR}/before_click_{ts}.png", full_page=True)
            print("Before click screenshot saved")
            
            # Click the login button
            login_button = await page.wait_for_selector('button#enter', timeout=10000)
            print("Clicking login button...")
            
            # Add event listeners to capture network activity
            response_promises = []
            
            def handle_response(response):
                if response.status != 200:
                    print(f"Non-200 response: {response.status} {response.url}")
                response_promises.append(response)
            
            page.on("response", handle_response)
            
            # Click the button
            await login_button.click()
            
            # Wait for a bit and take screenshots at intervals
            for i in range(5):
                await asyncio.sleep(3)
                await page.screenshot(path=f"{MEDIA_DIR}/post_click_{ts}_{i}.png", full_page=True)
                print(f"Post-click screenshot {i+1} saved")
                
                # Check URL and title after each interval
                current_url = page.url
                current_title = await page.title()
                print(f"  Interval {i+1}: URL={current_url}, Title='{current_title}'")
                
                # Check if we've navigated away from login page
                if "login" not in current_url.lower():
                    print("  ✓ Successfully navigated away from login page!")
                    break
            
            # Final check
            final_url = page.url
            final_title = await page.title()
            print(f"\nFinal state:")
            print(f"  URL: {final_url}")
            print(f"  Title: '{final_title}'")
            
            # Check for any error messages on the page
            error_selectors = ['div.error', 'span.error', 'p.error', '.euiCallOut', '[role="alert"]']
            for selector in error_selectors:
                error_elements = await page.query_selector_all(selector)
                for elem in error_elements:
                    error_text = await elem.inner_text()
                    if error_text.strip():
                        print(f"  Found error message: '{error_text.strip()}'")
            
            # Check page content for authentication failure indicators
            page_content = await page.content()
            auth_failure_indicators = ['invalid', 'error', 'failed', 'incorrect', 'authenticate', 'authentication', 'denied', 'forbidden']
            for indicator in auth_failure_indicators:
                if indicator.lower() in page_content.lower():
                    print(f"  Found potential failure indicator: '{indicator}'")
                    break
            
            # Check network responses
            print(f"\nCaptured {len(response_promises)} responses")
            for response in response_promises[-5:]:  # Last 5 responses
                print(f"  Response: {response.status} {response.url}")
            
        except Exception as e:
            print(f"Error during debugging: {e}")
            import traceback
            traceback.print_exc()
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(debug_post_login_behavior())
