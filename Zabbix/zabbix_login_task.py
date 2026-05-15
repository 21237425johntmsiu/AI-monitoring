import asyncio
from playwright.async_api import async_playwright
import datetime

async def zabbix_login_and_capture():
    """Task to login to Zabbix and capture screenshots"""
    
    # Configuration - change these for actual login
    ZABBIX_URL = "https://zabbix001.sscp.mtr.com.hk/index.php"
    
    # Login Credentials
    USERNAME = "aliops4"
    PASSWORD = "Z@bbix001"
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)  # Headless mode for server environment
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={'width': 1920, 'height': 1080}
        )
        page = await context.new_page()
        
        try:
            print("="*60)
            print("Zabbix Login & Screenshot Capture Task")
            print("="*60)
            
            # Navigate to login page
            print("\n[Step 1] Navigating to Zabbix login page...")
            await page.goto(ZABBIX_URL, wait_until='domcontentloaded', timeout=60000)
            await page.wait_for_load_state('networkidle')
            await asyncio.sleep(3)
            
            # Take initial screenshot of login page
            timestamp1 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            screenshot1_path = f"/app/working/workspaces/QwenPaw_QA_Agent_0.2/media/zabbix_login_page_{timestamp1}.png"
            await page.screenshot(path=screenshot1_path, full_page=True)
            print(f"[Step 2] Saved login page screenshot: {screenshot1_path}")
            
            # Fill in login credentials
            print("\n[Step 3] Filling in login credentials...")
            
            # Find and fill username field
            username_input = await page.wait_for_selector('input[type="text"], input[name="name"]', timeout=5000)
            await username_input.fill(USERNAME)
            print(f"   ✓ Username entered: {USERNAME}")
            
            # Find and fill password field
            password_input = await page.wait_for_selector('input[type="password"], input[name="password"]', timeout=5000)
            await password_input.fill(PASSWORD)
            print(f"   ✓ Password entered: ******")
            
            # Click login button
            login_button = await page.wait_for_selector('button[type="submit"], button#enter', timeout=5000)
            await login_button.click()
            print("   ✓ Login button clicked")
            
            # Wait for navigation after login
            print("\n[Step 4] Waiting for page to load after login...")
            try:
                await page.wait_for_load_state('networkidle', timeout=15000)
                await asyncio.sleep(3)
            except:
                await asyncio.sleep(5)
            
            # Check if login was successful
            current_url = page.url
            
            # Take post-login screenshot
            timestamp2 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            screenshot2_path = f"/app/working/workspaces/QwenPaw_QA_Agent_0.2/media/zabbix_after_login_{timestamp2}.png"
            
            if "login" not in current_url.lower() and "signin" not in current_url.lower():
                print(f"\n✓ SUCCESS: Logged in successfully!")
                print(f"   Current URL: {current_url}")
                print(f"[Step 5] Saving Zabbix dashboard screenshot: {screenshot2_path}")
                await page.screenshot(path=screenshot2_path, full_page=True)
                
                # Try to capture a second screenshot showing loaded content
                await asyncio.sleep(3)
                timestamp3 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                screenshot3_path = f"/app/working/workspaces/QwenPaw_QA_Agent_0.2/media/zabbix_dashboard_loaded_{timestamp3}.png"
                await page.screenshot(path=screenshot3_path, full_page=True)
                print(f"✓ Saved additional dashboard view: {screenshot3_path}")
            else:
                print(f"\n✗ Login may have failed - still on authentication page")
                print(f"   Current URL: {current_url}")
                print(f"[Step 5] Saving error state screenshot: {screenshot2_path}")
                await page.screenshot(path=screenshot2_path, full_page=True)
            
            print("\n" + "="*60)
            print("Task Complete! Screenshots saved in media/ directory")
            print("="*60)
            
            # Keep browser open briefly for review
            await asyncio.sleep(5)
            
        except Exception as e:
            print(f"\nError occurred: {e}")
            # Still try to save error screenshot
            try:
                timestamp_error = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                await page.screenshot(path=f"/app/working/workspaces/QwenPaw_QA_Agent_0.2/media/zabbix_error_{timestamp_error}.png", full_page=True)
            except:
                pass
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(zabbix_login_and_capture())
