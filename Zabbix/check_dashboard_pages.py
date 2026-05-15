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
print("EXPLORE ZABBIX DASHBOARD PAGES - HOST GROUPS AND HOSTS")
print("=" * 60)

async def capture_dashboard_pages():
    """Navigate through Zabbix dashboard pages with different host group/host filters"""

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

        try:
            print("\n[Step 1] Loading dashboard list...")
            await page.goto(ZABBIX_DASHBOARD_LIST, wait_until="networkidle", timeout=NAVIGATION_TIMEOUT)
            await asyncio.sleep(5)

            ts1 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(
                path=str(MEDIA_DIR / f"zabbix_page1_dashlist_{ts1}.png"),
                full_page=True,
            )
            print(f"Captured: zabbix_page1_dashlist_{ts1}.png")

            dashboards_page1 = await page.evaluate("""() => {
                const titles = [];
                document.querySelectorAll('a[href*="zabbix.php?action=dashboard.view"]').forEach(el => {
                    const text = el.innerText.trim();
                    if (text && text.length > 0 && text.length < 200) {
                        titles.push(text);
                    }
                });
                return [...new Set(titles)];
            }""")

            print(f"\nDashboards on page 1 ({len(dashboards_page1)} total):")
            for i, d in enumerate(dashboards_page1, 1):
                print(f"   {i}. {d}")

            print("\n[Step 2] Navigating to dashboard view to check filters...")
            await page.goto(ZABBIX_DASHBOARD_VIEW, wait_until="networkidle", timeout=NAVIGATION_TIMEOUT)
            await asyncio.sleep(5)

            ts_view = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(
                path=str(MEDIA_DIR / f"zabbix_dashboard_view_{ts_view}.png"),
                full_page=True,
            )
            print(f"Captured: zabbix_dashboard_view_{ts_view}.png")

            print("\n[Step 3] Checking host group dropdown options...")
            group_options = await page.evaluate("""() => {
                const options = [];
                document.querySelectorAll('select[name="groupid"] option').forEach(opt => {
                    options.push({
                        value: opt.value,
                        text: opt.innerText.trim(),
                    });
                });
                return options;
            }""")

            target_groups = ["all", "ORACLE", "PROD", "Templates", "Network"]
            print(f"Host group options ({len(group_options)} total):")
            for opt in group_options:
                marker = " <-- TARGET" if any(tg.lower() in opt["text"].lower() for tg in target_groups) else ""
                print(f"   - {opt['text']} (value: {opt['value']}){marker}")

            print("\n[Step 4] Checking host dropdown options...")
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

            print(f"Host options ({len(host_options)} total):")
            for opt in host_options[:25]:
                marker = " [RED]" if opt["isRed"] else ""
                print(f"   - {opt['text']} (value: {opt['value']}){marker}")

            red_hosts = [h for h in host_options if h["isRed"]]
            if red_hosts:
                print(f"\nRED HOSTS (potentially problematic):")
                for rh in red_hosts:
                    print(f"   [!] {rh['text']} (value: {rh['value']})")

            print("\n[Step 5] Iterating through key host groups...")
            for group_text in ["ORACLE", "PROD", "Network"]:
                matching = [o for o in group_options if group_text.lower() in o["text"].lower()]
                if matching:
                    group_val = matching[0]["value"]
                    print(f"\n  Selecting host group: {matching[0]['text']} (value: {group_val})")

                    try:
                        await page.select_option('select[name="groupid"]', value=group_val)
                        await asyncio.sleep(3)

                        ts_group = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                        await page.screenshot(
                            path=str(MEDIA_DIR / f"zabbix_group_{group_text}_{ts_group}.png"),
                            full_page=True,
                        )
                        print(f"  Captured: zabbix_group_{group_text}_{ts_group}.png")

                        hosts_after_filter = await page.evaluate("""() => {
                            const options = [];
                            document.querySelectorAll('select[name="hostid"] option').forEach(opt => {
                                const text = opt.innerText.trim();
                                if (text && opt.value !== '0') {
                                    options.push({
                                        text: text,
                                        isRed: opt.classList.contains('red'),
                                    });
                                }
                            });
                            return options;
                        }""")

                        print(f"  Hosts in this group: {len(hosts_after_filter)}")
                        red_in_group = [h for h in hosts_after_filter if h["isRed"]]
                        if red_in_group:
                            print(f"  RED hosts in this group: {len(red_in_group)}")
                            for rh in red_in_group:
                                print(f"    [!] {rh['text']}")

                    except Exception as e:
                        print(f"  Error selecting group {group_text}: {e}")

            print("\n[Step 6] Checking for graph elements...")
            graph_links = await page.evaluate(r"""() => {
                const graphs = [];
                document.querySelectorAll('a[href*="chart2.php"], img[src*="chart2.php"]').forEach(el => {
                    const href = el.getAttribute('href') || el.getAttribute('src') || '';
                    const match = href.match(/graphid=(\d+)/);
                    if (match) {
                        graphs.push({
                            graphid: match[1],
                            element: el.tagName,
                        });
                    }
                });
                return graphs;
            }""")

            print(f"Found {len(graph_links)} graph reference(s)")
            for g in graph_links[:10]:
                print(f"   - graphid={g['graphid']} ({g['element']})")

            ts_final = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(
                path=str(MEDIA_DIR / f"zabbix_all_capture_{ts_final}.png"),
                full_page=True,
            )

            print("\n" + "=" * 60)
            print("FINAL SUMMARY")
            print("=" * 60)
            print("Screenshot files created:")
            print("  - zabbix_page1_dashlist_*.png    (Dashboard list)")
            print("  - zabbix_dashboard_view_*.png    (Dashboard view with filters)")
            print("  - zabbix_group_*_*.png           (Per host group views)")
            print("  - zabbix_all_capture_*.png       (Final comprehensive view)")
            if red_hosts:
                print(f"\n[!] {len(red_hosts)} red host(s) detected across all views")
            print("=" * 60)

        except Exception as e:
            print(f"\nError: {e}")
            import traceback
            traceback.print_exc()
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(capture_dashboard_pages())
