"""Unified log writer — writes monitoring logs to LOG_DIR."""

from __future__ import annotations

import datetime
import json
import logging
from pathlib import Path
from typing import Any

from ..config import DASHBOARDS, LOG_DIR, LOG_FILENAME_FMT

logger = logging.getLogger(__name__)


class LogWriter:
    """Unified writer that appends structured log entries to LOG_DIR.

    All log files go to ``LOG_DIR`` with hourly rotation based on
    ``LOG_FILENAME_FMT``.
    """

    def __init__(self, log_dir: Path | None = None, filename_fmt: str | None = None):
        self.log_dir = log_dir or LOG_DIR
        self.filename_fmt = filename_fmt or LOG_FILENAME_FMT
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def _current_log_path(self) -> Path:
        hour = datetime.datetime.now().hour
        return self.log_dir / self.filename_fmt.format(hour=hour)

    def append(self, content: str, *, separator: str | None = None) -> Path:
        """Append content to the current hourly log file.

        Parameters
        ----------
        content : str
            Text content to append.
        separator : str, optional
            Separator line to prepend (e.g. ``"=" * 60``).

        Returns
        -------
        Path
            The log file path.
        """
        path = self._current_log_path()
        with open(path, "a", encoding="utf-8") as f:
            if separator:
                f.write(separator + "\n")
            f.write(content + "\n\n")
        return path

    def write_report_log(
        self,
        content: str,
        title: str,
        *,
        write_mode: str = "a",
    ) -> Path:
        """Write a DingTalk send log entry with header.

        Parameters
        ----------
        content : str
            Report content.
        title : str
            Report/dashboard identifier.
        write_mode : str
            ``"w"`` to overwrite, ``"a"`` to append.

        Returns
        -------
        Path
            The log file path.
        """
        path = self._current_log_path()
        sep = "=" * 60
        with open(path, write_mode, encoding="utf-8") as f:
            f.write(sep + "\n")
            f.write(f"Sent at: {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n")
            f.write(f"Report: {title}\n")
            f.write(sep + "\n")
            f.write(content)
            f.write("\n\n")
        return path


def write_dingtalk_log(
    content: str,
    title: str,
    write_mode: str = "a",
) -> Path:
    """Convenience function — write a DingTalk send log entry.

    Parameters
    ----------
    content : str
        Report content.
    title : str
        Report/dashboard identifier.
    write_mode : str
        ``"w"`` to overwrite, ``"a"`` to append.

    Returns
    -------
    Path
        The log file path.
    """
    writer = LogWriter()
    return writer.write_report_log(content, title, write_mode=write_mode)


def save_ai_responses(reports: dict[str, dict[str, Any]]) -> str:
    """Save AI analysis responses to LOG_DIR for auditing.

    Parameters
    ----------
    reports : dict
        ``{dashboard_key: report_dict}``

    Returns
    -------
    str
        Path to the written log file.
    """
    now = datetime.datetime.now()
    log_file = LOG_DIR / f"ai_analysis_{now:%Y%m%d_%H%M%S}.txt"
    lines: list[str] = []

    for key, report in reports.items():
        cfg = DASHBOARDS.get(key, {})
        name = cfg.get("name", key)
        lines.append("=" * 60)
        lines.append(f"Dashboard: {name} ({key})")
        lines.append(f"Time: {report.get('timestamp', 'N/A')}")
        lines.append(f"Severity: {report.get('severity', 'UNKNOWN')}")
        lines.append(f"Status: {report.get('status', 'N/A')}")
        lines.append("=" * 60)

        ai_notes = report.get("ai_notes", "")
        if ai_notes:
            lines.append(f"\nAI Analysis:\n{ai_notes}\n")
        else:
            lines.append("\nAI Analysis: No AI notes generated.\n")

        metrics = report.get("metrics", {})
        if metrics:
            lines.append("\nKey Metrics:")
            for k, v in metrics.items():
                lines.append(f"  {k}: {v}")
            lines.append("")

        abns = report.get("abnormality_messages", [])
        if abns:
            lines.append("\nAbnormalities:")
            for a in abns:
                lines.append(f"  - {a}")
            lines.append("")
        else:
            lines.append("\nNo abnormalities detected.\n")

        lines.append("")

    log_file.parent.mkdir(parents=True, exist_ok=True)
    with open(log_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    logger.info("AI responses saved to %s", log_file)
    return str(log_file)
