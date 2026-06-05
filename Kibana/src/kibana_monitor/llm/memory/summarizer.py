"""Weekly trend summarizer - aggregates JSONL history into trend reports."""

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ...config import TRENDS_DIR
from .store import MemoryStore


class TrendSummarizer:
    """Generates weekly trend summaries from historical analysis records.

    Summaries are written as JSON files to TRENDS_DIR and can be used
    to provide longer-term context to the LLM.
    """

    def __init__(
        self,
        store: MemoryStore | None = None,
        trends_dir: Path | None = None,
    ):
        self.store = store or MemoryStore()
        self.trends_dir = trends_dir or TRENDS_DIR
        self.trends_dir.mkdir(parents=True, exist_ok=True)

    def _get_week_key(self, dt: datetime) -> str:
        """Return ISO week key like '2026-W23'."""
        iso = dt.isocalendar()
        return f"{iso.year}-W{iso.week:02d}"

    def summarize_week(self, dashboard_name: str) -> dict[str, Any]:
        """Compute a weekly trend summary for a dashboard.

        Returns a dict with:
        - week: ISO week key
        - generated_at: ISO timestamp
        - total_runs: number of analysis runs this week
        - severity_counts: {NORMAL: n, WARNING: n, CRITICAL: n}
        - metric_trends: per-metric min/max/avg/latest
        - recurring_abnormalities: issues seen multiple times
        - overall_trend: "improving", "stable", or "degrading"
        """
        all_records = self.store.load(dashboard_name)

        # Filter to current week
        now = datetime.now()
        week_start = now - timedelta(days=now.weekday())
        week_start = week_start.replace(hour=0, minute=0, second=0, microsecond=0)

        week_records = []
        for rec in all_records:
            ts_str = rec.get("timestamp", "")
            try:
                ts = datetime.fromisoformat(ts_str)
                if ts >= week_start:
                    week_records.append(rec)
            except (ValueError, TypeError):
                continue

        if not week_records:
            return {
                "week": self._get_week_key(now),
                "generated_at": now.isoformat(),
                "total_runs": 0,
                "severity_counts": {"NORMAL": 0, "WARNING": 0, "CRITICAL": 0},
                "metric_trends": {},
                "recurring_abnormalities": [],
                "overall_trend": "no_data",
            }

        # Severity counts
        severity_counts: dict[str, int] = {"NORMAL": 0, "WARNING": 0, "CRITICAL": 0}
        for rec in week_records:
            sev = rec.get("severity", "UNKNOWN")
            if sev in severity_counts:
                severity_counts[sev] += 1

        # Metric trends
        metric_trends: dict[str, dict] = {}
        for rec in week_records:
            metrics = rec.get("metrics", {})
            for key, val in metrics.items():
                if not isinstance(val, (int, float)):
                    continue
                if key not in metric_trends:
                    metric_trends[key] = {
                        "values": [],
                        "min": val,
                        "max": val,
                        "latest": val,
                    }
                mt = metric_trends[key]
                mt["values"].append(val)
                mt["min"] = min(mt["min"], val)
                mt["max"] = max(mt["max"], val)
                mt["latest"] = val

        # Compute averages
        for key, mt in metric_trends.items():
            vals = mt.pop("values")
            mt["avg"] = round(sum(vals) / len(vals), 2) if vals else 0

        # Recurring abnormalities (issues appearing 2+ times)
        abnormality_counts: dict[str, int] = {}
        for rec in week_records:
            # ai_summary is a string; look for repeated patterns
            summary = rec.get("ai_summary", "")
            if summary:
                abnormality_counts[summary] = (
                    abnormality_counts.get(summary, 0) + 1
                )

        recurring = [
            text
            for text, count in abnormality_counts.items()
            if count >= 2
        ]

        # Overall trend heuristic
        critical_count = severity_counts.get("CRITICAL", 0)
        warning_count = severity_counts.get("WARNING", 0)
        if critical_count > len(week_records) * 0.5:
            overall = "degrading"
        elif critical_count == 0 and warning_count <= 1:
            overall = "improving"
        else:
            overall = "stable"

        summary = {
            "week": self._get_week_key(now),
            "generated_at": now.isoformat(),
            "dashboard": dashboard_name,
            "total_runs": len(week_records),
            "severity_counts": severity_counts,
            "metric_trends": metric_trends,
            "recurring_abnormalities": recurring,
            "overall_trend": overall,
        }

        # Persist to file
        self._save_summary(dashboard_name, summary)
        return summary

    def _save_summary(self, dashboard_name: str, summary: dict) -> None:
        """Write summary JSON to TRENDS_DIR."""
        safe_name = dashboard_name.replace("/", "_").replace(" ", "_")
        week_key = summary.get("week", "unknown")
        path = self.trends_dir / f"{safe_name}_{week_key}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

    def load_latest_summary(self, dashboard_name: str) -> dict | None:
        """Load the most recent trend summary for a dashboard."""
        safe_name = dashboard_name.replace("/", "_").replace(" ", "_")
        pattern = f"{safe_name}_*.json"
        files = sorted(self.trends_dir.glob(pattern))
        if not files:
            return None
        with open(files[-1], "r", encoding="utf-8") as f:
            return json.load(f)
