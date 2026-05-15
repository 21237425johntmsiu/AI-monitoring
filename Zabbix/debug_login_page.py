#!/usr/bin/env python3
"""
Debug script to inspect the Zabbix login page structure
"""

import asyncio
from playwright.async_api import async_playwright
import datetime
import os
from pathlib import Path

# Configuration
ZABBIX_LOGIN = "https://zabbix001.sscp.mtr.com.hk/index.php"
MEDIA_DIR = Path(__file__).parent / "media"
MEDIA_DIR.mkdir(exist_ok=True)

async def debug_login_page():
    """Debug the login page structure"""
    print("Debugging Zabbix login page...")
    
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
            await asyncio.sleep(10)
            
            # Take screenshot
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            screenshot_path = f"{MEDIA_DIR}/debug_login_page_{ts}.png"
            await page.screenshot(path=screenshot_path, full_page=True)
            print(f"Screenshot saved: {screenshot_path}")
            
            # Get page title and URL
            title = await page.title()
            url = page.url
            print(f"Page title: {title}")
            print(f"Page URL: {url}")
            
            # Inspect all form elements
            print("\n--- INPUT ELEMENTS ---")
            inputs = await page.query_selector_all('input')
            for i, inp in enumerate(inputs):
                inp_type = await inp.get_attribute('type') or 'text'
                inp_name = await inp.get_attribute('name')
                inp_id = await inp.get_attribute('id')
                inp_placeholder = await inp.get_attribute('placeholder')
                inp_class = await inp.get_attribute('class')
                
                print(f"  Input {i}: type={inp_type}, name='{inp_name}', id='{inp_id}', placeholder='{inp_placeholder}', class='{inp_class}'")
            
            print("\n--- BUTTON ELEMENTS ---")
            buttons = await page.query_selector_all('button, input[type="submit"], [role="button"]')
            for i, btn in enumerate(buttons):
                btn_text = await btn.inner_text()
                btn_type = await btn.get_attribute('type')
                btn_id = await btn.get_attribute('id')
                btn_class = await btn.get_attribute('class')
                btn_disabled = await btn.get_attribute('disabled')
                
                print(f"  Button {i}: text='{btn_text.strip()}', type='{btn_type}', id='{btn_id}', class='{btn_class}', disabled={btn_disabled}")
            
            print("\n--- FORM ELEMENTS ---")
            forms = await page.query_selector_all('form')
            for i, form in enumerate(forms):
                form_action = await form.get_attribute('action')
                form_method = await form.get_attribute('method')
                print(f"  Form {i}: action='{form_action}', method='{form_method}'")
                
                # Get inputs inside this form
                form_inputs = await form.query_selector_all('input')
                for j, inp in enumerate(form_inputs):
                    inp_type = await inp.get_attribute('type') or 'text'
                    inp_name = await inp.get_attribute('name')
                    print(f"    Form Input {j}: type={inp_type}, name='{inp_name}'")
            
            print("\n--- ALL ELEMENTS WITH LOGIN/LANGUAGE RELATED TEXT ---")
            # Look for elements that might contain login-related text
            all_elements = await page.query_selector_all('*')
            for elem in all_elements:
                try:
                    text = await elem.inner_text()
                    if text and any(keyword in text.lower() for keyword in ['login', 'sign', 'user', 'password', 'username', 'email', 'auth', 'log in', 'log on']):
                        elem_tag = await elem.get_property('tagName')
                        elem_classes = await elem.get_attribute('class')
                        print(f"  {elem_tag}: '{text.strip()[:100]}...' (classes: {elem_classes})")
                except:
                    continue
            
            # Get the full HTML for analysis
            html_content = await page.content()
            print(f"\nHTML length: {len(html_content)} characters")
            
            # Look for common authentication-related attributes
            print("\n--- POTENTIAL LOGIN SELECTORS ---")
            potential_user_selectors = [
                'input[type="text"]',
                'input[type="email"]', 
                'input[type="tel"]',
                'input[name*="user" i]',
                'input[name*="name" i]',
                'input[name*="login" i]',
                'input[id*="user" i]',
                'input[placeholder*="user" i]',
                'input[placeholder*="email" i]',
                'input[placeholder*="login" i]'
            ]
            
            potential_pass_selectors = [
                'input[type="password"]',
                'input[name*="pass" i]',
                'input[id*="pass" i]',
                'input[placeholder*="pass" i]'
            ]
            
            potential_submit_selectors = [
                'button[type="submit"]',
                'input[type="submit"]',
                'button:has-text("Login")',
                'button:has-text("Sign")',
                'button:has-text("Log")',
                'button:has-text("Authenticate")',
                'button#enter'
            ]
            
            print("Username-like inputs:")
            for sel in potential_user_selectors:
                elems = await page.query_selector_all(sel)
                if elems:
                    print(f"  '{sel}' -> found {len(elems)} elements")
            
            print("Password inputs:")
            for sel in potential_pass_selectors:
                elems = await page.query_selector_all(sel)
                if elems:
                    print(f"  '{sel}' -> found {len(elems)} elements")
            
            print("Submit buttons:")
            for sel in potential_submit_selectors:
                elems = await page.query_selector_all(sel)
                if elems:
                    print(f"  '{sel}' -> found {len(elems)} elements")
            
        except Exception as e:
            print(f"Error: {e}")
            # Take error screenshot
            try:
                error_path = f"{MEDIA_DIR}/debug_error_{ts}.png"
                await page.screenshot(path=error_path, full_page=True)
                print(f"Error screenshot saved: {error_path}")
            except:
                pass
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(debug_login_page())
