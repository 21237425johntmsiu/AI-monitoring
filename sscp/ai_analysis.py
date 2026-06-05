"""AI Analysis Module for SSCP Dashboard Screenshots.

Uses OpenAI-compatible DashScope API for multimodal analysis.
"""

import json
import os
import sys
import base64

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dashscope_config import get_dashscope_client, DASHSCOPE_VISION_MODEL, DASHSCOPE_API_KEY as _API_KEY

client = get_dashscope_client() if _API_KEY else None


from prompt_manager import get_sscp_dashboard_prompt


def analyze_dashboard_with_ai(screenshot_path, analysis_type="sscp_dashboard"):
    """Use DashScope multimodal model to analyze dashboard screenshot."""
    if not client:
        return {"error": "DASHSCOPE_API_KEY not configured", "raw": ""}

    if not os.path.exists(screenshot_path):
        return {"error": f"Screenshot file not found: {screenshot_path}", "raw": ""}

    prompt_type_map = {
        "sscp_dashboard": "sscp_dashboard",
    }

    prompt_name = prompt_type_map.get(analysis_type, "sscp_dashboard")

    try:
        from prompt_manager import prompt_manager
        prompt = prompt_manager.load_prompt(prompt_name)
    except FileNotFoundError:
        prompt = get_sscp_dashboard_prompt()



    with open(screenshot_path, "rb") as f:
        image_base64 = base64.b64encode(f.read()).decode("utf-8")

    messages = [
        {
            "role": "user",
            "content": [
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{image_base64}"},
                },
                {"type": "text", "text": prompt},
            ],
        }
    ]

    completion = client.chat.completions.create(
        model=DASHSCOPE_VISION_MODEL,
        messages=messages,
    )

    output = completion.choices[0].message.content
    start = output.find("{")
    end = output.rfind("}") + 1
    if start != -1 and end != 0:
        return json.loads(output[start:end])
    else:
        return {"error": "No JSON found in AI response", "raw": output}


def analyze_multiple_dashboards_with_ai(screenshot_paths, analysis_type="sscp_dashboard"):
    """Analyze multiple dashboard screenshots and return combined results."""
    results = {}

    for dashboard_name, screenshot_path in screenshot_paths.items():
        print(f"Analyzing {dashboard_name} dashboard...")
        result = analyze_dashboard_with_ai(screenshot_path, analysis_type)
        results[dashboard_name] = result

    return results
