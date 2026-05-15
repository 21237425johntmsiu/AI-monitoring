"""AI Analysis Module for Grafana K8s Dashboard Screenshots."""

import base64
import os

from openai import OpenAI
from prompt_manager import get_grafana_analysis_prompt

# Initialize OpenAI-compatible client for DashScope
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE2_API_KEY", "") or os.getenv("DASHSCOPE_API_KEY", "")

if DASHSCOPE_API_KEY:
    client = OpenAI(
        api_key=DASHSCOPE_API_KEY,
        base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
    )
else:
    client = None


def _encode_image(screenshot_path):
    """Read and encode image to base64 for multimodal API."""
    with open(screenshot_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def analyze_screenshot(screenshot_path):
    """Use DashScope multimodal model to analyze Grafana dashboard screenshot.

    Returns the raw text analysis from the AI.
    """
    if not client:
        return {"error": "DASHSCOPE2_API_KEY not configured", "raw": ""}

    if not os.path.exists(screenshot_path):
        return {"error": f"Screenshot file not found: {screenshot_path}", "raw": ""}

    try:
        prompt = get_grafana_analysis_prompt()
    except FileNotFoundError:
        prompt = (
            "Analyze this Grafana Kubernetes dashboard screenshot. "
            "Describe the metrics, trends, top consumers, and any anomalies. "
            "Provide an overall health assessment."
        )

    image_b64 = _encode_image(screenshot_path)
    messages = [
        {
            "role": "user",
            "content": [
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{image_b64}",
                    },
                },
                {
                    "type": "text",
                    "text": prompt,
                },
            ],
        },
    ]

    try:
        completion = client.chat.completions.create(
            model="qwen3.5-flash",
            messages=messages,
            timeout=25,  # max 25 seconds for the API call
        )
        return {"analysis": completion.choices[0].message.content, "source": "ai"}
    except Exception as e:
        error_detail = f"{type(e).__name__}: {str(e)}"
        if hasattr(e, 'status_code'):
            error_detail += f" (HTTP {e.status_code})"
        if hasattr(e, 'response') and hasattr(e.response, 'text'):
            error_detail += f" Response: {e.response.text[:500]}"
        return {"error": f"AI API exception: {error_detail}", "raw": ""}
