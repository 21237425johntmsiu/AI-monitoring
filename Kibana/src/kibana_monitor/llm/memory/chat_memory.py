"""Chat memory wrapper - windowed history for dashboard context.

In LangChain >=1.0, ConversationBufferWindowMemory was removed.
This module implements the same k-window concept natively using
our JSONL store, providing formatted context strings for prompt injection.
"""

from ...config import MEMORY_WINDOW_SIZE


class ChatMemory:
    """Windowed chat memory backed by the JSONL MemoryStore.

    Keeps the last ``k`` analysis records per dashboard and formats
    them as a context string suitable for injection into prompts.
    """

    def __init__(self, k: int | None = None):
        self.k = k or MEMORY_WINDOW_SIZE

    def format_history_as_context(self, records: list[dict]) -> str:
        """Format JSONL store records into a human-readable context string.

        Args:
            records: List of dicts from MemoryStore.load(), each containing
                     timestamp, metrics, severity, ai_summary.

        Returns:
            A formatted multi-line string with recent analysis history,
            ordered most-recent-first for easy reading.
        """
        if not records:
            return "No previous analysis history available."

        lines: list[str] = []
        for i, rec in enumerate(reversed(records), 1):
            ts = rec.get("timestamp", "unknown")
            severity = rec.get("severity", "UNKNOWN")
            summary = rec.get("ai_summary", "")
            metrics = rec.get("metrics", {})

            lines.append(f"--- Run #{len(records) - i + 1} ({ts}) ---")
            lines.append(f"Severity: {severity}")
            lines.append(f"Summary: {summary}")
            if metrics:
                metric_parts = [f"{k}={v}" for k, v in metrics.items()]
                lines.append(f"Metrics: {', '.join(metric_parts)}")
            lines.append("")

        return "\n".join(lines)

    def get_context_string(self, dashboard_name: str) -> str:
        """Load recent records from the store and format as context.

        Args:
            dashboard_name: Dashboard to load history for.

        Returns:
            Formatted context string for prompt injection.
        """
        from .store import MemoryStore

        store = MemoryStore()
        records = store.load_recent(dashboard_name, self.k)
        return self.format_history_as_context(records)

    def save_run(
        self,
        dashboard_name: str,
        metrics: dict,
        severity: str,
        ai_summary: str,
    ) -> None:
        """Persist an analysis run to the store.

        Args:
            dashboard_name: Dashboard identifier.
            metrics: Dict of extracted metric values.
            severity: NORMAL / WARNING / CRITICAL.
            ai_summary: One-line summary from the LLM.
        """
        from .store import MemoryStore

        store = MemoryStore()
        store.append(dashboard_name, metrics, severity, ai_summary)

    def get_memory_variables(self) -> dict:
        """LangChain-compatible interface stub."""
        return {"chat_history": ""}
