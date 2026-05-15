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
print("CAPTURING ZABBIX DASHBOARD - HOST MONITORING VIEW")
print("=" * 60)

async def capture_target_dashboard():
    """Navigate to and capture the Zabbix dashboard with specific host group/host filters"""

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
            print("\n[Step 1] Navigating to Dashboard list...")
            await page.goto(ZABBIX_DASHBOARD_LIST, wait_until="networkidle", timeout=NAVIGATION_TIMEOUT)
            await asyncio.sleep(5)

            ts1 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(
                path=str(MEDIA_DIR / "zabbix_jm_01_dashboard_list.png"),
                full_page=True,
            )
            print("Captured: zabbix_jm_01_dashboard_list.png")

            dashboards = await page.evaluate("""() => {
                const titles = [];
                document.querySelectorAll('a[href*="zabbix.php?action=dashboard.view"]').forEach(el => {
                    const text = el.innerText.trim();
                    if (text && text.length > 0 && text.length < 200) {
                        titles.push(text);
                    }
                });
                return [...new Set(titles)];
            }""")

            print(f"\nAvailable dashboards ({len(dashboards)} total):")
            for i, d in enumerate(dashboards[:15], 1):
                print(f"   {i}. {d}")

            print("\n[Step 2] Opening dashboard view...")
            await page.goto(ZABBIX_DASHBOARD_VIEW, wait_until="networkidle", timeout=NAVIGATION_TIMEOUT)
            await asyncio.sleep(5)

            ts2 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(
                path=str(MEDIA_DIR / "zabbix_jm_02_dashboard_view.png"),
                full_page=True,
            )
            print("Captured: zabbix_jm_02_dashboard_view.png")

            print("\n[Step 3] Checking and applying host group filters...")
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

            print(f"Host group options ({len(group_options)} total):")
            for opt in group_options:
                print(f"   - {opt['text']} (value: {opt['value']})")

            target_groups = ["ORACLE", "PROD", "Network"]
            for target in target_groups:
                matching = [o for o in group_options if target.lower() in o["text"].lower()]
                if matching:
                    print(f"\n  Applying filter: {matching[0]['text']}")
                    try:
                        await page.select_option('select[name="groupid"]', value=matching[0]["value"])
                        await asyncio.sleep(3)

                        ts_group = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                        await page.screenshot(
                            path=str(MEDIA_DIR / f"zabbix_jm_03_group_{target}_{ts_group}.png"),
                            full_page=True,
                        )
                        print(f"  Captured: zabbix_jm_03_group_{target}_{ts_group}.png")
                    except Exception as e:
                        print(f"  Error applying filter {target}: {e}")

            print("\n[Step 4] Checking host dropdown and red hosts...")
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
            for opt in host_options[:20]:
                marker = " [RED]" if opt["isRed"] else ""
                print(f"   - {opt['text']} (value: {opt['value']}){marker}")

            red_hosts = [h for h in host_options if h["isRed"]]
            if red_hosts:
                print(f"\nRED HOSTS (problem state):")
                for rh in red_hosts:
                    print(f"   [!] {rh['text']} (value: {rh['value']})")

            print("\n[Step 5] Capturing full dashboard with all hosts...")
            await asyncio.sleep(3)

            ts4 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(
                path=str(MEDIA_DIR / f"zabbix_jm_04_full_dashboard_{ts4}.png"),
                full_page=True,
            )
            print(f"Captured: zabbix_jm_04_full_dashboard_{ts4}.png")

            print("\n[Step 6] Checking for graph elements...")
            graph_links = await page.evaluate(r"""() => {
                const graphs = [];
                document.querySelectorAll('a[href*="chart2.php"], img[src*="chart2.php"]').forEach(el => {
                    const href = el.getAttribute('href') || el.getAttribute('src') || '';
                    const match = href.match(/graphid=(\d+)/);
                    if (match) {
                        graphs.push({
                            graphid: match[1],
                            href: href,
                            title: el.getAttribute('title') || el.getAttribute('alt') || el.innerText.trim() || 'N/A',
                        });
                    }
                });
                return graphs;
            }""")

            print(f"Found {len(graph_links)} graph(s):")
            for g in graph_links[:10]:
                print(f"   - graphid={g['graphid']}: {g['title']}")

            save_info = {
                "dashboard_name": "Zabbix Host Monitoring Dashboard",
                "dashboard_url": ZABBIX_DASHBOARD_VIEW,
                "timestamp": datetime.datetime.now().isoformat(),
                "host_groups": [{"text": o["text"], "value": o["value"]} for o in group_options],
                "hosts": [{"text": o["text"], "value": o["value"], "isRed": o["isRed"]} for o in host_options],
                "graphs": [{"graphid": g["graphid"], "title": g["title"]} for g in graph_links],
                "red_hosts": [{"text": h["text"], "value": h["value"]} for h in red_hosts],
                "screenshots": [
                    "zabbix_jm_01_dashboard_list.png",
                    "zabbix_jm_02_dashboard_view.png",
                    "zabbix_jm_04_full_dashboard.png",
                ],
            }

            info_file = str(MEDIA_DIR.parent / "zabbix_dashboard_info.json")
            with open(info_file, "w") as f:
                json.dump(save_info, f, indent=2)

            print(f"\nDashboard info saved to: {info_file}")

            ts5 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            await page.screenshot(
                path=str(MEDIA_DIR / f"zabbix_jm_05_final_capture_{ts5}.png"),
                full_page=True,
            )
            print(f"Captured: zabbix_jm_05_final_capture_{ts5}.png")

            print("\n" + "=" * 60)
            print("SUCCESS! ZABBIX DASHBOARD CAPTURED")
            print("=" * 60)
            print("\nDashboard Information:")
            print(f"  Name: Zabbix Host Monitoring Dashboard")
            print(f"  URL: {ZABBIX_DASHBOARD_VIEW}")

            print("\nScreenshots Captured:")
            print("  - zabbix_jm_01_dashboard_list.png - Dashboard list")
            print("  - zabbix_jm_02_dashboard_view.png - Dashboard view")
            print("  - zabbix_jm_03_group_*.png        - Per host group views")
            print("  - zabbix_jm_04_full_dashboard.png - Fully rendered")
            print("  - zabbix_jm_05_final_capture.png  - Final complete view")

            if red_hosts:
                print(f"\n[!] {len(red_hosts)} red host(s) detected:")
                for rh in red_hosts:
                    print(f"    - {rh['text']}")

            print("\n" + "-" * 60)
            print("To access this dashboard in future:")
            print(f"  Direct URL: {ZABBIX_DASHBOARD_VIEW}")
            print("-" * 60)

        except Exception as e:
            print(f"\nError: {e}")
            import traceback
            traceback.print_exc()
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(capture_target_dashboard())
