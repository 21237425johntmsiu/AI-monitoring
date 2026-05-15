import asyncio
from playwright.async_api import async_playwright

async def inspect_form():
    """Inspect the login form to find correct selectors"""
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(ignore_https_errors=True)
        page = await context.new_page()
        
        try:
            print("Navigating to Zabbix login...")
            await page.goto('https://zabbix001.sscp.mtr.com.hk/index.php', wait_until='domcontentloaded')
            await asyncio.sleep(3)
            
            # Get full HTML to examine structure
            html = await page.content()
            print("\n=== Page Title ===")
            print(await page.title())
            
            # Find all forms
            forms = await page.query_selector_all('form')
            print(f"\n=== Found {len(forms)} form(s) ===")
            for i, form in enumerate(forms):
                action = await form.get_attribute('action')
                method = await form.get_attribute('method')
                print(f"Form {i+1}: action={action}, method={method}")
                
                inputs = await form.query_selector_all('input')
                print(f"  - Contains {len(inputs)} input(s)")
                for j, inp in enumerate(inputs):
                    inp_type = await inp.get_attribute('type')
                    inp_name = await inp.get_attribute('name')
                    inp_id = await inp.get_attribute('id')
                    inp_placeholder = await inp.get_attribute('placeholder')
                    print(f"    Input {j+1}: type={inp_type}, name={inp_name}, id={inp_id}, placeholder={inp_placeholder}")
                
                buttons = await form.query_selector_all('button')
                print(f"  - Contains {len(buttons)} button(s)")
                for j, btn in enumerate(buttons):
                    btn_text = await btn.inner_text()
                    btn_type = await btn.get_attribute('type')
                    print(f"    Button {j+1}: text='{btn_text}', type={btn_type}")
            
            # Try common CSS selectors
            print("\n=== Testing Common Selectors ===")
            selectors_to_try = [
                'input[name="name"]',
                'input[name="user"]', 
                '#username',
                '#user',
                'input[type="text"][name]',
                'input[type="text"]',
                'input[type="password"]',
                'button[type="submit"]',
                'input.login_username',
                'input.login_password'
            ]
            
            for selector in selectors_to_try:
                element = await page.query_selector(selector)
                status = "✓ FOUND" if element else "✗ Not found"
                print(f"  {selector}: {status}")
            
            # Take screenshot
            await page.screenshot(path='media/form_inspection.png', full_page=True)
            print("\n✓ Saved form inspection screenshot")
            
        except Exception as e:
            print(f"Error: {e}")
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(inspect_form())
