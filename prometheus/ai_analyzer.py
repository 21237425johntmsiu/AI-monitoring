"""DashScope AI analysis of Prometheus alert data via OpenAI-compatible API."""

import json
import os

from openai import OpenAI

DASHSCOPE2_API_KEY = os.getenv("DASHSCOPE2_API_KEY", "")

client = OpenAI(
    api_key=DASHSCOPE2_API_KEY,
    base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
)


def call_ai(prompt):
    """Call DashScope via OpenAI-compatible API.

    Args:
        prompt: The analysis prompt string

    Returns:
        str: AI response text

    Raises:
        Exception if API call fails
    """
    if not DASHSCOPE2_API_KEY:
        raise Exception("DASHSCOPE2_API_KEY not set")

    completion = client.chat.completions.create(
        model="qwen3.5-flash",
        messages=[{"role": "user", "content": prompt}],
    )

    return completion.choices[0].message.content


def build_prompt(alert_report, target_report, metrics):
    """Build the analysis prompt from alert/target/metrics data."""
    alert_lines = []
    for alert in alert_report.get("active_alerts", []):
        name = alert["name"]
        state = alert["state"]
        severity = alert["severity"]
        instance = alert.get("instance", "N/A")
        value = alert.get("value", "N/A")
        ns = alert.get("namespace", "")
        pod = alert.get("pod", "")
        job = alert.get("job", "")

        loc_parts = []
        if ns:
            loc_parts.append(f"ns={ns}")
        if pod:
            loc_parts.append(f"pod={pod}")
        if job:
            loc_parts.append(f"job={job}")
        loc = " | ".join(loc_parts) if loc_parts else instance

        desc = alert.get("description", "") or alert.get("summary", "") or alert.get("message", "")

        line = f"- {name} (state={state}, severity={severity}, value={value})"
        if loc:
            line += f" [{loc}]"
        alert_lines.append(line)
        if desc:
            alert_lines.append(f"  Description: {desc[:200]}")

    down_lines = []
    for t in target_report.get("down_targets", []):
        down_lines.append(
            f"- {t['job']} @ {t['instance']} (error: {t.get('last_error', 'unknown')})"
        )

    offline_count = target_report.get("unhealthy_targets", 0)
    total_count = target_report.get("total_targets", 0)

    prompt = f"""You are a Prometheus monitoring expert. Analyze the following alerts and provide a concise report in Chinese.

ALERTS ({alert_report.get('total_active', 0)} active, overall: {alert_report.get('severity', 'NORMAL')}):
{chr(10).join(alert_lines) if alert_lines else "  No active alerts"}

TARGETS ({offline_count} offline out of {total_count}):
{chr(10).join(down_lines) if down_lines else "  All targets online"}

Return ONLY a valid JSON object with this exact structure:
{{
  "summary": "Brief description in Chinese, max 2 sentences",
  "severity": "NORMAL" | "WARNING" | "CRITICAL",
  "risk_level": "LOW" | "MEDIUM" | "HIGH" | "CRITICAL",
  "root_cause": "Brief root cause analysis in Chinese",
  "recommendations": ["Action 1", "Action 2", "Action 3"]
}}

If no issues found, set severity to NORMAL and risk_level to LOW."""

    return prompt


def parse_ai_response(text):
    """Parse AI response text into a structured dict.

    Extracts JSON from text that may contain surrounding text.

    Args:
        text: Raw AI response string

    Returns:
        dict or None if no valid JSON found
    """
    start = text.find("{")
    end = text.rfind("}") + 1
    if start == -1 or end == 0:
        return None

    try:
        return json.loads(text[start:end])
    except json.JSONDecodeError:
        return None


def rule_based_fallback(alert_report, target_report):
    """Generate analysis without AI using rule-based logic.

    Args:
        alert_report: Output from alert_checker
        target_report: Output from target_checker

    Returns:
        dict with same structure as AI analysis
    """
    severity = alert_report.get("severity", "NORMAL")
    down_count = target_report.get("unhealthy_targets", 0)
    active_count = alert_report.get("total_active", 0)

    if severity == "CRITICAL" or down_count > 0:
        risk_level = "CRITICAL"
    elif severity == "WARNING" or active_count > 3:
        risk_level = "HIGH"
    elif active_count > 0:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    recommendations = []
    affected = set()

    for alert in alert_report.get("active_alerts", []):
        name = alert.get("name", "").lower()
        if "etcd" in name:
            affected.add("etcd")
            recommendations.append("Check etcd cluster health and network connectivity")
        if "kafka" in name:
            affected.add("kafka")
            recommendations.append("Check Kafka broker status and disk usage")
        if "istio" in name:
            affected.add("istio")
            recommendations.append("Check Istio sidecar resource usage")
        if "kube" in name or "kubelet" in name:
            affected.add("kubernetes")
            recommendations.append("Check Kubernetes control plane components")

    for t in target_report.get("down_targets", []):
        affected.add(t.get("job", "unknown"))
        recommendations.append(
            f"Investigate down target: {t.get('job')} @ {t.get('instance')}"
        )

    if not recommendations:
        recommendations = ["No action required - all systems normal"]

    summary = f"{active_count} active alerts, {down_count} down targets"

    return {
        "summary": summary,
        "severity": severity,
        "root_cause": "Rule-based analysis (AI unavailable)",
        "recommendations": list(set(recommendations)),
        "risk_level": risk_level,
        "affected_services": sorted(affected),
        "source": "fallback",
    }


def analyze_alerts(alert_report, target_report, metrics):
    """Main entry point: send alert data to AI for analysis.

    Falls back to rule-based analysis if AI fails.

    Args:
        alert_report: Output from alert_checker.check_alerts()
        target_report: Output from target_checker.check_targets()
        metrics: Output from metrics_query.query_predefined_metrics()

    Returns:
        dict with keys: summary, severity, root_cause, recommendations, risk_level, affected_services
    """
    prompt = build_prompt(alert_report, target_report, metrics)

    try:
        response_text = call_ai(prompt)
        parsed = parse_ai_response(response_text)
        if parsed:
            parsed["source"] = "ai"
            return parsed
        raise Exception("AI response was not valid JSON")
    except Exception as e:
        print(f"AI analysis failed ({e}), using rule-based fallback")
        return rule_based_fallback(alert_report, target_report)
