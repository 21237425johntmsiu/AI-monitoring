"""Targeted metric extraction chain.

Usage:
    chain = build_metric_chain()
    result = chain.invoke({"image_base64": b64, "metric_name": "batch_failed"})
"""

import base64

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda

from ..model import get_chat_model
from ..parsers.output_parsers import MetricExtraction, get_metric_parser


SYSTEM_PROMPT = """\
You are a precision metric extraction tool. Given a Kibana dashboard screenshot,
extract the specific metric requested. Return only the value and your confidence.

If the metric is not visible or cannot be determined, return value as "N/A"
and confidence as "low".

{format_instructions}"""

HUMAN_PROMPT = """\
Extract the metric "{metric_name}" from the attached dashboard screenshot.
Look carefully at all visible panels, numbers, charts, and tables."""


METRIC_EXTRACTION_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", SYSTEM_PROMPT),
        ("human", HUMAN_PROMPT),
    ]
)


def build_metric_chain():
    """Build an LCEL chain for targeted metric extraction.

    Returns:
        A Runnable that accepts {"image_base64": str, "metric_name": str}
        and returns a MetricExtraction pydantic model.
    """
    model = get_chat_model()
    parser = get_metric_parser()
    format_instructions = parser.get_format_instructions()

    def _invoke(inputs: dict) -> MetricExtraction:
        image_b64 = inputs["image_base64"]
        metric_name = inputs["metric_name"]

        system_text = SYSTEM_PROMPT.format(
            format_instructions=format_instructions
        )
        human_text = HUMAN_PROMPT.format(metric_name=metric_name)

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
                    {"type": "text", "text": human_text},
                ]
            ),
        ]

        response = model.invoke(messages)
        return parser.invoke(response)

    return RunnableLambda(_invoke)


def extract_metric(
    screenshot_path: str,
    metric_name: str,
) -> MetricExtraction:
    """Convenience function: read screenshot and extract a specific metric.

    Args:
        screenshot_path: Path to the PNG screenshot file.
        metric_name: Name of the metric to extract.

    Returns:
        MetricExtraction pydantic model with metric, value, confidence.
    """
    with open(screenshot_path, "rb") as f:
        image_b64 = base64.b64encode(f.read()).decode("utf-8")

    chain = build_metric_chain()
    return chain.invoke({"image_base64": image_b64, "metric_name": metric_name})
