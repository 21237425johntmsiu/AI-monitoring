"""AI Analysis Module for Dashboard Screenshots.

Uses OpenAI-compatible DashScope API for multimodal analysis.
"""

import json
import os
import re
from openai import OpenAI


def _load_dashscope2_api_key():
    """Load DASHSCOPE2_API_KEY from ~/.bashrc (source of truth), fallback to env."""
    bashrc = os.path.expanduser("~/.bashrc")
    if os.path.exists(bashrc):
        with open(bashrc, "r") as f:
            for line in f:
                m = re.search(r'export\s+DASHSCOPE2_API_KEY=["\']?([^"\'\s]+)["\']?', line)
                if m:
                    return m.group(1)
    return os.getenv("DASHSCOPE2_API_KEY")


def _get_client():
    """Create OpenAI client with DashScope international endpoint."""
    api_key = _load_dashscope2_api_key()
    if not api_key:
        raise ValueError("DASHSCOPE2_API_KEY not configured")
    return OpenAI(
        api_key=api_key,
        base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
    )


from prompt_manager import get_dashboard_analysis_prompt, format_prompt


def analyze_dashboard_with_ai(screenshot_path, analysis_type="standard"):
    """Use DashScope multimodal model to analyze dashboard screenshot"""
    api_key = _load_dashscope2_api_key()
    if not api_key:
        return {"error": "DASHSCOPE2_API_KEY not configured", "raw": ""}

    if not os.path.exists(screenshot_path):
        return {"error": f"Screenshot file not found: {screenshot_path}", "raw": ""}

    prompt_type_map = {
        "detailed": "detailed_dashboard_analysis_prompt",
        "scheduled_job": "sscp_scheduled_job",
        "app_dashboard": "sscp_app_dashboard",
        "standard": "sscp_scheduled_job",
    }

    prompt_name = prompt_type_map.get(analysis_type, "sscp_scheduled_job")

    try:
        from prompt_manager import prompt_manager
        prompt = prompt_manager.load_prompt(prompt_name)
    except FileNotFoundError:
        prompt = get_dashboard_analysis_prompt()

    client = _get_client()

    with open(screenshot_path, "rb") as f:
        import base64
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
        model="qwen3.5-flash",
        messages=messages,
    )

    output = completion.choices[0].message.content
    start = output.find("{")
    end = output.rfind("}") + 1
    if start != -1 and end != 0:
        return json.loads(output[start:end])
    else:
        return {"error": "No JSON found in AI response", "raw": output}


def analyze_multiple_dashboards_with_ai(screenshot_paths, analysis_type="standard"):
    """Analyze multiple dashboard screenshots and return combined results"""
    results = {}

    for dashboard_name, screenshot_path in screenshot_paths.items():
        print(f"Analyzing {dashboard_name} dashboard...")
        result = analyze_dashboard_with_ai(screenshot_path, analysis_type)
        results[dashboard_name] = result

    return results


def extract_specific_metric(screenshot_path, metric_name):
    """Extract specific metric from dashboard using targeted analysis."""
    from prompt_manager import get_specific_metric_prompt

    try:
        prompt = get_specific_metric_prompt(metric_name)
    except FileNotFoundError:
        prompt = f"""Focus specifically on extracting the value for {metric_name} from this dashboard screenshot.
        Return ONLY the numerical value or 'N/A' if not visible, Use Chinese to answer:"""

    api_key = _load_dashscope2_api_key()
    if not api_key:
        return {"error": "DASHSCOPE2_API_KEY not configured", "raw": ""}

    if not os.path.exists(screenshot_path):
        return {"error": f"Screenshot file not found: {screenshot_path}", "raw": ""}

    client = _get_client()

    with open(screenshot_path, "rb") as f:
        import base64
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
        model="qwen3.5-flash",
        messages=messages,
    )

    output = completion.choices[0].message.content
    return {"metric": metric_name, "value": output.strip()}
