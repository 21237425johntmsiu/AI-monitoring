"""DOM metric extraction from Kibana dashboard pages."""

import datetime
import logging

from ..config import MEDIA_DIR, THRESHOLDS

logger = logging.getLogger(__name__)


async def save_dashboard_analysis(page, timestamp):
    """Extract DOM component structure and save as text analysis file."""
    try:
        analysis = await page.evaluate("""() => {
            const a = { page_title: document.title, headings: [], metrics: [], panels: [], tables: [], charts: [], alerts: [] };
            document.querySelectorAll('h1,h2,h3,h4,h5,h6,.euiTitle').forEach(el => {
                const t = (el.innerText || '').trim();
                if (t && t.length < 200) a.headings.push({tag: el.tagName, text: t});
            });
            document.querySelectorAll('.euiStat').forEach(stat => {
                const title = (stat.querySelector('.euiStat__title')?.innerText || '').trim();
                const value = (stat.querySelector('.euiStat__value')?.innerText || '').trim();
                const desc = (stat.querySelector('.euiStat__description')?.innerText || '').trim();
                if (title || value) a.metrics.push({title: title || desc, value});
            });
            document.querySelectorAll('.euiPanel').forEach((panel, idx) => {
                const title = (panel.querySelector('.euiTitle,h3,h4')?.innerText || '').trim();
                if (title && title.length < 200) a.panels.push({id: idx, title});
            });
            document.querySelectorAll('table').forEach(table => {
                const headers = [], rows = [];
                table.querySelectorAll('thead th').forEach(th => headers.push((th.innerText || '').trim()));
                table.querySelectorAll('tbody tr').forEach(row => {
                    const rd = [];
                    row.querySelectorAll('td').forEach(cell => rd.push((cell.innerText || '').trim()));
                    if (rd.length) rows.push(rd);
                });
                if (headers.length || rows.length) a.tables.push({headers, rows: rows.slice(0, 5), total_rows: rows.length});
            });
            document.querySelectorAll('.euiText,[class*="error"],[class*="warning"],[class*="alert"]').forEach(el => {
                const t = (el.innerText || '').trim();
                if (t && t.length < 500 && /no result|error|failed|timeout/i.test(t)) a.alerts.push(t);
            });
            return a;
        }""")

        txt_path = MEDIA_DIR / f"sscp_dashboard_analysis_{timestamp}.txt"
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write("SSCP DASHBOARD ANALYSIS REPORT\n")
            f.write("=" * 50 + "\n")
            f.write(f"Analysis Timestamp: {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n")
            f.write(f"Page Title: {analysis['page_title']}\n\n")

            for section, key in [("HEADINGS", "headings"), ("METRIC PANELS", "metrics"),
                                  ("PANELS", "panels"), ("CHARTS", "charts"), ("ALERTS", "alerts")]:
                f.write(f"{section}:\n" + "-" * 20 + "\n")
                for item in analysis[key]:
                    if "title" in item and "value" in item:
                        f.write(f"- {item['title']}: {item['value']}\n")
                    elif "text" in item:
                        f.write(f"- {item['tag']}: {item['text']}\n")
                    elif "title" in item:
                        f.write(f"- {item['title']}\n")
                    else:
                        f.write(f"- {item}\n")
                f.write("\n")

            for i, t in enumerate(analysis["tables"]):
                f.write(f"Table {i+1} ({t['total_rows']} rows):\n")
                if t["headers"]:
                    f.write(f"  Headers: {', '.join(t['headers'])}\n")
                for j, row in enumerate(t["rows"]):
                    f.write(f"  Row {j+1}: {', '.join(row[:5])}\n")
                if t["total_rows"] > 5:
                    f.write(f"  ... ({t['total_rows'] - 5} more rows)\n")
                f.write("\n")

    except Exception as e:
        logger.warning("Dashboard analysis extraction failed: %s", e)


async def extract_metrics(page):
    """Extract key metrics from dashboard DOM."""
    metrics = {
        "timestamp": datetime.datetime.now().isoformat(),
        "values": {},
        "abnormalities": [],
        "severity": "UNKNOWN",
    }

    try:
        data = await page.evaluate("""() => {
            const d = { counters: [], panels: [] };
            document.querySelectorAll('.euiStat').forEach(stat => {
                const title = (stat.querySelector('.euiStat__title')?.innerText || '').trim();
                const value = (stat.querySelector('.euiStat__value')?.innerText || '0').trim();
                const desc = (stat.querySelector('.euiStat__description')?.innerText || '').trim();
                const numVal = parseInt(value.replace(/,/g, '')) || 0;
                if (title || desc) d.counters.push({label: title || desc, value: numVal, rawValue: value});
            });
            document.querySelectorAll('.euiPanel').forEach(panel => {
                const title = (panel.querySelector('.euiTitle,h3,h4')?.innerText || '').trim();
                const largeNum = panel.querySelector('.euiStat__value,.kbnMetricValue');
                if (largeNum && title) {
                    const val = parseInt(largeNum.innerText.replace(/,/g, '')) || 0;
                    if (val > 0 || /count/i.test(title)) d.panels.push({title, value: val});
                }
            });
            const tableRows = document.querySelectorAll('table tbody tr');
            d.tableRowCount = tableRows.length;
            d.pageText = document.body.innerText.substring(0, 3000);
            return d;
        }""")

        for item in data.get("counters", []) + data.get("panels", []):
            label = item.get("label", item.get("title", "")).lower()
            value = item.get("value", 0)

            if "failed" in label or "fail" in label:
                if "batch" in label or "sscp" in label or not metrics["values"].get("batch_failed"):
                    metrics["values"]["batch_failed"] = value
            elif "timeout" in label:
                if "batch" in label or "sscp" in label or not metrics["values"].get("batch_timeout"):
                    metrics["values"]["batch_timeout"] = value
            elif "not execute" in label or "not_execute" in label:
                metrics["values"]["batch_not_execute"] = value
            elif "success" in label and "count" in label:
                metrics["values"]["schedule_success_count"] = value

        # Defaults
        for k in ("batch_failed", "batch_timeout", "batch_not_execute", "schedule_success_count"):
            metrics["values"].setdefault(k, 0)
        metrics["values"]["table_rows"] = data.get("tableRowCount", 0)

        failed = metrics["values"]["batch_failed"]
        timeout = metrics["values"]["batch_timeout"]
        not_exec = metrics["values"]["batch_not_execute"]
        metrics["values"]["total_abnormal_jobs"] = failed + timeout + not_exec

        if failed > THRESHOLDS["failed_jobs"]:
            metrics["abnormalities"].append({
                "type": "HIGH_FAILED_JOBS",
                "value": failed,
                "threshold": THRESHOLDS["failed_jobs"],
                "message": f"HIGH FAILED JOBS: {failed} (threshold: {THRESHOLDS['failed_jobs']})",
            })
        if timeout > THRESHOLDS["timeout_jobs"]:
            metrics["abnormalities"].append({
                "type": "TIMEOUT_JOBS",
                "value": timeout,
                "threshold": THRESHOLDS["timeout_jobs"],
                "message": f"TIMEOUT JOBS: {timeout} (threshold: {THRESHOLDS['timeout_jobs']})",
            })
        if not_exec > THRESHOLDS["not_execute_on_time"]:
            metrics["abnormalities"].append({
                "type": "NOT_EXECUTE_ON_TIME",
                "value": not_exec,
                "threshold": 0,
                "message": f"NOT EXECUTE ON TIME: {not_exec} (threshold: 0)",
            })

        abn_types = {a["type"] for a in metrics["abnormalities"]}
        if abn_types & {"TIMEOUT_JOBS", "NOT_EXECUTE_ON_TIME"}:
            metrics["severity"] = "CRITICAL"
        elif metrics["abnormalities"]:
            metrics["severity"] = "WARNING"
        else:
            metrics["severity"] = "NORMAL"

    except Exception as e:
        metrics["error"] = str(e)

    return metrics
