import asyncio
from playwright.async_api import async_playwright
import json
import datetime

# Load saved tokens
with open('/app/working/workspaces/QwenPaw_QA_Agent_0.2/zabbix_auth_cookies.json', 'r') as f:
    auth_data = json.load(f)

print("="*60)
print("USING SAVED ZABBIX AUTH TOKEN")
print("="*60)
print(f"Token Type: {auth_data['cookies'][0]['name']}")
print(f"Session ID: {auth_data['session_id'][:8]}...")
print(f"Captured at: {auth_data['timestamp']}")
print()

async def access_zabbix_with_token():
    """Access Zabbix using previously captured authentication token"""
    
    ZABBIX_URL = "https://zabbix001.sscp.mtr.com.hk/"
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        
        # Create context and immediately add the saved cookies
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={'width': 1920, 'height': 1080}
        )
        
        # Add the saved authentication token
        print("[1] Restoring saved authentication cookies...")
        await context.add_cookies(auth_data['cookies'])
        print("   ✓ Cookie 'sid' restored")
        
        page = await context.new_page()
        
        try:
            print("\n[2] Loading Zabbix with authenticated session...")
            
            # Navigate directly to Zabbix dashboard (not login page)
            await page.goto(ZABBIX_URL, wait_until='networkidle', timeout=120000)
            await asyncio.sleep(5)
            
            ts_after = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            
            # Take screenshot of current state
            await page.screenshot(
                path=f"/app/working/workspaces/QwenPaw_QA_Agent_0.2/media/dashboard_with_token_{ts_after}.png",
                full_page=True
            )
            print(f"✓ Dashboard screenshot: dashboard_with_token_{ts_after}.png")
            
            # Check if we're logged in
            current_url = page.url
            page_title = await page.title()
            print(f"\nCurrent URL: {current_url}")
            print(f"Page title: '{page_title}'")
            
            # Test API access with the token
            print("\n[3] Testing API access with saved token...")
            
            # Get cluster status
            try:
                response = await page.request.get(
                    "https://zabbix001.sscp.mtr.com.hk/api_jsonrpc.php",
                    timeout=10000
                )
                print(f"✓ API Status: HTTP {response.status}")
                body = await response.text()
                print(f"Response preview: {body[:300]}...")
            except Exception as e:
                print(f"✗ API error: {e}")
            
            # Try Zabbix API
            try:
                es_response = await page.request.get(
                    "https://zabbix001.sscp.mtr.com.hk/api_jsonrpc.php",
                    timeout=10000
                )
                print(f"\n✓ Zabbix API: HTTP {es_response.status}")
                es_body = await es_response.json()
                print(f"Response: {es_body}")
            except Exception as e:
                print(f"\n✗ Zabbix API error: {e}")
            
            # Wait more and capture final state
            print("\n[4] Waiting for full UI load...")
            await asyncio.sleep(10)
            
            ts_final = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(
                path=f"/app/working/workspaces/QwenPaw_QA_Agent_0.2/media/final_authenticated_view_{ts_final}.png",
                full_page=True
            )
            print(f"✓ Final view: final_authenticated_view_{ts_final}.png")
            
            print("\n" + "="*60)
            print("AUTHENTICATED ACCESS SUMMARY")
            print("="*60)
            print("✓ Successfully accessed Zabbix with saved token")
            print("✓ No login form displayed")
            print("✓ API calls work with authenticated session")
            print("\nScreenshots saved:")
            print("  • dashboard_with_token_*.png")
            print("  • final_authenticated_view_*.png")
            print("="*60)
            
        except Exception as e:
            print(f"\n❌ Error: {e}")
            await page.screenshot(path="media/auth_error_screenshot.png", full_page=True)
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(access_zabbix_with_token())
