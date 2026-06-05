"""Pydantic output models and parsers for LLM responses."""

from typing import Optional
from pydantic import BaseModel, Field
from langchain_core.output_parsers import PydanticOutputParser


# ---------------------------------------------------------------------------
# Scheduled Job Analysis
# ---------------------------------------------------------------------------

class JobAnalysis(BaseModel):
    """Structured result from SSCP Scheduled Job dashboard analysis."""

    schedule_success_count: int = Field(
        default=0, description="Total successful scheduled jobs"
    )
    batch_failed: int = Field(default=0, description="SSCP Batch - Failed count")
    batch_timeout: int = Field(default=0, description="SSCP Batch - Timeout count")
    batch_not_execute: int = Field(
        default=0, description="SSCP Batch - Not Execute on Time count"
    )
    total_abnormal_jobs: int = Field(
        default=0, description="Sum of failed + timeout + not_execute"
    )
    top_failed_job: Optional[str] = Field(
        default=None, description="jobName with most failures"
    )
    top_failed_job_count: int = Field(
        default=0, description="Failure count of top_failed_job"
    )
    timeout_job: Optional[str] = Field(
        default=None, description="jobName causing timeouts"
    )
    timeout_count: int = Field(default=0, description="Number of timeouts")
    severity: str = Field(
        default="NORMAL",
        description="NORMAL, WARNING, or CRITICAL",
    )
    abnormalities: list[str] = Field(
        default_factory=list,
        description="List of specific issues found, in Chinese",
    )
    notes: str = Field(
        default="", description="One-line status summary in Chinese"
    )


# ---------------------------------------------------------------------------
# App Dashboard Analysis
# ---------------------------------------------------------------------------

class APIEndpoint(BaseModel):
    """Single row from the API endpoint table."""

    path: str = Field(description="API path")
    request_count: int = Field(default=0, description="Total requests")
    success_count: int = Field(default=0, description="Successful requests")
    fail_count: int = Field(default=0, description="Failed requests")
    fail_rate: str = Field(default="0%", description="Failure rate as percentage string")
    process_time_ms: int = Field(default=0, description="Process time in milliseconds")


class DashboardAnalysis(BaseModel):
    """Structured result from SSCP App Dashboard analysis."""

    key_metrics: dict[str, str | int | float] = Field(
        default_factory=dict,
        description="Panel title -> value mapping for all visible large-number metrics",
    )
    api_endpoints: list[APIEndpoint] = Field(
        default_factory=list,
        description="All visible API endpoint rows from the table",
    )
    no_results_panels: list[str] = Field(
        default_factory=list,
        description="Titles of panels showing 'No results found'",
    )
    severity: str = Field(
        default="NORMAL",
        description="NORMAL, WARNING, or CRITICAL",
    )
    abnormalities: list[str] = Field(
        default_factory=list,
        description="Specific issues found, in Chinese",
    )
    notes: str = Field(
        default="", description="One-line status summary in Chinese"
    )


# ---------------------------------------------------------------------------
# Metric Extraction
# ---------------------------------------------------------------------------

class MetricExtraction(BaseModel):
    """Result of targeted metric extraction."""

    metric: str = Field(description="Name of the metric requested")
    value: str = Field(description="Extracted value or 'N/A' if not visible")
    confidence: str = Field(
        default="high",
        description="Confidence level: high, medium, low",
    )


# ---------------------------------------------------------------------------
# Parser factories
# ---------------------------------------------------------------------------

def get_job_parser() -> PydanticOutputParser:
    """Return a PydanticOutputParser for JobAnalysis."""
    return PydanticOutputParser(pydantic_object=JobAnalysis)


def get_dashboard_parser() -> PydanticOutputParser:
    """Return a PydanticOutputParser for DashboardAnalysis."""
    return PydanticOutputParser(pydantic_object=DashboardAnalysis)


def get_metric_parser() -> PydanticOutputParser:
    """Return a PydanticOutputParser for MetricExtraction."""
    return PydanticOutputParser(pydantic_object=MetricExtraction)
