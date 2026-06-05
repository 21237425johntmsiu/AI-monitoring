"""JSONL file store for chat history - one file per dashboard."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from ...config import CHAT_HISTORY_DIR


class MemoryStore:
    """Append-only JSONL store for per-dashboard analysis history.

    Each dashboard gets its own file: ``CHAT_HISTORY_DIR / "{dashboard_name}.jsonl"``.
    Every run appends a single JSON line with timestamp, metrics, severity, and summary.
    """

    def __init__(self, base_dir: Path | None = None):
        self.base_dir = base_dir or CHAT_HISTORY_DIR
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, dashboard_name: str) -> Path:
        """Return the JSONL file path for a given dashboard name."""
        safe_name = dashboard_name.replace("/", "_").replace(" ", "_")
        return self.base_dir / f"{safe_name}.jsonl"

    def append(
        self,
        dashboard_name: str,
        metrics: dict[str, Any],
        severity: str,
        ai_summary: str,
    ) -> None:
        """Append a new record for the given dashboard."""
        record = {
            "timestamp": datetime.now().isoformat(),
            "metrics": metrics,
            "severity": severity,
            "ai_summary": ai_summary,
        }
        path = self._path(dashboard_name)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def load(self, dashboard_name: str, limit: int | None = None) -> list[dict]:
        """Load records for a dashboard, most-recent-last.

        Args:
            dashboard_name: Name of the dashboard.
            limit: If set, return only the last *limit* records.
        """
        path = self._path(dashboard_name)
        if not path.exists():
            return []

        records: list[dict] = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue

        if limit is not None:
            records = records[-limit:]
        return records

    def load_recent(self, dashboard_name: str, window_size: int) -> list[dict]:
        """Convenience: load the last *window_size* records."""
        return self.load(dashboard_name, limit=window_size)

    def count(self, dashboard_name: str) -> int:
        """Return the number of stored records for a dashboard."""
        path = self._path(dashboard_name)
        if not path.exists():
            return 0
        count = 0
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    count += 1
        return count
