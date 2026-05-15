#!/usr/bin/env python3
"""
Debug authentication flow more thoroughly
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

async def debug_auth_flow():
    """Debug the authentication flow step-by-step"""
    print("Debugging authentication flow...")
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={'width': 1920, 'height': 1080}
        )
        page = await context.new_page()
        
        # Enable request/response interception to see what's happening
        requests_made = []
        responses_received = []
        
        def handle_request(request):
            if 'login' in request.url.lower() or 'auth' in request.url.lower():
                requests_made.append({
                    'url': request.url,
                    'method': request.method,
                    'postData': getattr(request, 'postData', None)
                })
                print(f"REQUEST: {request.method} {request.url}")
        
        def handle_response(response):
            if 'login' in response.url.lower() or 'auth' in response.url.lower():
                responses_received.append({
                    'url': response.url,
                    'status': response.status,
                    'status_text': response.status_text
                })
                print(f"RESPONSE: {response.status} {response.url}")
        
        page.on("request", handle_request)
        page.on("response", handle_response)
        
        try:
            print(f"Navigating to {ZABBIX_LOGIN}...")
            await page.goto(ZABBIX_LOGIN, wait_until='networkidle', timeout=120000)
            
            # Wait for page to render
            await asyncio.sleep(5)
            
            # Take initial screenshot
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(path=f"{MEDIA_DIR}/initial_{ts}.png", full_page=True)
            
            # Check if there's a different login endpoint
            print("\n--- Checking for alternative login mechanisms ---")
            
            # Check for any form action URLs
            forms = await page.query_selector_all('form')
            for i, form in enumerate(forms):
                action = await form.get_attribute('action')
                print(f"  Form {i}: action='{action}'")
            
            # Check for JavaScript login functions
            js_login_functions = await page.evaluate('''
                () => {
                    const results = {};
                    
                    // Check for global login functions
                    if (window.login) results.window_login = typeof window.login;
                    if (window.authenticate) results.window_authenticate = typeof window.authenticate;
                    
                    // Check for onclick handlers on the button
                    const loginBtn = document.querySelector('button#enter');
                    if (loginBtn) {
                        results.button_onclick = loginBtn.onclick ? 'exists' : 'none';
                        results.button_event_listeners = loginBtn.hasAttribute('onclick') ? 'inline' : 'not inline';
                    }
                    
                    // Check for any scripts that might handle login
                    const scripts = Array.from(document.querySelectorAll('script'));
                    const loginRelatedScripts = scripts.filter(s => 
                        (s.textContent || '').toLowerCase().includes('login') || 
                        (s.textContent || '').toLowerCase().includes('auth')
                    ).length;
                    
                    results.login_related_scripts = loginRelatedScripts;
                    
                    return results;
                }
            ''')
            print(f"JS login functions found: {js_login_functions}")
            
            # Fill credentials
            print(f"\nFilling credentials...")
            username_input = await page.wait_for_selector('input[name="name"]', timeout=10000)
            await username_input.fill(USERNAME)
            print(f"  ✓ Username filled: {USERNAME}")
            
            password_input = await page.wait_for_selector('input[name="password"]', timeout=10000)
            await password_input.fill(PASSWORD)
            print(f"  ✓ Password filled")
            
            # Wait a moment for any client-side validation
            await asyncio.sleep(1)
            
            # Check button state before clicking
            login_button = await page.wait_for_selector('button#enter', timeout=10000)
            is_enabled = await login_button.is_enabled()
            is_visible = await login_button.is_visible()
            print(f"  Login button - enabled: {is_enabled}, visible: {is_visible}")
            
            # Take screenshot before click
            await page.screenshot(path=f"{MEDIA_DIR}/before_click_{ts}.png", full_page=True)
            
            # Track navigation events
            navigation_events = []
            
            def handle_navigation(response):
                navigation_events.append({
                    'url': response.url,
                    'status': response.status,
                    'method': response.request.method
                })
                print(f"NAVIGATION: {response.status} {response.request.method} -> {response.url}")
            
            page.on("response", handle_navigation)
            
            print(f"\nClicking login button...")
            await login_button.click()
            
            # Wait longer and monitor what happens
            print("Waiting and monitoring for 20 seconds...")
            for i in range(20):
                await page.screenshot(path=f"{MEDIA_DIR}/monitoring_{ts}_{i:02d}.png", full_page=True)
                await asyncio.sleep(1)
                
                current_url = page.url
                current_title = await page.title()
                
                if current_url != ZABBIX_LOGIN:
                    print(f"  Navigation detected! New URL: {current_url}")
                    break
                elif i % 5 == 0:
                    print(f"  Still on login page (attempt {i+1}/20)")
            
            # Final state check
            print(f"\nFinal state:")
            print(f"  URL: {page.url}")
            print(f"  Title: '{await page.title()}'")
            
            # Check for error messages
            error_selectors = ['.euiCallOut', '[role="alert"]', '.error', '.errorMessage', '.auth-error']
            for selector in error_selectors:
                error_elements = await page.query_selector_all(selector)
                for elem in error_elements:
                    error_text = await elem.inner_text()
                    if error_text.strip():
                        print(f"  ERROR MESSAGE: '{error_text.strip()}'")
            
            # Print captured network traffic
            print(f"\nCaptured {len(requests_made)} requests and {len(responses_received)} responses related to login/auth:")
            for req in requests_made:
                print(f"  Request: {req['method']} {req['url']}")
            for resp in responses_received:
                print(f"  Response: {resp['status']} {resp['url']}")
            
        except Exception as e:
            print(f"Error during debugging: {e}")
            import traceback
            traceback.print_exc()
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(debug_auth_flow())
