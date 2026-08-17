"""Format and send CPP payment analysis reports."""

import json
import logging
import requests
from datetime import datetime
from typing import Any

from config import DINGTALK_WEBHOOK_URL, LOG_DIR

logger = logging.getLogger(__name__)

# Severity icons for DingTalk
SEVERITY_ICONS = {
    "normal": "✅",
    "low": "🟡",
    "medium": "🟠",
    "high": "🔴",
    "critical": "🚨",
    "unknown": "⚠️",
}


def format_report(
    metrics: dict[str, Any],
    ai_result: dict[str, Any],
) -> str:
    """Format metrics + AI analysis into a DingTalk markdown message.

    Parameters
    ----------
    metrics : dict
        Output from collector.collect_metrics()
    ai_result : dict
        Output from analyzer.analyze_with_ai()

    Returns
    -------
    str
        Markdown-formatted report text.
    """
    severity = ai_result.get("severity", "unknown")
    icon = SEVERITY_ICONS.get(severity, "⚠️")
    timestamp = metrics.get("timestamp", "?")

    lines = [
        f"## {icon} CPP 支付分析报告",
        f"**时间**: {timestamp} HKT",
        f"**严重级别**: {severity.upper()}",
        "",
        "### 支付流程",
        f"- orderPay 发起: **{metrics.get('orderpay', 0)}**",
        f"- COMPLETED: **{metrics.get('completed', 0)}**",
        f"- REJECTED: **{metrics.get('rejected', 0)}**",
        f"- Pending 估算: **{metrics.get('pending', 0)}** ({metrics.get('pending_ratio', 0)*100:.1f}%)",
        f"- 卡住订单: **{metrics.get('stuck_orders', 0)}**",
        "",
        "### 错误码",
    ]

    errs = metrics.get("errors", {})
    lines.append(f"- 12005124 (渠道错误): **{errs.get('12005124', 0)}**")
    hourly_12 = errs.get("12005124_hourly", [])
    if hourly_12:
        trend = " → ".join(f"{h['hour']}:{h['count']}" for h in hourly_12[-6:])
        lines.append(f"  - 趋势: {trend}")

    lines.append(f"- 00000901 (网关异常): **{errs.get('00000901', 0)}**")
    lines.append(f"- EOD LIMIT: **{errs.get('eod_limit_reached', 0)}**")

    comp = metrics.get("compensate", {})
    lines.extend([
        "",
        "### 补偿任务",
        f"- 总计: **{comp.get('total', 0)}** (已完成: {comp.get('final_state', 0)})",
    ])
    hourly_c = comp.get("hourly", [])
    if hourly_c:
        trend = " → ".join(f"{h['hour']}:{h['count']}" for h in hourly_c[-6:])
        lines.append(f"  - 趋势: {trend}")

    pe = metrics.get("payment_errors", {})
    lines.extend([
        "",
        "### 系统错误",
        f"- sscp-payment ERROR: **{pe.get('total', 0)}**",
    ])

    # AI analysis section
    if "error" not in ai_result:
        lines.extend([
            "",
            "### AI 分析",
            f"**摘要**: {ai_result.get('summary', 'N/A')}",
            f"**趋势**: {ai_result.get('trend', 'N/A')}",
        ])

        root_cause = ai_result.get("root_cause", "")
        if root_cause:
            lines.append(f"**根因**: {root_cause}")

        risk = ai_result.get("risk_assessment", "")
        if risk:
            lines.append(f"**风险**: {risk}")

        findings = ai_result.get("findings", [])
        if findings:
            lines.append("**发现**:")
            for f in findings:
                lines.append(f"- {f}")

        recs = ai_result.get("recommendations", [])
        if recs:
            lines.append("**建议**:")
            for r in recs:
                lines.append(f"- {r}")

    return "\n".join(lines)


def save_report(report_text: str, metrics: dict, ai_result: dict) -> str:
    """Save report to logs directory.

    Returns the log file path.
    """
    now = datetime.now()
    log_file = LOG_DIR / f"payment_report_{now.strftime('%Y%m%d_%H%M%S')}.txt"
    with open(log_file, "w") as f:
        f.write(report_text)
        f.write("\n\n--- RAW METRICS ---\n")
        f.write(json.dumps(metrics, indent=2, ensure_ascii=False))
        f.write("\n\n--- AI RESULT ---\n")
        f.write(json.dumps(ai_result, indent=2, ensure_ascii=False))
    logger.info("Report saved: %s", log_file)
    return str(log_file)


def send_dingtalk(report_text: str, severity: str = "normal") -> bool:
    """Send report to DingTalk via webhook.

    Parameters
    ----------
    report_text : str
        Markdown-formatted report.
    severity : str
        Severity level for @all decision.

    Returns
    -------
    bool
        True if sent successfully.
    """
    if not DINGTALK_WEBHOOK_URL:
        logger.warning("DINGTALK_WEBHOOK_URL not configured, skipping send")
        return False

    title = f"CPP Payment Report [{severity.upper()}]"
    payload = {
        "msgtype": "markdown",
        "markdown": {
            "title": title,
            "text": report_text,
        },
        "at": {
            "isAtAll": severity in ("high", "critical"),
        },
    }

    try:
        resp = requests.post(
            DINGTALK_WEBHOOK_URL,
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=15,
        )
        if resp.status_code == 200:
            result = resp.json()
            if result.get("errcode") == 0:
                logger.info("DingTalk report sent successfully")
                return True
            else:
                logger.error("DingTalk error: %s", result)
        else:
            logger.error("DingTalk HTTP %d: %s", resp.status_code, resp.text[:200])
    except Exception as e:
        logger.error("DingTalk send failed: %s", e)

    return False
