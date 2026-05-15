import asyncio
from playwright.async_api import async_playwright
import json
import datetime

async def debug_network_calls():
    """Debug network calls during login"""
    
    USERNAME = "aliops4"
    PASSWORD = "Z@bbix001"
    ZABBIX_URL = "https://zabbix001.sscp.mtr.com.hk/index.php"
    
    # Store all network requests
    requests_log = []
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={'width': 1920, 'height': 1080}
        )
        
        page = await context.new_page()
        
        # Intercept all network requests
        async def handle_request(request):
            requests_log.append({
                'method': request.method,
                'url': request.url,
                'headers': dict(request.headers),
                'post_data': request.post_data
            })
            await request.continue_()
        
        page.on('request', handle_request)
        page.on('response', lambda r: requests_log.append({
            'type': 'response',
            'status': r.status,
            'url': r.url,
            'body': None
        }))
        
        try:
            print("Starting login attempt with network debugging...")
            
            # Navigate
            await page.goto(ZABBIX_URL, wait_until='domcontentloaded')
            await asyncio.sleep(3)
            
            # Fill credentials (if elements exist)
            text_inputs = await page.query_selector_all('input[type="text"]')
            password_inputs = await page.query_selector_all('input[type="password"]')
            buttons = await page.query_selector_all('button')
            
            if text_inputs:
                await text_inputs[0].fill(USERNAME)
            if password_inputs:
                await password_inputs[0].fill(PASSWORD)
            if buttons:
                await buttons[0].click()
            
            # Wait for any network activity
            await asyncio.sleep(5)
            
            # Log results
            print(f"\n{'='*60}")
            print("NETWORK REQUESTS LOGGED")
            print(f"{'='*60}")
            
            api_requests = [r for r in requests_log if 'request' in r]
            print(f"\nTotal requests captured: {len(api_requests)}")
            
            for i, req in enumerate(api_requests[-10:], 1):  # Last 10 requests
                post_info = f", data={req.get('post_data', '')[:50]}" if req.get('post_data') else ""
                print(f"{i}. {req['method']} {req['url']}{post_info}")
            
            # Save detailed log
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            log_file = f"/app/working/workspaces/QwenPaw_QA_Agent_0.2/media/network_log_{timestamp}.json"
            with open(log_file, 'w') as f:
                json.dump(requests_log, f, indent=2)
            print(f"\n✓ Full network log saved to: {log_file}")
            
            # Final screenshot
            await page.screenshot(path=f"/app/working/workspaces/QwenPaw_QA_Agent_0.2/media/debug_screenshot_{timestamp}.png", full_page=True)
            
        except Exception as e:
            print(f"Error: {e}")
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(debug_network_calls())
