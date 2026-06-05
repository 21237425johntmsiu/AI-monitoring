"""Trend analysis chain - uses memory context for historical comparison.

Usage:
    chain = build_trend_chain()
    result = chain.invoke({
        "image_base64": b64,
        "memory_context": "...",
        "dashboard_name": "scheduled_job",
    })
"""

import base64

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableLambda

from ..model import get_chat_model
from ..parsers.output_parsers import (
    JobAnalysis,
    DashboardAnalysis,
    get_job_parser,
    get_dashboard_parser,
)
from ..prompts.trend_analysis import TREND_ANALYSIS_PROMPT
from ..memory.chat_memory import ChatMemory


def build_trend_chain(analysis_type: str = "scheduled_job"):
    """Build an LCEL chain for trend analysis with memory context.

    This chain injects historical analysis records (from the JSONL store)
    into the prompt so the LLM can compare current metrics against history.

    Args:
        analysis_type: "scheduled_job" or "app_dashboard"

    Returns:
        A Runnable that accepts:
            {
                "image_base64": str,
                "memory_context": str,  # pre-formatted history string
                "dashboard_name": str,  # optional, used to auto-load if memory_context empty
            }
        and returns a JobAnalysis or DashboardAnalysis pydantic model.
    """
    model = get_chat_model()

    if analysis_type == "scheduled_job":
        parser = get_job_parser()
    else:
        parser = get_dashboard_parser()

    format_instructions = parser.get_format_instructions()

    def _invoke(inputs: dict):
        image_b64 = inputs["image_base64"]
        memory_context = inputs.get("memory_context", "")

        # If memory_context not provided, try to load it automatically
        if not memory_context:
            dashboard_name = inputs.get("dashboard_name", analysis_type)
            chat_memory = ChatMemory()
            memory_context = chat_memory.get_context_string(dashboard_name)

        # Build the system prompt with memory context
        system_text = TREND_ANALYSIS_PROMPT.format_messages(
            memory_context=memory_context
        )[0].content

        # Append format instructions
        system_text += f"\n\n{format_instructions}"

        messages = [
            SystemMessage(content=system_text),
            HumanMessage(
                content=[
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{image_b64}"
                        },
                    },
                    {
                        "type": "text",
                        "text": (
                            "Analyze the attached dashboard screenshot in the context "
                            "of the historical data above. Compare current metrics to "
                            "recent history and assess trends."
                        ),
                    },
                ]
            ),
        ]

        response = model.invoke(messages)
        return parser.invoke(response)

    return RunnableLambda(_invoke)


def analyze_with_trends(
    screenshot_path: str,
    dashboard_name: str,
    analysis_type: str = "scheduled_job",
) -> JobAnalysis | DashboardAnalysis:
    """Convenience: analyze a screenshot with full trend context.

    Loads memory from the JSONL store, builds the trend chain, and invokes.

    Args:
        screenshot_path: Path to the PNG screenshot.
        dashboard_name: Name of the dashboard (for memory lookup).
        analysis_type: "scheduled_job" or "app_dashboard".

    Returns:
        Parsed pydantic model with trend-aware analysis.
    """
    with open(screenshot_path, "rb") as f:
        image_b64 = base64.b64encode(f.read()).decode("utf-8")

    chat_memory = ChatMemory()
    memory_context = chat_memory.get_context_string(dashboard_name)

    chain = build_trend_chain(analysis_type)
    return chain.invoke(
        {
            "image_base64": image_b64,
            "memory_context": memory_context,
            "dashboard_name": dashboard_name,
        }
    )
