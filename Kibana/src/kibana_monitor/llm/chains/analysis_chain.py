"""LCEL chain for dashboard image analysis (scheduled jobs & app dashboard).

Usage:
    chain = build_analysis_chain("scheduled_job")
    result = chain.invoke({"image_base64": b64_string})
"""

import base64
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableLambda

from ..model import get_chat_model
from ..parsers.output_parsers import (
    JobAnalysis,
    DashboardAnalysis,
    get_job_parser,
    get_dashboard_parser,
)
from ..prompts.scheduled_job import SCHEDULED_JOB_PROMPT
from ..prompts.app_dashboard import APP_DASHBOARD_PROMPT


AnalysisType = Literal["scheduled_job", "app_dashboard"]


def _build_image_message(image_b64: str, text: str) -> HumanMessage:
    """Construct a multimodal HumanMessage with base64 image + text."""
    return HumanMessage(
        content=[
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{image_b64}"},
            },
            {"type": "text", "text": text},
        ]
    )


def build_analysis_chain(
    analysis_type: AnalysisType = "scheduled_job",
):
    """Build an LCEL chain: prompt | model | parser for dashboard image analysis.

    Args:
        analysis_type: "scheduled_job" or "app_dashboard"

    Returns:
        A Runnable that accepts {"image_base64": str} and returns a
        JobAnalysis or DashboardAnalysis pydantic model.
    """
    model = get_chat_model()

    if analysis_type == "scheduled_job":
        parser = get_job_parser()
        prompt_template = SCHEDULED_JOB_PROMPT
    else:
        parser = get_dashboard_parser()
        prompt_template = APP_DASHBOARD_PROMPT

    format_instructions = parser.get_format_instructions()

    def _prepare_messages(inputs: dict) -> list:
        """Prepare the message list with image + formatted prompt."""
        image_b64 = inputs["image_base64"]

        # Format the system prompt with format_instructions
        system_text = prompt_template.format_messages(
            format_instructions=format_instructions
        )[0].content

        human_msg = _build_image_message(
            image_b64,
            "Analyze the attached dashboard screenshot and return structured JSON.",
        )

        return [
            SystemMessage(content=system_text),
            human_msg,
        ]

    def _invoke_with_image(inputs: dict):
        """Full chain: prepare messages -> call model -> parse output."""
        messages = _prepare_messages(inputs)
        response = model.invoke(messages)
        return parser.invoke(response)

    return RunnableLambda(_invoke_with_image)


def analyze_screenshot(
    screenshot_path: str,
    analysis_type: AnalysisType = "scheduled_job",
) -> JobAnalysis | DashboardAnalysis:
    """Convenience function: read a screenshot file and run the analysis chain.

    Args:
        screenshot_path: Path to the PNG screenshot file.
        analysis_type: "scheduled_job" or "app_dashboard"

    Returns:
        Parsed pydantic model (JobAnalysis or DashboardAnalysis).
    """
    with open(screenshot_path, "rb") as f:
        image_b64 = base64.b64encode(f.read()).decode("utf-8")

    chain = build_analysis_chain(analysis_type)
    return chain.invoke({"image_base64": image_b64})
