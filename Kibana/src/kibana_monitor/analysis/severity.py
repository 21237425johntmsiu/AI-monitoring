"""Severity threshold logic for Kibana dashboard metrics.

Determines CRITICAL / WARNING / NORMAL based on extracted DOM metrics
and configurable thresholds from config.dashboards.THRESHOLDS.
"""

from __future__ import annotations

import enum
import logging
from dataclasses import dataclass, field
from typing import Any

from ..config import THRESHOLDS

logger = logging.getLogger(__name__)


class Severity(str, enum.Enum):
    """Alert severity levels."""

    CRITICAL = "CRITICAL"
    WARNING = "WARNING"
    NORMAL = "NORMAL"
    UNKNOWN = "UNKNOWN"
    SYSTEM_ERROR = "SYSTEM_ERROR"


@dataclass
class Abnormality:
    """A single detected abnormality."""

    type: str
    value: Any
    threshold: Any
    message: str


@dataclass
class SeverityResult:
    """Result of severity evaluation."""

    severity: Severity
    abnormalities: list[Abnormality] = field(default_factory=list)
    values: dict[str, Any] = field(default_factory=dict)

    @property
    def abnormality_messages(self) -> list[str]:
        return [a.message for a in self.abnormalities]


def calculate_severity(
    metrics: dict[str, Any],
    thresholds: dict[str, Any] | None = None,
) -> SeverityResult:
    """Evaluate extracted metrics against thresholds and return severity.

    Parameters
    ----------
    metrics : dict
        Extracted DOM metrics with keys like ``batch_failed``,
        ``batch_timeout``, ``batch_not_execute``, ``schedule_success_count``.
    thresholds : dict, optional
        Override default ``THRESHOLDS`` from config.

    Returns
    -------
    SeverityResult
        Contains severity level, list of abnormalities, and normalised values.
    """
    th = thresholds or THRESHOLDS
    values: dict[str, Any] = {}
    abnormalities: list[Abnormality] = []

    # Normalise keys
    for k in (
        "batch_failed",
        "batch_timeout",
        "batch_not_execute",
        "schedule_success_count",
    ):
        values[k] = metrics.get(k, 0)

    values["table_rows"] = metrics.get("table_rows", 0)

    failed = values["batch_failed"]
    timeout = values["batch_timeout"]
    not_exec = values["batch_not_execute"]
    values["total_abnormal_jobs"] = failed + timeout + not_exec

    # --- Threshold checks ---
    failed_threshold = th.get("failed_jobs", 50)
    if failed > failed_threshold:
        abnormalities.append(
            Abnormality(
                type="HIGH_FAILED_JOBS",
                value=failed,
                threshold=failed_threshold,
                message=f"HIGH FAILED JOBS: {failed} (threshold: {failed_threshold})",
            )
        )
    elif failed > 0:
        abnormalities.append(
            Abnormality(
                type="LOW_FAILED_JOBS",
                value=failed,
                threshold=failed_threshold,
                message=f"FAILED JOBS: {failed} (within warning range 1-{failed_threshold})",
            )
        )

    timeout_threshold = th.get("timeout_jobs", 5)
    if timeout > timeout_threshold:
        abnormalities.append(
            Abnormality(
                type="TIMEOUT_JOBS",
                value=timeout,
                threshold=timeout_threshold,
                message=f"TIMEOUT JOBS: {timeout} (threshold: {timeout_threshold})",
            )
        )

    not_exec_threshold = th.get("not_execute_on_time", 0)
    if not_exec > not_exec_threshold:
        abnormalities.append(
            Abnormality(
                type="NOT_EXECUTE_ON_TIME",
                value=not_exec,
                threshold=not_exec_threshold,
                message=f"NOT EXECUTE ON TIME: {not_exec} (threshold: {not_exec_threshold})",
            )
        )

    # --- Severity determination ---
    abn_types = {a.type for a in abnormalities}
    if abn_types & {"TIMEOUT_JOBS", "NOT_EXECUTE_ON_TIME", "HIGH_FAILED_JOBS"}:
        severity = Severity.CRITICAL
    elif abnormalities:
        severity = Severity.WARNING
    else:
        severity = Severity.NORMAL

    result = SeverityResult(
        severity=severity,
        abnormalities=abnormalities,
        values=values,
    )
    logger.debug("Severity: %s (%d abnormalities)", severity.value, len(abnormalities))
    return result
