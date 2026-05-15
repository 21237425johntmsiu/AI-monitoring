import asyncio
from playwright.async_api import async_playwright
import json
import datetime
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zabbix_auth_manager import ZabbixAuthManager
from config import ZABBIX_HOST, MEDIA_DIR, BROWSER_CONFIG, NAVIGATION_TIMEOUT

MEDIA_DIR.mkdir(parents=True, exist_ok=True)

print("=" * 60)
print("ZABBIX DASHBOARD EXPLORE - SEARCHING FOR HOST MONITORING")
print("=" * 60)

async def explore_and_capture():
    """Explore Zabbix dashboards to find host monitoring dashboards"""

    ZABBIX_DASHBOARD_LIST = f"{ZABBIX_HOST}/zabbix.php?action=dashboard.list"
    ZABBIX_DASHBOARD_VIEW = f"{ZABBIX_HOST}/zabbix.php?action=dashboard.view&ddreset=1"

    auth_manager = ZabbixAuthManager()
    auth_data = await auth_manager.ensure_fresh_auth()

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=BROWSER_CONFIG["headless"],
            args=["--no-sandbox", "--disable-setuid-sandbox"],
        )
        context = await browser.new_context(
            ignore_https_errors=BROWSER_CONFIG["ignore_https_errors"],
            viewport=BROWSER_CONFIG["viewport"],
        )

        await context.add_cookies(auth_data["cookies"])
        page = await context.new_page()

        screenshots = []

        try:
            print("\n[Step 1] Loading Dashboards list...")
            await page.goto(ZABBIX_DASHBOARD_LIST, wait_until="networkidle", timeout=NAVIGATION_TIMEOUT)
            await asyncio.sleep(5)

            ts1 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(
                path=str(MEDIA_DIR / f"zabbix_dash_list_all_{ts1}.png"),
                full_page=True,
            )
            screenshots.append(f"zabbix_dash_list_all_{ts1}.png")
            print("Captured all dashboards list")

            print("\n[Step 2] Extracting dashboard names...")
            all_dashboards = await page.evaluate("""() => {
                const titles = [];
                document.querySelectorAll('a[href*="zabbix.php?action=dashboard.view"]').forEach(el => {
                    const text = el.innerText.trim();
                    if (text && text.length > 0 && text.length < 200) {
                        titles.push(text);
                    }
                });
                return [...new Set(titles)];
            }""")

            print(f"Found {len(all_dashboards)} dashboard(s):")
            for i, d in enumerate(all_dashboards[:15], 1):
                print(f"   {i}. {d}")

            print("\n[Step 3] Checking host group and host filters...")
            await page.goto(ZABBIX_DASHBOARD_VIEW, wait_until="networkidle", timeout=NAVIGATION_TIMEOUT)
            await asyncio.sleep(5)

            ts_filter = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(
                path=str(MEDIA_DIR / f"zabbix_dashboard_filters_{ts_filter}.png"),
                full_page=True,
            )
            screenshots.append(f"zabbix_dashboard_filters_{ts_filter}.png")
            print("Captured dashboard view with filters")

            group_options = await page.evaluate("""() => {
                const options = [];
                document.querySelectorAll('select[name="groupid"] option').forEach(opt => {
                    options.push({
                        value: opt.value,
                        text: opt.innerText.trim(),
                        isRed: opt.classList.contains('red'),
                    });
                });
                return options;
            }""")

            print(f"\nHost group options ({len(group_options)} total):")
            for opt in group_options[:20]:
                marker = " [RED]" if opt["isRed"] else ""
                print(f"   - {opt['text']} (value: {opt['value']}){marker}")

            host_options = await page.evaluate("""() => {
                const options = [];
                document.querySelectorAll('select[name="hostid"] option').forEach(opt => {
                    options.push({
                        value: opt.value,
                        text: opt.innerText.trim(),
                        isRed: opt.classList.contains('red'),
                    });
                });
                return options;
            }""")

            print(f"\nHost options ({len(host_options)} total):")
            for opt in host_options[:20]:
                marker = " [RED]" if opt["isRed"] else ""
                print(f"   - {opt['text']} (value: {opt['value']}){marker}")

            red_hosts = [h for h in host_options if h["isRed"]]
            if red_hosts:
                print(f"\nRED HOSTS (potentially problematic):")
                for rh in red_hosts:
                    print(f"   [!] {rh['text']} (value: {rh['value']})")

            print("\n[Step 4] Exploring available graphs...")
            graph_links = await page.evaluate(r"""() => {
                const graphs = [];
                document.querySelectorAll('a[href*="chart2.php"]').forEach(el => {
                    const href = el.getAttribute('href') || '';
                    const match = href.match(/graphid=(\d+)/);
                    if (match) {
                        graphs.push({
                            graphid: match[1],
                            href: href,
                            title: el.getAttribute('title') || el.innerText.trim() || 'N/A',
                        });
                    }
                });
                return graphs;
            }""")

            print(f"Found {len(graph_links)} graph(s):")
            for g in graph_links[:10]:
                print(f"   - graphid={g['graphid']}: {g['title']}")

            print("\n[Step 5] Checking for problem indicators...")
            problem_indicators = await page.evaluate("""() => {
                const indicators = [];
                document.querySelectorAll('.problem, .severity, .status-text, [class*="disaster"], [class*="high"]').forEach(el => {
                    const text = el.innerText.trim();
                    if (text) {
                        indicators.push({
                            text: text,
                            classes: el.className,
                        });
                    }
                });
                return indicators;
            }""")

            if problem_indicators:
                print(f"Found {len(problem_indicators)} problem indicator(s):")
                for ind in problem_indicators[:10]:
                    print(f"   - {ind['text']} [{ind['classes']}]")
            else:
                print("No obvious problem indicators found on current view")

            ts_final = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(
                path=str(MEDIA_DIR / f"zabbix_final_summary_{ts_final}.png"),
                full_page=True,
            )
            screenshots.append(f"zabbix_final_summary_{ts_final}.png")

            print("\n" + "=" * 60)
            print("ZABBIX DASHBOARD CAPTURE SUMMARY")
            print("=" * 60)
            print(f"Total screenshots: {len(screenshots)}")
            print("\nFiles created:")
            for i, snap in enumerate(screenshots, 1):
                print(f"  {i}. media/{snap}")

            print("\n" + "-" * 60)
            print("ANALYSIS:")
            if red_hosts:
                print(f"[!] Found {len(red_hosts)} red host(s) - may indicate problems")
                for rh in red_hosts:
                    print(f"    - {rh['text']}")
            if graph_links:
                print(f"Found {len(graph_links)} graph(s) available")
            print("-" * 60)

        except Exception as e:
            print(f"\nError: {e}")
            import traceback
            traceback.print_exc()
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(explore_and_capture())
