#!/usr/bin/env python3
"""
Test different credential combinations
"""

import asyncio
from playwright.async_api import async_playwright
import datetime
from pathlib import Path

# Configuration
ZABBIX_LOGIN = "https://zabbix001.sscp.mtr.com.hk/index.php"
MEDIA_DIR = Path(__file__).parent / "media"
MEDIA_DIR.mkdir(exist_ok=True)

async def test_credentials(username, password, test_name):
    """Test a specific username/password combination"""
    print(f"\n--- Testing {test_name}: {username} / {password} ---")
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={'width': 1920, 'height': 1080}
        )
        page = await context.new_page()
        
        try:
            print(f"  Navigating to {ZABBIX_LOGIN}...")
            await page.goto(ZABBIX_LOGIN, wait_until='networkidle', timeout=120000)
            
            # Wait for page to render
            await asyncio.sleep(3)
            
            # Fill credentials
            username_input = await page.query_selector('input[name="name"]')
            if username_input:
                await username_input.fill(username)
                print(f"    ✓ Filled username: {username}")
            else:
                print(f"    ✗ Username field not found!")
                return False
            
            password_input = await page.query_selector('input[name="password"]')
            if password_input:
                await password_input.fill(password)
                print(f"    ✓ Filled password")
            else:
                print(f"    ✗ Password field not found!")
                return False
            
            # Find and click login button
            login_button = await page.query_selector('button#enter')
            if login_button:
                await login_button.click()
                print(f"    Clicked login button")
            else:
                print(f"    ✗ Login button not found!")
                return False
            
            # Wait to see what happens
            await asyncio.sleep(8)
            
            # Check final state
            final_url = page.url
            final_title = await page.title()
            
            # Check for error messages
            error_found = False
            all_elements = await page.query_selector_all('*')
            for elem in all_elements:
                try:
                    text = await elem.inner_text()
                    if text and ('error' in text.lower() or 'invalid' in text.lower() or 
                               'incorrect' in text.lower() or 'failed' in text.lower() or 
                               '404' in text.lower() or ('statuscode' in text.lower() and '404' in text.lower())):
                        error_found = True
                        print(f"    ❌ Error detected in page content: '{text.strip()[:100]}...'")
                        break
                except:
                    pass
            
            success = ("login" not in final_url.lower() and not error_found)
            print(f"    Final URL: {final_url}")
            print(f"    Success: {success}")
            
            # Take screenshot
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            suffix = "success" if success else "failed"
            await page.screenshot(path=f"{MEDIA_DIR}/credentials_test_{test_name}_{suffix}_{ts}.png", full_page=True)
            
            return success
            
        except Exception as e:
            print(f"    Error during test: {e}")
            return False
        finally:
            await browser.close()

async def main():
    """Test different credential combinations"""
    print("Testing different credential combinations...")
    
    # Common default Zabbix credentials
    test_credentials_list = [
        ("aliops4", "Z@bbix001", "original"),
        ("Admin", "zabbix", "default_admin"),
        ("admin", "admin", "admin_admin"),
        ("guest", "", "guest_empty"),
        ("aliops4", "", "aliops4_empty_password"),
        ("", "Z@bbix001", "empty_username"),
    ]
    
    results = {}
    
    for username, password, test_name in test_credentials_list:
        success = await test_credentials(username, password, test_name)
        results[test_name] = success
    
    print("\n" + "="*50)
    print("RESULTS SUMMARY:")
    print("="*50)
    for test_name, success in results.items():
        status = "✓ PASS" if success else "✗ FAIL"
        print(f"{status:8} - {test_name}")
    
    successful_tests = [name for name, success in results.items() if success]
    if successful_tests:
        print(f"\nSuccessful credentials found: {successful_tests}")
    else:
        print("\nNo successful credentials found from the tested combinations.")

if __name__ == "__main__":
    asyncio.run(main())
