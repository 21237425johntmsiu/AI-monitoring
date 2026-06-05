"""AI Analysis Module for Zabbix Dashboard Screenshots.

Contains the AI analysis logic for Zabbix dashboard and problem analysis.
"""

import json
import os
import sys
import base64

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dashscope_config import get_dashscope_client, DASHSCOPE_VISION_MODEL, DASHSCOPE_API_KEY as _API_KEY

client = get_dashscope_client() if _API_KEY else None

from prompt_manager import get_dashboard_analysis_prompt, format_prompt


def _encode_image(image_path):
    """Encode image file as base64 data URI."""
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")
    ext = os.path.splitext(image_path)[1].lower()
    mime_map = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
    mime = mime_map.get(ext, "image/png")
    return f"data:{mime};base64,{b64}"


def analyze_dashboard_with_ai(screenshot_path, analysis_type="zabbix_problems"):
    """Use DashScope multimodal model to analyze dashboard screenshot."""
    if not os.path.exists(screenshot_path):
        return {"error": f"Screenshot file not found: {screenshot_path}", "raw": ""}

    prompt_type_map = {
        "zabbix_problems": "zabbix_problems",
        "zabbix_severity": "zabbix_severity",
        "zabbix_graph_analysis": "zabbix_graph_analysis",
    }

    prompt_name = prompt_type_map.get(analysis_type, "zabbix_problems")

    try:
        from prompt_manager import prompt_manager
        prompt = prompt_manager.load_prompt(prompt_name)
    except FileNotFoundError:
        prompt = get_dashboard_analysis_prompt()

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": _encode_image(screenshot_path)}},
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


def analyze_charts_with_ai(chart_screenshots):
    """Analyze multiple chart screenshots and return combined text analysis."""
    valid_charts = [(label, path) for label, path in chart_screenshots if os.path.exists(path)]
    if not valid_charts:
        return {"error": "No valid chart screenshots provided"}

    chart_labels = "\n".join([f"- {label}" for label, _ in valid_charts])

    prompt = f"""You are a Zabbix monitoring expert. Analyze the following {len(valid_charts)} chart screenshots from Zabbix monitoring system.

Charts provided:
{chart_labels}

For each chart:
1. Identify what metric it shows (CPU, memory, network, disk, etc.)
2. Describe the trend (stable, increasing, decreasing, spiking, etc.)
3. Note any anomalies or concerning patterns
4. Give a brief health assessment

Provide your analysis in Chinese. Be concise but thorough."""

    content_items = [
        {"type": "image_url", "image_url": {"url": _encode_image(path)}}
        for _, path in valid_charts
    ]
    content_items.append({"type": "text", "text": prompt})

    messages = [
        {
            "role": "user",
            "content": content_items,
        }
    ]

    completion = client.chat.completions.create(
        model=DASHSCOPE_VISION_MODEL,
        messages=messages,
    )

    return {"text": completion.choices[0].message.content}


def analyze_multiple_dashboards_with_ai(screenshot_paths, analysis_type="zabbix_problems"):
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

    if not os.path.exists(screenshot_path):
        return {"error": f"Screenshot file not found: {screenshot_path}", "raw": ""}

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": _encode_image(screenshot_path)}},
                {"type": "text", "text": prompt},
            ],
        }
    ]

    completion = client.chat.completions.create(
        model=DASHSCOPE_VISION_MODEL,
        messages=messages,
    )

    return {"metric": metric_name, "value": completion.choices[0].message.content.strip()}
