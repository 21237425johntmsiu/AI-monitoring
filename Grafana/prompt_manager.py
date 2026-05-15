"""Prompt manager for Grafana monitoring AI analysis."""

import os
from pathlib import Path

PROMPTS_DIR = Path(__file__).parent / "prompts"


def get_grafana_analysis_prompt():
    """Load the Grafana analysis prompt from prompts/grafana_analysis.md."""
    prompt_file = PROMPTS_DIR / "grafana_analysis.md"
    if not prompt_file.exists():
        raise FileNotFoundError(f"Prompt file not found: {prompt_file}")
    return prompt_file.read_text(encoding="utf-8")
