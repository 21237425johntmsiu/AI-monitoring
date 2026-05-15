import asyncio
from playwright.async_api import async_playwright
import datetime
import json

async def get_auth_tokens():
    """Capture and save authentication tokens from Zabbix login"""
    
    USERNAME = "aliops4"
    PASSWORD = "Z@bbix001"
    ZABBIX_URL = "https://zabbix001.sscp.mtr.com.hk/index.php"
    
    # Initialize storage
    auth_data = {
        "timestamp": "",
        "cookies": [],
        "headers": {},
        "session_info": {}
    }
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={'width': 1920, 'height': 1080}
        )
        page = await context.new_page()
        
        try:
            print("="*60)
            print("CAPTURING AUTH TOKENS FROM ZABBIX LOGIN")
            print("="*60)
            
            # Navigate and wait
            print("\n[1] Navigating to Zabbix...")
            await page.goto(ZABBIX_URL, wait_until='networkidle', timeout=120000)
            print("[2] Waiting for page rendering (10s)...")
            await asyncio.sleep(10)
            
            # Take before screenshot
            ts_before = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(path=f"/app/working/workspaces/QwenPaw_QA_Agent_0.2/media/before_login_{ts_before}.png", full_page=True)
            print(f"✓ Snapshot: before_login_{ts_before}.png")
            
            # Fill and submit login form
            print("\n[3] Submitting credentials...")
            inputs = await page.query_selector_all('input')
            buttons = await page.query_selector_all('button:not([disabled])')
            
            if len(inputs) >= 2:
                await inputs[0].fill(USERNAME)
                await inputs[1].fill(PASSWORD)
                
                if buttons:
                    await buttons[0].click()
                    print("✓ Login submitted!")
            
            # Wait for session establishment
            print("[4] Waiting for session initialization (20s)...")
            await asyncio.sleep(20)
            
            # Capture current state
            ts_after = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(path=f"/app/working/workspaces/QwenPaw_QA_Agent_0.2/media/after_login_{ts_after}.png", full_page=True)
            print(f"✓ Snapshot: after_login_{ts_after}.png")
            
            # Get cookies
            print("\n[5] Extracting cookies...")
            cookies = await context.cookies()
            auth_data["cookies"] = [
                {
                    "name": c["name"],
                    "value": c["value"],
                    "domain": c.get("domain", ""),
                    "path": c.get("path", "/"),
                    "expires": c.get("expires", 0),
                    "secure": c.get("secure", False),
                    "httpOnly": c.get("httpOnly", False),
                    "sameSite": c.get("sameSite", "Lax")
                }
                for c in cookies
            ]
            print(f"   Found {len(cookies)} cookie(s)")
            
            # Log detailed cookie info
            for i, cookie in enumerate(auth_data["cookies"]):
                print(f"   [{i+1}] {cookie['name']}: {'*' * min(len(cookie['value']), 20)}...")
            
            # Check local/session storage
            print("\n[6] Checking localStorage/sessionStorage...")
            storage = await page.evaluate('''() => {
                return {
                    localStorage: Object.keys(localStorage).length > 0 ? 
                        Array.from(document.querySelectorAll('[data-key]')).reduce((acc, el) => {
                            acc[el.dataset.key] = localStorage.getItem(el.dataset.key);
                            return acc;
                        }, {}) : null,
                    sessionStorage: Object.keys(sessionStorage).length > 0 ?
                        Array.from(document.querySelectorAll('[data-skey]')).reduce((acc, el) => {
                            acc[el.dataset.skey] = sessionStorage.getItem(el.dataset.skey);
                            return acc;
                        }, {}) : null,
                    rawLocalStorage: JSON.stringify(localStorage),
                    rawSessionStorage: JSON.stringify(sessionStorage)
                };
            }''')
            
            # Try simpler approach for storage
            raw_storage = await page.evaluate('''() => {
                const ls = {};
                const ss = {};
                for(let i=0; i<localStorage.length; i++) {
                    const key = localStorage.key(i);
                    if(key && !key.includes('zbx')) {
                        ls[key] = localStorage.getItem(key);
                    }
                }
                for(let i=0; i<sessionStorage.length; i++) {
                    const key = sessionStorage.key(i);
                    if(key && !key.includes('zbx')) {
                        ss[key] = sessionStorage.getItem(key);
                    }
                }
                return {local: ls, session: ss};
            }''')
            
            auth_data["storage"] = raw_storage
            
            # Capture headers from main request
            page.on('response', lambda r: auth_data.setdefault('request_headers', {}).update({
                r.url: {'status': r.status, 'headers': dict(r.headers())}
            }))
            
            # Save all data
            auth_data["timestamp"] = datetime.datetime.now().isoformat()
            auth_data["session_id"] = str(datetime.datetime.now().timestamp())
            auth_data["url_at_capture"] = page.url
            
            output_file = "/app/working/workspaces/QwenPaw_QA_Agent_0.2/zabbix_auth_cookies.json"
            with open(output_file, 'w') as f:
                json.dump(auth_data, f, indent=2)
            
            print(f"\n{'='*60}")
            print(f"AUTH TOKENS SAVED TO: {output_file}")
            print(f"{'='*60}")
            
            # Show what was captured
            print(f"\nCookies: {len(auth_data['cookies'])}")
            if auth_data.get('storage'):
                if auth_data['storage'].get('local'):
                    print(f"localStorage keys: {list(auth_data['storage']['local'].keys())}")
                if auth_data['storage'].get('session'):
                    print(f"sessionStorage keys: {list(auth_data['storage']['session'].keys())}")
            
            print("\nNext steps:")
            print("  1. Review zabbix_auth_cookies.json")
            print("  2. Use the cookies/tokens for authenticated requests")
            print("  3. Or restore cookies via: context.add_cookies(auth_data['cookies'])")
            
            # Test making a request with saved cookies
            print("\n[7] Testing API access with captured session...")
            try:
                response = await page.request.get(
                    "https://zabbix001.sscp.mtr.com.hk/api_jsonrpc.php",
                    timeout=10000
                )
                print(f"Status: {response.status}")
                body = await response.text()
                print(f"Response preview: {body[:200]}...")
            except Exception as e:
                print(f"API test failed (expected if endpoint doesn't exist): {e}")
            
        except Exception as e:
            print(f"\n❌ Error: {e}")
            import traceback
            traceback.print_exc()
        finally:
            await browser.close()
    
    return auth_data

if __name__ == "__main__":
    tokens = asyncio.run(get_auth_tokens())
    print("\nToken capture complete!")
