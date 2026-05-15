import asyncio
from playwright.async_api import async_playwright
import datetime

async def zabbix_full_login():
    """Complete Zabbix login with credentials and screenshots"""
    
    USERNAME = "aliops4"
    PASSWORD = "Z@bbix001"
    ZABBIX_URL = "https://zabbix001.sscp.mtr.com.hk/index.php"
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={'width': 1920, 'height': 1080}
        )
        page = await context.new_page()
        
        try:
            print("="*60)
            print("ZABBIX LOGIN - Full Automation")
            print("="*60)
            
            # Step 1: Navigate and wait for full render
            print("\n[Step 1] Navigating to Zabbix login...")
            await page.goto(ZABBIX_URL, wait_until='networkidle', timeout=120000)
            print("[Step 2] Waiting 10 seconds for page rendering...")
            await asyncio.sleep(10)
            
            # Take initial screenshot
            ts1 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(
                path=f"/root/agent/Zabbix/media/snap_01_login_form_{ts1}.png",
                full_page=True
            )
            print(f"   ✓ Snapshot saved: snap_01_login_form_{ts1}.png")
            
            # Check page elements
            title = await page.title()
            print(f"   Page title: '{title}'")
            
            # Find input fields
            text_inputs = await page.query_selector_all('input[type="text"]')
            password_inputs = await page.query_selector_all('input[type="password"]')
            buttons = await page.query_selector_all('button:not([disabled])')
            
            print(f"\n[Step 3] Found:")
            print(f"   - Text inputs: {len(text_inputs)}")
            print(f"   - Password inputs: {len(password_inputs)}")
            print(f"   - Buttons: {len(buttons)}")
            
            # Fill credentials
            if text_inputs:
                await text_inputs[0].fill(USERNAME)
                print(f"\n✓ Username filled: {USERNAME}")
                
            if password_inputs:
                await password_inputs[0].fill(PASSWORD)
                print(f"✓ Password filled: ******")
                
            # Click login button
            if buttons:
                await buttons[0].click()
                print("✓ Login button clicked!")
            
            # Wait longer for redirect
            print("\n[Step 4] Waiting 20 seconds for authentication/response...")
            await asyncio.sleep(20)
            
            # Capture current state
            ts2 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(
                path=f"/root/agent/Zabbix/media/snap_02_after_login_{ts2}.png",
                full_page=True
            )
            print(f"✓ Snapshot saved: snap_02_after_login_{ts2}.png")
            
            # Check final URL
            final_url = page.url
            print(f"\nFinal URL: {final_url}")
            
            # If we're NOT on login page anymore, it means we got through!
            if "login" not in final_url.lower() or "signin" not in final_url.lower():
                print("\n🎉 SUCCESS! You should be logged in now!")
                print(f"   Current location: {final_url}")
                
                # Wait more and capture dashboard
                print("\n[Step 5] Additional wait for dashboard loading...")
                await asyncio.sleep(10)
                
                ts3 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                await page.screenshot(
                    path=f"/root/agent/Zabbix/media/snap_03_dashboard_{ts3}.png",
                    full_page=True
                )
                print(f"✓ Dashboard snapshot: snap_03_dashboard_{ts3}.png")
            else:
                print("\n⚠ Still on login/authentication page")
                print("   The server may require additional configuration.")
            
            print("\n" + "="*60)
            print("COMPLETE SCREENSHOT SUMMARY:")
            print("="*60)
            print("Files saved to /media/:")
            print("  1. snap_01_login_form_*.png    - Before login")
            print("  2. snap_02_after_login_*.png   - After login attempt")
            print("  3. snap_03_dashboard_*.png     - Dashboard view (if successful)")
            print("="*60)
            
        except Exception as e:
            print(f"\n❌ Error: {e}")
            # Save error screenshot
            await page.screenshot(
                path="/root/agent/Zabbix/media/error_screenshot.png",
                full_page=True
            )
            print("Saved error screenshot: error_screenshot.png")
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(zabbix_full_login())
