"""AI Analysis Module for 3PAR Dashboard and Alerts Screenshots."""

import json
import os
import base64
from openai import OpenAI

# Initialize OpenAI-compatible client for DashScope
client = OpenAI(
    api_key=os.getenv("DASHSCOPE2_API_KEY"),
    base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
)

# Import prompt manager
from prompt_manager import (
    get_dashboard_analysis_prompt,
    get_alerts_analysis_prompt,
    get_system_spec_context,
)


def _encode_image(screenshot_path):
    """Read and encode image to base64 for multimodal API."""
    with open(screenshot_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def _call_ai(messages):
    """Common AI call logic with JSON extraction."""
    try:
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
    except Exception as e:
        return {"error": f"AI API exception: {str(e)}"}


def _call_ai_text(prompt, system_data):
    """Call AI with text data (no image)."""
    messages = [
        {
            "role": "user",
            "content": f"{prompt}\n\n## System Data\n\n{json.dumps(system_data, indent=2, ensure_ascii=False)}"
        }
    ]
    return _call_ai(messages)


def analyze_dashboard_with_ai(screenshot_path):
    """Use DashScope multimodal model to analyze 3PAR dashboard screenshot."""
    if not os.getenv("DASHSCOPE2_API_KEY"):
        return {"error": "DASHSCOPE2_API_KEY not configured", "raw": ""}

    if not os.path.exists(screenshot_path):
        return {"error": f"Screenshot file not found: {screenshot_path}", "raw": ""}

    try:
        prompt = get_dashboard_analysis_prompt()
    except FileNotFoundError:
        prompt = "Analyze this 3PAR SSMC dashboard screenshot and return JSON with metrics."

    # Append system spec context for reference
    spec_context = get_system_spec_context()
    if spec_context:
        prompt = prompt + "\n\n" + spec_context

    image_b64 = _encode_image(screenshot_path)
    messages = [
        {
            "role": "user",
            "content": [
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{image_b64}"
                    }
                },
                {
                    "type": "text",
                    "text": prompt
                }
            ]
        }
    ]

    return _call_ai(messages)


def analyze_alerts_with_ai(screenshot_path):
    """Use DashScope multimodal model to analyze 3PAR alerts screenshot."""
    if not os.getenv("DASHSCOPE2_API_KEY"):
        return {"error": "DASHSCOPE2_API_KEY not configured", "raw": ""}

    if not os.path.exists(screenshot_path):
        return {"error": f"Screenshot file not found: {screenshot_path}", "raw": ""}

    try:
        prompt = get_alerts_analysis_prompt()
    except FileNotFoundError:
        prompt = "Analyze this 3PAR SSMC alerts page screenshot and return JSON with alert details."

    # Append system spec context for reference
    spec_context = get_system_spec_context()
    if spec_context:
        prompt = prompt + "\n\n" + spec_context

    image_b64 = _encode_image(screenshot_path)
    messages = [
        {
            "role": "user",
            "content": [
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{image_b64}"
                    }
                },
                {
                    "type": "text",
                    "text": prompt
                }
            ]
        }
    ]

    return _call_ai(messages)


def analyze_system_spec_with_ai(system_data):
    """Analyze system spec data (JSON) with AI and return assessment."""
    if not os.getenv("DASHSCOPE2_API_KEY"):
        return {"error": "DASHSCOPE2_API_KEY not configured"}

    prompt = """你是一个3PAR存储系统专家，请分析以下系统规格数据并返回JSON格式的分析报告。

## 分析要求

### 控制节点 (最高优先级)
- 统计节点总数、Online/Offline数量
- 检查节点状态是否正常
- 检查是否有节点不在集群中(inCluster=false)
- 检查cacheEnabledPercentage是否100%
- 检查systemLED是否为GREEN_BLNK
- 检查newAlerts中的CRITICAL/MAJOR告警数量
- 标记safeReplace=true的节点

### 控制节点告警 (24小时内)
- 统计24小时内控制节点相关告警数量
- 按严重程度分类
- 列出重复告警 (repeatCount > 1)

### 容量评估 (Online vs Max)
- CPG容量: 各CPG online/max/usage_pct
- 物理磁盘容量: capacity_by_type中各类型的total/allocated/free/volumes/spares/failed
- 总容量使用率 = 物理磁盘allocated之和 / 物理磁盘total之和
- 每个CPG的使用率 = online / max
- 标记使用率 > 85% 的CPG为警告，> 95% 为严重

### 端口状态
- 统计Ready/Offline端口数量
- 标记Offline端口

### 物理磁盘
- 统计磁盘总数、各类型数量(SSD/FC)
- 统计Normal/Failed/Degraded状态数量
- 标记有错误(correctable/uncorrectable errors > 0)的磁盘
- 标记温度异常(maxTemp > 50°C)的磁盘
- SSD标记slc_life_remaining < 20%的磁盘

### 主机连接
- 统计主机数量和状态
- 检查是否有主机异常

### 最近告警 (1小时内)
- 分析最近1小时内的告警
- 标记严重级别告警

### 活跃告警 (24小时内)
- 统计24小时内活跃告警数量
- 按严重程度分类 (Critical/Warning/OK)
- 列出重复告警 (repeatCount > 1)
- 标记硬件相关告警

### 总体评估
- severity: NORMAL/WARNING/CRITICAL
- abnormalities: 问题列表
- recommendations: 建议列表

## 返回格式

```json
{
  "control_nodes_summary": {
    "total": <number>,
    "online": <number>,
    "offline": <number>,
    "all_normal": <boolean>,
    "all_in_cluster": <boolean>,
    "cache_full": <boolean>,
    "nodes_with_critical_alerts": ["node names"],
    "nodes_safe_replace": ["node names"],
    "led_status": {"node_name": "LED color"}
  },
  "control_node_alerts_24h": {
    "total": <number>,
    "by_severity": {"Critical": <count>, "Warning": <count>, "OK": <count>},
    "by_state": {"New": <count>, "Resolved": <count>},
    "recurring_alerts": <count>,
    "top_alerts": [
      {"message": "<alert>", "count": <repeatCount>, "severity": "<sev>", "component": "<comp>"}
    ]
  },
  "capacity_summary": {
    "cpg_total_max_gib": <number>,
    "cpg_total_online_gib": <number>,
    "cpg_total_usage_pct": <number>,
    "cpgs_over_85": ["CPG names"],
    "cpgs_over_95": ["CPG names"],
    "disk_total_gib": <number>,
    "disk_allocated_gib": <number>,
    "disk_free_gib": <number>,
    "disk_volumes_gib": <number>,
    "disk_spares_gib": <number>,
    "disk_failed_gib": <number>,
    "disk_usage_pct": <number>,
    "disk_by_type": {
      "SSD": {"total": <gib>, "allocated": <gib>, "usage_pct": <pct>},
      "FC": {"total": <gib>, "allocated": <gib>, "usage_pct": <pct>}
    }
  },
  "ports_summary": {
    "total": <number>,
    "ready": <number>,
    "offline": <number>,
    "offline_ports": ["port names"]
  },
  "physical_drives_summary": {
    "total": <number>,
    "by_type": {"SSD": <count>, "FC": <count>},
    "by_state": {"Normal": <count>, "Failed": <count>, "Degraded": <count>},
    "drives_with_errors": ["drive names"],
    "drives_high_temp": ["drive names"],
    "ssd_low_life": ["drive names with life < 20%"]
  },
  "hosts_summary": {
    "total": <number>,
    "all_normal": <boolean>
  },
  "recent_alerts": {
    "count": <number>,
    "critical_count": <number>
  },
  "active_alerts_24h": {
    "total": <number>,
    "by_severity": {"Critical": <count>, "Warning": <count>, "OK": <count>},
    "by_state": {"New": <count>, "Running": <count>, "Failed": <count>},
    "hardware_alerts": <count>,
    "recurring_alerts": <count>,
    "top_alerts": [
      {"message": "<alert>", "count": <repeatCount>, "severity": "<sev>"}
    ]
  },
  "severity": "NORMAL" | "WARNING" | "CRITICAL",
  "abnormalities": ["问题描述"],
  "recommendations": ["建议"],
  "notes": "总体评估摘要"
}
```

只返回JSON，不要其他文字。用中文回答。"""

    return _call_ai_text(prompt, system_data)
