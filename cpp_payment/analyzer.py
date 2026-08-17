"""AI analysis of CPP payment metrics using DashScope (Qwen)."""

import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是 SSCP CPP 支付系统的运维分析专家。
你的职责是分析支付监控数据，识别异常、评估风险等级、提供根因判断和建议。

分析维度：
1. 支付成功率：orderPay vs COMPLETED 的差距
2. 错误码趋势：12005124（渠道中间错误）、00000901（网关异常）
3. 补偿任务：compensateTask 数量和完成率
4. Pending 积压：未完成的支付比例
5. EOD 风险：是否有订单可能因日终截止被拒绝

输出格式（严格JSON）：
{
  "summary": "一句话总结当前状态",
  "severity": "normal|low|medium|high|critical",
  "findings": ["发现1", "发现2", ...],
  "root_cause": "最可能的根因分析",
  "risk_assessment": "风险评估说明",
  "recommendations": ["建议1", "建议2", ...],
  "trend": "improving|stable|degrading"
}

请用中文回答。"""


def analyze_with_ai(metrics: dict[str, Any]) -> dict[str, Any]:
    """Send metrics to AI for analysis.

    Parameters
    ----------
    metrics : dict
        Output from collector.collect_metrics()

    Returns
    -------
    dict
        AI analysis result with keys: summary, severity, findings,
        root_cause, risk_assessment, recommendations, trend
    """
    from config import DASHSCOPE_API_KEY, DASHSCOPE_BASE_URL, LLM_MODEL, LLM_TIMEOUT

    if not DASHSCOPE_API_KEY:
        logger.warning("DASHSCOPE_API_KEY not set, skipping AI analysis")
        return {"error": "API key not configured", "severity": "unknown"}

    try:
        from openai import OpenAI
    except ImportError:
        logger.warning("openai package not installed, skipping AI analysis")
        return {"error": "openai package not installed", "severity": "unknown"}

    client = OpenAI(api_key=DASHSCOPE_API_KEY, base_url=DASHSCOPE_BASE_URL)

    # Prepare the metrics summary for the AI
    user_msg = _format_metrics_for_ai(metrics)

    logger.info("Sending metrics to AI model: %s", LLM_MODEL)
    try:
        response = client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
            ],
            temperature=0.1,
            timeout=LLM_TIMEOUT,
        )
        raw = response.choices[0].message.content
        logger.info("AI response received (%d chars)", len(raw))
        return _parse_ai_response(raw)
    except Exception as e:
        logger.error("AI analysis failed: %s", e)
        return {"error": str(e), "severity": "unknown", "raw": raw if 'raw' in dir() else ""}


def _format_metrics_for_ai(metrics: dict[str, Any]) -> str:
    """Format metrics into a readable text for the AI prompt."""
    lines = [
        "以下是今天 CPP 支付系统的监控数据，请分析：",
        "",
        f"时间范围: {metrics.get('time_range', {}).get('gte', '?')} ~ now",
        f"查询时间: {metrics.get('timestamp', '?')} HKT",
        "",
        "== 支付流程 ==",
        f"  orderPay 发起: {metrics.get('orderpay', 0)}",
        f"  COMPLETED: {metrics.get('completed', 0)}",
        f"  REJECTED: {metrics.get('rejected', 0)}",
        f"  OPEN (顶层): {metrics.get('open_count', 0)}",
        f"  卡住订单 (OPEN无COMPLETED): {metrics.get('stuck_orders', 0)}",
        f"  Pending 估算: {metrics.get('pending', 0)} ({metrics.get('pending_ratio', 0)*100:.1f}%)",
        "",
        "== 错误码 ==",
    ]
    errs = metrics.get("errors", {})
    lines.append(f"  12005124 (渠道中间错误): {errs.get('12005124', 0)}")

    # Add hourly trend for 12005124
    hourly_12 = errs.get("12005124_hourly", [])
    if hourly_12:
        trend_str = " -> ".join(f"{h['hour']}:{h['count']}" for h in hourly_12)
        lines.append(f"  12005124 趋势: {trend_str}")

    lines.append(f"  00000901 (网关异常): {errs.get('00000901', 0)}")
    hourly_9 = errs.get("00000901_hourly", [])
    if hourly_9:
        trend_str = " -> ".join(f"{h['hour']}:{h['count']}" for h in hourly_9)
        lines.append(f"  00000901 趋势: {trend_str}")

    lines.append(f"  EOD LIMIT REACHED: {errs.get('eod_limit_reached', 0)}")
    lines.append("")
    lines.append("== 补偿任务 ==")
    comp = metrics.get("compensate", {})
    lines.append(f"  总计: {comp.get('total', 0)}")
    lines.append(f"  已结束: {comp.get('final_state', 0)}")
    hourly_c = comp.get("hourly", [])
    if hourly_c:
        trend_str = " -> ".join(f"{h['hour']}:{h['count']}" for h in hourly_c)
        lines.append(f"  趋势: {trend_str}")

    lines.append("")
    lines.append("== 系统错误 ==")
    pe = metrics.get("payment_errors", {})
    lines.append(f"  sscp-payment ERROR: {pe.get('total', 0)}")
    hourly_pe = pe.get("hourly", [])
    if hourly_pe:
        trend_str = " -> ".join(f"{h['hour']}:{h['count']}" for h in hourly_pe)
        lines.append(f"  趋势: {trend_str}")

    lines.append("")
    lines.append("== orderPay 按小时 ==")
    op_hourly = metrics.get("hourly", {}).get("orderpay", [])
    if op_hourly:
        trend_str = " -> ".join(f"{h['hour']}:{h['count']}" for h in op_hourly)
        lines.append(f"  {trend_str}")

    return "\n".join(lines)


def _parse_ai_response(raw: str) -> dict[str, Any]:
    """Parse AI response, extracting JSON if wrapped in text."""
    # Try direct JSON parse
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    # Try extracting JSON from markdown code block
    import re
    json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', raw, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except json.JSONDecodeError:
            pass

    # Try finding JSON object boundaries
    start = raw.find("{")
    end = raw.rfind("}") + 1
    if start != -1 and end > start:
        try:
            return json.loads(raw[start:end])
        except json.JSONDecodeError:
            pass

    # Fallback: return raw text
    return {
        "error": "Failed to parse AI response as JSON",
        "severity": "unknown",
        "raw": raw,
        "summary": raw[:200] if raw else "No response",
    }
