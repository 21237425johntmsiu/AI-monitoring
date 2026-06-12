#!/usr/bin/env python3
"""Daily overnight severity monitoring report.

Usage:
    python email_sender.py --daily                     Overnight severity report

Daily report (--daily):
    Scans all monitor log files from overnight window (18:00-06:30) over last 7 days.
    Detects persistent issues (same problem keywords 3+ days) and downgrades severity:
      CRITICAL -> WARNING, SYSTEM_ERROR -> HIGH, HIGH -> WARNING, WARNING -> NORMAL
      5+ days persistent -> ignored (NORMAL)
    Splits 3PAR logs into PROD/DR/UAT sub-entries.
    Splits Kibana logs by dashboard key in content (sscp_job_monitoring vs sscp_dashboard).
    Sends HTML email + DingTalk message.

Environment variables:
    SMTP_HOST, SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD, SMTP_FROM
    EMAIL_TO
    DINGTALK_WEBHOOK_URL
"""

import json
import os
import re
import sys
import smtplib
from collections import defaultdict
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.messages import HumanMessage, SystemMessage

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

SMTP_HOST = os.getenv("SMTP_HOST", "smtpdm-ap-southeast-1.aliyun.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "80"))
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "AI Fora <helpdesk@sysmail.easygo-hk.com>")
EMAIL_TO = os.getenv("EMAIL_TO", "")
EMAIL_CC = os.getenv("EMAIL_CC", "")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Each entry: (directory, friendly_name, severity_regex, file_prefix, valid_hours, split_mode)
ALL_LOG_DIRS = [
    (os.path.join(BASE_DIR, "3par", "logs"),            "3PAR Storage",
     [r"Overall Severity:\s*(\w+)", r"Severity:\s*(\w+)"], "3par_ai_analysis_", None, "multi_3par"),
    (os.path.join(BASE_DIR, "Kibana", "logs"),           "Kibana (SSCP Scheduled Job Monitoring)",
     [r"Severity:\s*(\w+)"], "ai_analysis_", None, "kibana_sscp_job_monitoring"),
    (os.path.join(BASE_DIR, "Kibana", "logs"),           "Kibana (CPP Payments Transaction)",
     [r"Severity:\s*(\w+)"], "ai_analysis_", None, "kibana_sscp_dashboard"),
    (os.path.join(BASE_DIR, "Zabbix", "logs"),           "Zabbix (Oracle DB Host)",
     [r"Severity:\s*(\w+)"], "zabbix_analysis_", None, None),
    (os.path.join(BASE_DIR, "Zabbix", "logs"),           "Zabbix (ICMP Ping)",
     [r"Severity:\s*(\w+)"], "zabbix_net_analysis_", None, None),
    (os.path.join(BASE_DIR, "prometheus", "logs"),       "Prometheus (K8s Metrics)",
     [r"Severity:\s*(\w+)", r"Risk Level:\s*(\w+)"], "prometheus_ai_analysis_", None, None),
    (os.path.join(BASE_DIR, "Grafana", "logs"),          "Grafana (Computer Resources)",
     [r"Severity:\s*(\w+)"], "grafana_analysis_", None, None),
    (os.path.join(BASE_DIR, "sscp", "logs"),             "SSCP (Schedule Jobs)",
     [r"Severity:\s*(\w+)"], "sscp_jobs_", None, None),
]

# All expected system names for the daily table (3PAR expanded into PROD/DR/UAT)
ALL_SYSTEM_NAMES = [
    "3PAR Storage (PROD)",
    "3PAR Storage (DR)",
    "3PAR Storage (UAT)",
    "Kibana (SSCP Scheduled Job Monitoring)",
    "Kibana (CPP Payments Transaction)",
    "Zabbix (Oracle DB Host)",
    "Zabbix (ICMP Ping)",
    "Prometheus (K8s Metrics)",
    "Grafana (Computer Resources)",
    "SSCP (Schedule Jobs)",
]

# ---------------------------------------------------------------------------
# Email sending
# ---------------------------------------------------------------------------

def send_email(subject, html_content, to_addr=None, cc_addr=None):
    """Send email via SMTP.

    Args:
        subject: Email subject
        html_content: HTML body
        to_addr: Override To address
        cc_addr: Override CC address (default: EMAIL_CC env var)

    Returns:
        bool: True if sent successfully
    """
    to_addr = to_addr or EMAIL_TO
    cc_addr = cc_addr if cc_addr is not None else EMAIL_CC

    if not SMTP_USERNAME or not SMTP_PASSWORD:
        print("ERROR: SMTP credentials not set (SMTP_USERNAME / SMTP_PASSWORD)")
        return False
    if not to_addr:
        print("ERROR: EMAIL_TO not set")
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = SMTP_FROM
    msg["To"] = to_addr
    if cc_addr:
        msg["Cc"] = cc_addr

    msg.attach(MIMEText("See HTML version for formatted alert.", "plain", "utf-8"))
    msg.attach(MIMEText(html_content, "html", "utf-8"))

    # Build full recipient list: To + CC
    recipients = [to_addr]
    if cc_addr:
        recipients.extend([addr.strip() for addr in cc_addr.split(",") if addr.strip()])

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as server:
            server.starttls()
            server.login(SMTP_USERNAME, SMTP_PASSWORD)
            server.send_message(msg, to_addrs=recipients)
        print(f"Email sent to {to_addr}" + (f" (CC: {cc_addr})" if cc_addr else ""))
        print(f"  SMTP response: accepted {len(recipients)} recipient(s)")
        return True
    except smtplib.SMTPAuthenticationError as e:
        print(f"SMTP authentication failed: {e}")
        return False
    except smtplib.SMTPRecipientsRefused as e:
        print(f"SMTP recipients refused: {e}")
        return False
    except smtplib.SMTPException as e:
        print(f"SMTP error: {e}")
        return False
    except Exception as e:
        print(f"Email send failed: {e}")
        return False


# ---------------------------------------------------------------------------
# Daily summary — overnight scan 18:00–06:30, last 7 days
# ---------------------------------------------------------------------------

SEVERITY_ORDER = ["CRITICAL", "SYSTEM_ERROR", "HIGH", "WARNING", "NORMAL", "INFO"]
SEVERITY_COLORS = {
    "CRITICAL":     "#c00",
    "SYSTEM_ERROR": "#c00",
    "HIGH":         "#e67e22",
    "WARNING":      "#f39c12",
    "NORMAL":       "#27ae60",
    "INFO":         "#3498db",
}
SEVERITY_DOWNGRADE = {
    "CRITICAL": "WARNING",
    "SYSTEM_ERROR": "HIGH",
    "HIGH": "WARNING",
    "WARNING": "NORMAL",
}

# Normalize LLM-returned severity values to the standard set
SEVERITY_NORMALIZE = {
    "CRITICAL": "CRITICAL",
    "SYSTEM_ERROR": "SYSTEM_ERROR",
    "HIGH": "HIGH",
    "WARNING": "WARNING",
    "NORMAL": "NORMAL",
    "INFO": "NORMAL",  # INFO treated as NORMAL for display consistency
}

def _normalize_severity(sev: str, fallback: str = "NORMAL") -> str:
    """Normalize a severity string to the standard set.
    
    If the severity is not recognized, returns the fallback value.
    """
    if not sev:
        return fallback
    return SEVERITY_NORMALIZE.get(sev.upper(), fallback)

# Severity downgrade threshold: issue must appear this many days to downgrade
PERSISTENT_DAYS_THRESHOLD = 3

# ---------------------------------------------------------------------------
# LangChain LLM — smart ignore/downgrade decisions
# ---------------------------------------------------------------------------

DASHSCOPE_BASE_URL = os.getenv("DASHSCOPE_BASE_URL", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1")
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")
LLM_MODEL = "qwen-vl-plus"

_llm = None

def _get_llm():
    """Lazy-init LangChain ChatOpenAI with DashScope qwen-vl-plus."""
    global _llm
    if _llm is None:
        _llm = ChatOpenAI(
            model=LLM_MODEL,
            api_key=DASHSCOPE_API_KEY,
            base_url=DASHSCOPE_BASE_URL,
            temperature=0.1,
            max_completion_tokens=2048,
        )
    return _llm


# Prompt for classifying a single log entry's issue type
_CLASSIFY_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """You are an infrastructure monitoring analyst. Classify the issue found in a monitor log entry.

Return JSON with these fields:
- issue_category: one of [no_data, storage_capacity, k8s_resource, network, batch_job, auth_failure, hardware, ai_timeout, app_error, other]
- issue_fingerprint: a short stable description of the issue (e.g. "CPG SSD_r6 near capacity", "kube-proxy CPU throttle", "no data on tap-in panel"). This should be specific enough to group the same recurring issue across days but distinct from different issues.
- is_monitoring_noise: boolean — true if this looks like a known recurring false-positive or data-collection issue (e.g. panel shows "no results" due to low traffic at night, AI analysis timeout, chart capture failure) rather than a real infrastructure problem
- confidence: float 0.0-1.0

Return ONLY valid JSON, no markdown fences."""),
    ("human", "System: {system_name}\nSeverity: {severity}\nSummary: {summary}")
])

def _llm_classify_issue(system_name, severity, summary):
    """Use LangChain + qwen-vl-plus to semantically classify a log entry's issue.
    
    Returns dict with issue_category, issue_fingerprint, is_monitoring_noise, confidence.
    Falls back to keyword-based detection on LLM failure.
    """
    if not summary:
        return {
            "issue_category": "other",
            "issue_fingerprint": "no summary",
            "is_monitoring_noise": False,
            "confidence": 0.0,
        }
    
    try:
        llm = _get_llm()
        chain = _CLASSIFY_PROMPT | llm | JsonOutputParser()
        result = chain.invoke({
            "system_name": system_name,
            "severity": severity,
            "summary": summary[:1000],  # truncate to avoid token waste
        })
        return result
    except Exception as e:
        print(f"[llm_classify] LLM failed for {system_name}: {e}")
        # Fallback: keyword-based
        keywords = _detect_keywords(summary)
        return {
            "issue_category": keywords[0] if keywords else "other",
            "issue_fingerprint": ", ".join(keywords) if keywords else "unknown",
            "is_monitoring_noise": False,
            "confidence": 0.3,
        }


# Prompt for smart ignore/downgrade decision with history context
_IGNORE_DECISION_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """You are a senior SRE reviewing persistent monitoring alerts. Decide whether each persistent issue should be IGNORED (treated as NORMAL), DOWNGRADED (one severity level lower), or KEPT at its original severity.

CRITICAL RULE — Stale issues ALWAYS get ignored:
- If the same issue with the same numbers/metrics has appeared 5+ days with NO CHANGE and NO ESCALATION, it is a KNOWN CONDITION — IGNORE it regardless of how severe it sounds. A CPG at 99% for 7 days is not an emergency; it's a known capacity state.
- "No change" means the severity, key metrics, and summary text are substantially the same across days.

Rules:
- IGNORE if: same issue persisted 5+ days with stable metrics (no worsening), OR the issue is monitoring/data-collection noise (panel "no results", AI timeout, chart capture failure), OR severity has been stable/declining over time
- DOWNGRADE if: the issue is recurring 3-4 days but is a real infrastructure concern that hasn't escalated and metrics are stable
- KEEP only if: severity is actively escalating day-over-day, the issue appeared for the FIRST TIME within the last 2 days, OR metrics are clearly worsening (e.g. capacity went from 80% to 95% to 99% over recent days)

IMPORTANT: A high severity label (CRITICAL) that has been the SAME for many days is NOT an emergency — it is a known baseline condition. Always IGNORE it after 5+ days of no change.

Return JSON array with one object per issue:
[
  {{
    "system_name": "...",
    "action": "ignore" | "downgrade" | "keep",
    "effective_severity": "CRITICAL|SYSTEM_ERROR|HIGH|WARNING|NORMAL|INFO",
    "reason": "brief explanation"
  }}
]

Return ONLY valid JSON array, no markdown fences."""),
    MessagesPlaceholder(variable_name="history"),
    ("human", """Review these persistent issues and decide the action for each:

{issues_json}

Remember: 5+ days with stable metrics = IGNORE (treat as NORMAL), regardless of severity label.
""")
])


def _llm_decide_ignore(entries, persistent, max_ignore_days=5):
    """Use LangChain + qwen-vl-plus with chat memory to make smart ignore/downgrade decisions.
    
    Replaces the old day-count-based _apply_severity_downgrade.
    Groups entries by system, builds history messages for chat memory context,
    then asks the LLM to decide action for each persistent system.
    
    Falls back to _apply_severity_downgrade on LLM failure.
    """
    if not persistent:
        # No persistent issues — just pass through with no downgrade
        results = []
        for e in entries:
            e = dict(e)
            e["effective_severity"] = e["severity"]
            e["original_severity"] = e["severity"]
            e["downgraded"] = False
            e["ignore_reason"] = None
            results.append(e)
        return results

    # Group entries by system for history context
    system_groups = defaultdict(list)
    for e in entries:
        system_groups[e["system_name"]].append(e)

    # Build issues summary for the LLM
    issues_for_llm = []
    for sys_name, kws in persistent.items():
        sys_entries = system_groups.get(sys_name, [])
        if not sys_entries:
            continue
        
        # Collect unique dates and severity trend
        dates = sorted(set(e["date"] for e in sys_entries))
        severities = [e["severity"] for e in sorted(sys_entries, key=lambda x: x["date"])]
        summaries = list(dict.fromkeys(  # dedup, preserve order
            e["summary"][:200] for e in sys_entries if e["summary"]
        ))[:3]  # max 3 unique summaries
        
        worst_sev = min(severities, key=lambda s: _severity_rank(s)) if severities else "UNKNOWN"
        
        issues_for_llm.append({
            "system_name": sys_name,
            "original_severity": worst_sev,
            "days_seen": len(dates),
            "dates": dates,
            "keywords_matched": list(kws),
            "severity_history": severities[-5:],  # last 5 entries' severities
            "sample_summaries": summaries,
        })

    # Build chat memory messages with historical context
    history_messages = []
    for sys_name, sys_entries in system_groups.items():
        if sys_name not in persistent:
            continue
        # Build a concise history string per system
        date_summaries = []
        for e in sorted(sys_entries, key=lambda x: x["mtime"]):
            date_summaries.append(f"  {e['date']} {e['time']}: [{e['severity']}] {_truncate_summary(e.get('summary',''), 100)}")
        history_text = f"History for {sys_name}:\n" + "\n".join(date_summaries[-7:])  # last 7 entries
        history_messages.append(HumanMessage(content=history_text))

    try:
        llm = _get_llm()
        chain = _IGNORE_DECISION_PROMPT | llm | JsonOutputParser()
        
        decisions_raw = chain.invoke({
            "history": history_messages,
            "issues_json": json.dumps(issues_for_llm, ensure_ascii=False, indent=2),
        })
        
        print(f"[llm_ignore] LLM returned {len(decisions_raw)} decisions")
        
        # Build decision lookup (case-insensitive matching)
        decision_map = {}
        for d in decisions_raw:
            sys_key = d.get("system_name", "").lower()
            decision_map[sys_key] = d
        
        # Warn about unmatched decisions
        expected_systems = {name.lower() for name in persistent.keys()}
        for sys_key in decision_map:
            if sys_key not in expected_systems:
                print(f"[llm_ignore] WARNING: LLM returned decision for unknown system: {sys_key}")
        
        # Warn about systems with no LLM decision
        for sys_name in persistent:
            if sys_name.lower() not in decision_map:
                print(f"[llm_ignore] WARNING: LLM did not return decision for: {sys_name}")
        
        # Apply decisions to entries
        results = []
        for e in entries:
            e = dict(e)
            sys_name = e["system_name"]
            orig_sev = e["severity"]
            decision = decision_map.get(sys_name.lower())
            
            if decision:
                action = decision.get("action", "keep")
                eff_sev = decision.get("effective_severity", orig_sev)
                reason = decision.get("reason", "")
                
                # Normalize the LLM-returned severity to valid values
                eff_sev = _normalize_severity(eff_sev, fallback=orig_sev)
                
                # Enforce action semantics — don't blindly trust LLM's effective_severity
                if action == "ignore":
                    eff_sev = "NORMAL"
                elif action == "downgrade":
                    # Force one level down from original, regardless of LLM's value
                    eff_sev = SEVERITY_DOWNGRADE.get(orig_sev, orig_sev)
                # else: "keep" — use LLM's value (already normalized)
                
                e["effective_severity"] = eff_sev
                e["original_severity"] = orig_sev
                e["downgraded"] = (eff_sev != orig_sev)
                e["ignore_reason"] = reason if action in ("ignore", "downgrade") else None
                e["llm_action"] = action
            else:
                # No LLM decision for this system — keep original
                e["effective_severity"] = orig_sev
                e["original_severity"] = orig_sev
                e["downgraded"] = False
                e["ignore_reason"] = None
                e["llm_action"] = "keep"
            
            results.append(e)
        
        return results
        
    except Exception as e:
        print(f"[llm_ignore] LLM failed, falling back to rule-based: {e}")
        return _apply_severity_downgrade(entries, persistent, max_ignore_days)


def _severity_rank(sev):
    """Return sort rank for severity (lower = more severe)."""
    try:
        return SEVERITY_ORDER.index(sev.upper())
    except ValueError:
        return 999


def _extract_severity(content, patterns):
    """Extract severity from file content using regex patterns."""
    for pattern in patterns:
        m = re.search(pattern, content, re.IGNORECASE)
        if m:
            return m.group(1).upper()
    return "UNKNOWN"


def _extract_time(content):
    """Extract timestamp from file content, return HH:MM format."""
    for pattern in [
        r"Time:\s*\d{4}[-/]\d{2}[-/]\d{2}\s+(\d{2}:\d{2})",
        r"Time:\s*\d{8}_(\d{4})",
        r"Time:\s*(\d{2}:\d{2})",
    ]:
        m = re.search(pattern, content)
        if m:
            return m.group(1)
    return ""


def _extract_summary(content):
    """Extract AI summary or key finding from file content."""
    # Look for AI Summary section (Prometheus format)
    m = re.search(r"AI Summary:\s*\n(.*?)(?=\n\n|\nRoot Cause:|\nRecommendations:|\nTargets:)", content, re.DOTALL)
    if m:
        return m.group(1).strip()
    # Zabbix (ICMP Ping): extract chart results + key AI finding
    m = re.search(r"Zabbix Network Usage Monitor", content)
    if m:
        # Get chart results (e.g. "Network Usage — Host 10333: OK")
        charts = re.findall(r"Network Usage\s*[—-]\s*(.*?):\s*(OK|FAIL|ERROR)", content)
        chart_str = ", ".join(f"{name.strip()}: {status}" for name, status in charts)
        # Extract first meaningful AI analysis line
        ai_lines = content.split("AI Analysis:")
        if len(ai_lines) > 1:
            first_ai = ai_lines[1].strip().split("\n")[0].strip()
            # Strip markdown ** from first line
            first_ai = first_ai.replace("**", "")
            return f"{chart_str}. {first_ai}" if chart_str else first_ai
        return chart_str if chart_str else "All charts captured"
    # Look for AI Analysis section (Kibana, Zabbix, 3PAR format)
    # Use a greedy but bounded match - limit to 500 chars
    m = re.search(r"AI Analysis:\s*\n(.+?)(?=\n\n[A-Z\u4e00-\u9fff]|$)", content, re.DOTALL)
    if m:
        text = m.group(1).strip()
        return text[:500] + ("..." if len(text) > 500 else "")
    # Look for abnormalities (Kibana dashboard format)
    m = re.search(r"Abnormalities:\s*\n(.*?)(?=\n\n|\nKey Metrics:)", content, re.DOTALL)
    if m:
        text = m.group(1).strip()
        return text[:300] + ("..." if len(text) > 300 else "")
    # SSCP: show job statuses (OK/FAIL counts)
    m = re.search(r"SSCP Schedule Jobs Monitor Report", content)
    if m:
        ok_count = len(re.findall(r"Status:\s*OK", content))
        fail_count = len(re.findall(r"Status:\s*(?:CRITICAL|FAIL|FAILED)", content, re.IGNORECASE))
        return f"{ok_count} jobs OK, {fail_count} failed"
    # Grafana: summarize panel results
    m = re.search(r"Grafana Computer Resources Monitor", content)
    if m:
        ok_panels = len(re.findall(r"\[OK\]", content))
        err_lines = re.findall(r"(?:AI Error|Error|Failed)[:\s]*(.*?)(?:\n|$)", content)
        err_str = "; ".join(err_lines[:3]) if err_lines else "No errors"
        return f"{ok_panels} panels OK. {err_str}"
    return ""


def _split_3par_entries(content, sev_patterns, mtime_dt, filepath, filename):
    """Split a combined 3PAR file into 3 sub-entries (PROD, DR, UAT).

    Each section is delimited by ---[PROD]---, ---[DR]---, ---[UAT]---.
    Returns a list of dicts, one per environment.
    """
    section_pattern = re.compile(r"-{30,}\s*\n\s*\[(PROD|DR|UAT)\]\s+(\S+)\s*\n\s*Severity:\s*(\w+)\s*\n\s*Time:\s*([\d\-\s:]+?)CST", re.IGNORECASE)
    sections = list(section_pattern.finditer(content))

    entries = []
    env_names = {"PROD": "3PAR Storage (PROD)", "DR": "3PAR Storage (DR)", "UAT": "3PAR Storage (UAT)"}

    for i, m in enumerate(sections):
        env = m.group(1)
        hostname = m.group(2)
        severity = m.group(3).upper()
        file_time = m.group(4).strip()
        # Extract section content (from this section to next section or end)
        start = m.end()
        end = sections[i + 1].start() if i + 1 < len(sections) else len(content)
        section_content = content[start:end].strip()

        # Reconstruct a minimal content block for _extract_summary / _detect_keywords
        reconstructed = f"Severity: {severity}\nTime: {file_time}\n{section_content}"
        summary = _extract_summary(reconstructed)
        if not summary:
            # Fallback: grab AI Analysis section
            ai_m = re.search(r"AI Analysis:\s*\n(.+?)(?=\n\n[A-Z\u4e00-\u9fff]|Key Metrics:|$)", section_content, re.DOTALL)
            if ai_m:
                text = ai_m.group(1).strip().split("\n")[0].strip()
                summary = text[:300]

        keywords = _detect_keywords(section_content)
        sys_label = env_names.get(env, f"3PAR Storage ({env})")
        llm_class = _llm_classify_issue(sys_label, severity, summary)

        entries.append({
            "system_name": sys_label,
            "filepath": filepath,
            "filename": filename,
            "date": mtime_dt.strftime("%Y-%m-%d"),
            "time": file_time,
            "mtime": mtime_dt,
            "severity": severity,
            "summary": summary,
            "keywords": keywords,
            "llm_category": llm_class.get("issue_category", "other"),
            "llm_fingerprint": llm_class.get("issue_fingerprint", ""),
            "llm_is_noise": llm_class.get("is_monitoring_noise", False),
        })

    # If no sections found, fall back to single entry
    if not entries:
        severity = _extract_severity(content, sev_patterns)
        summary = _extract_summary(content)
        keywords = _detect_keywords(content)
        llm_class = _llm_classify_issue("3PAR (Storage)", severity, summary)
        entries.append({
            "system_name": "3PAR (Storage)",
            "filepath": filepath,
            "filename": filename,
            "date": mtime_dt.strftime("%Y-%m-%d"),
            "time": _extract_time(content) or mtime_dt.strftime("%H:%M"),
            "mtime": mtime_dt,
            "severity": severity,
            "summary": summary,
            "keywords": keywords,
            "llm_category": llm_class.get("issue_category", "other"),
            "llm_fingerprint": llm_class.get("issue_fingerprint", ""),
            "llm_is_noise": llm_class.get("is_monitoring_noise", False),
        })

    return entries


# Issue tracking keywords — used to detect persistent issues across days
# Patterns are intentionally specific to avoid false positives across different monitor types
ISSUE_KEYWORDS = [
    ("no_data_panels",    ["no results found", "无数据返回", "无数据反馈"]),
    ("storage_capacity",  ["cpg", "storage pool"]),
    ("k8s_daemonset",     ["kube-proxy"]),  # only kube-proxy avoids Grafana false positive
    ("cpu_throttle",      ["cpu 限制", "cpu 节流", "cpu throttling"]),
    ("etcd_failure",      ["etcd"]),
    ("target_404",        ["404 not found", "http status 404"]),
    ("ai_analysis_timeout", ["ai analysis timed out"]),
    ("unprotected_data",  ["unprotected data", "未保护数据"]),
    ("batch_job_failure", ["batch_failed", "batch failure", "作业失败"]),
]


def _detect_keywords(content):
    """Detect issue keywords in file content."""
    content_lower = content.lower()
    found = []
    for keyword, patterns in ISSUE_KEYWORDS:
        for p in patterns:
            # If pattern contains regex chars, use regex search
            if any(c in p for c in '.*+?[](){}|^$'):
                if re.search(p, content_lower):
                    found.append(keyword)
                    break
            else:
                if p in content_lower:
                    found.append(keyword)
                    break
    return found


def _scan_overnight_logs(days=7, hour_start=18, hour_end=6, minute_end=30):
    """Scan AI analysis logs modified between hour_start–hour_end:minute_end over last N days.

    Window example: 18:00 to 06:30 (wrapping midnight).
    Returns ALL matching files (no dedup by system+date).

    Returns:
        entries: list of dicts with system, date, time, severity, summary, keywords, file
        persistent: dict of system -> set of keywords appearing 3+ days
    """
    now = datetime.now()
    cutoff = now - timedelta(days=days)

    # Collect ALL matching files (no deduplication)
    matched_files = []
    for log_dir, friendly_name, severity_patterns, file_prefix, valid_hours, split_mode in ALL_LOG_DIRS:
        if not os.path.isdir(log_dir):
            continue
        for filename in sorted(os.listdir(log_dir)):
            if not filename.endswith(".txt"):
                continue
            if not filename.startswith(file_prefix):
                continue

            filepath = os.path.join(log_dir, filename)
            mtime = os.path.getmtime(filepath)
            mtime_dt = datetime.fromtimestamp(mtime)

            if mtime_dt < cutoff:
                continue

            # Filter by valid_hours if specified
            if valid_hours is not None and mtime_dt.hour not in valid_hours:
                continue

            hour = mtime_dt.hour
            minute = mtime_dt.minute
            # Window: hour_start (inclusive) to hour_end:minute_end (wrapping midnight)
            if hour_start > hour_end:
                # e.g. 18 → 06:30 → include hour>=18 OR (hour < 6) OR (hour==6 and minute<=30)
                if not (hour >= hour_start or hour < hour_end or (hour == hour_end and minute <= minute_end)):
                    continue
            else:
                if not (hour_start <= hour < hour_end or (hour == hour_end and minute <= minute_end)):
                    continue

            matched_files.append((friendly_name, filepath, mtime, mtime_dt, filename, severity_patterns, split_mode))

    # Parse each file
    entries = []
    for sys_name, filepath, mtime, mtime_dt, filename, sev_patterns, split_mode in matched_files:
        try:
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
        except Exception:
            continue

        if not content.strip():
            continue

        if split_mode == "multi_3par":
            # Split into PROD/DR/UAT sub-entries
            sub_entries = _split_3par_entries(content, sev_patterns, mtime_dt, filepath, filename)
            entries.extend(sub_entries)
        elif split_mode in ("kibana_sscp_job_monitoring", "kibana_sscp_dashboard"):
            # Content-based filter: only process if dashboard key matches
            expected_key = "sscp_job_monitoring" if split_mode == "kibana_sscp_job_monitoring" else "sscp_dashboard"
            if expected_key not in content:
                continue
            # Fall through to normal processing
            severity = _extract_severity(content, sev_patterns)
            file_time = _extract_time(content)
            summary = _extract_summary(content)
            keywords = _detect_keywords(content)
            llm_class = _llm_classify_issue(sys_name, severity, summary)
            date_key = mtime_dt.strftime("%Y-%m-%d")

            entries.append({
                "system_name": sys_name,
                "filepath": filepath,
                "filename": filename,
                "date": date_key,
                "time": file_time or mtime_dt.strftime("%H:%M"),
                "mtime": mtime_dt,
                "severity": severity,
                "summary": summary,
                "keywords": keywords,
                "llm_category": llm_class.get("issue_category", "other"),
                "llm_fingerprint": llm_class.get("issue_fingerprint", ""),
                "llm_is_noise": llm_class.get("is_monitoring_noise", False),
            })
        else:
            severity = _extract_severity(content, sev_patterns)
            file_time = _extract_time(content)
            summary = _extract_summary(content)
            keywords = _detect_keywords(content)
            # LLM-based semantic classification
            llm_class = _llm_classify_issue(sys_name, severity, summary)
            date_key = mtime_dt.strftime("%Y-%m-%d")

            entries.append({
                "system_name": sys_name,
                "filepath": filepath,
                "filename": filename,
                "date": date_key,
                "time": file_time or mtime_dt.strftime("%H:%M"),
                "mtime": mtime_dt,
                "severity": severity,
                "summary": summary,
                "keywords": keywords,
                "llm_category": llm_class.get("issue_category", "other"),
                "llm_fingerprint": llm_class.get("issue_fingerprint", ""),
                "llm_is_noise": llm_class.get("is_monitoring_noise", False),
            })

    # Detect persistent issues using both keywords AND LLM fingerprints
    system_keyword_days = defaultdict(lambda: defaultdict(set))
    system_fingerprint_days = defaultdict(lambda: defaultdict(set))
    system_noise_days = defaultdict(set)
    for e in entries:
        sys_name = e["system_name"]
        sev = e.get("severity", "UNKNOWN").upper()
        # Only count keywords/fingerprints as persistent when severity is not NORMAL
        # A NORMAL report mentioning "etcd" in summary text is not a real issue
        is_issue = sev not in ("NORMAL", "INFO")
        for kw in e.get("keywords", []):
            if is_issue:
                system_keyword_days[sys_name][kw].add(e["date"])
        # LLM fingerprint grouping — same semantic issue across days
        fp = e.get("llm_fingerprint", "")
        if fp and fp != "unknown" and fp != "no summary":
            if is_issue:
                system_fingerprint_days[sys_name][fp].add(e["date"])
        # Track noise flagging (always count — noise is useful even on NORMAL days)
        if e.get("llm_is_noise", False):
            system_noise_days[sys_name].add(e["date"])

    persistent = {}
    # Keyword-based persistence (original logic)
    for sys_name, kw_dates in system_keyword_days.items():
        persistent_kw = {kw for kw, dates in kw_dates.items() if len(dates) >= PERSISTENT_DAYS_THRESHOLD}
        if persistent_kw:
            persistent.setdefault(sys_name, set()).update(persistent_kw)
    # LLM fingerprint-based persistence (semantic grouping)
    for sys_name, fp_dates in system_fingerprint_days.items():
        persistent_fp = {fp for fp, dates in fp_dates.items() if len(dates) >= PERSISTENT_DAYS_THRESHOLD}
        if persistent_fp:
            persistent.setdefault(sys_name, set()).update(persistent_fp)
    # Systems flagged as noise by LLM on 3+ days — also mark persistent
    for sys_name, dates in system_noise_days.items():
        if len(dates) >= PERSISTENT_DAYS_THRESHOLD:
            persistent.setdefault(sys_name, set()).add("llm_monitoring_noise")

    # Sort entries by date then time
    entries.sort(key=lambda e: (e["date"], e["time"]))
    return entries, persistent


def _apply_severity_downgrade(entries, persistent, max_ignore_days=5):
    """Apply severity downgrade to entries from systems with persistent issues.
    
    - 5+ days: ignored, set to NORMAL
    - 3-4 days: downgraded one level (CRITICAL→WARNING, SYSTEM_ERROR→HIGH, HIGH→WARNING, WARNING→NORMAL)
    """
    # Count unique dates per system
    sys_dates = {}
    for e in entries:
        sys_name = e["system_name"]
        if sys_name not in sys_dates:
            sys_dates[sys_name] = set()
        sys_dates[sys_name].add(e["date"])
    
    results = []
    for e in entries:
        e = dict(e)  # copy
        sys_name = e["system_name"]
        orig_sev = e["severity"]
        day_count = len(sys_dates.get(sys_name, set()))
        
        if sys_name in persistent and day_count >= max_ignore_days:
            # 5+ days: ignore, treat as NORMAL
            e["effective_severity"] = "NORMAL"
            e["original_severity"] = orig_sev
            e["downgraded"] = True
            e["ignore_reason"] = f"persistent {day_count} days (≥{max_ignore_days})"
        elif sys_name in persistent and orig_sev in SEVERITY_DOWNGRADE:
            # 3-4 days: downgrade one level
            e["effective_severity"] = SEVERITY_DOWNGRADE[orig_sev]
            e["original_severity"] = orig_sev
            e["downgraded"] = True
            e["ignore_reason"] = None
        else:
            e["effective_severity"] = orig_sev
            e["original_severity"] = orig_sev
            e["downgraded"] = False
            e["ignore_reason"] = None
        results.append(e)
    return results


def _truncate_summary(text, max_chars=150):
    """Truncate summary for email display."""
    if not text:
        return ""
    first_line = text.split("\n")[0].strip()
    if len(first_line) > max_chars:
        return first_line[:max_chars] + "..."
    return first_line


def _build_daily_html(entries, persistent, hours_window="18:00–06:30", scan_days=7):
    now = datetime.now()

    # Keep original persistent dates for the callout
    persistent_dates = {}
    if persistent:
        for sys_name, kws in persistent.items():
            sys_dates = sorted(set(e["date"] for e in entries if e["system_name"] == sys_name))
            persistent_dates[sys_name] = sys_dates

    # Table: show only the most recent overnight window (yesterday 18:00 to end of window)
    all_entries = entries  # keep full list for healthy section
    table_start = (now - timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
    entries = [e for e in entries if e["mtime"] >= table_start]

    # Get unique dates
    dates = sorted(set(e["date"] for e in entries), reverse=True)

    # Severity counts across all entries
    sev_counts = {}
    for e in entries:
        sev = e["effective_severity"]
        sev_counts[sev] = sev_counts.get(sev, 0) + 1

    # Worst effective severity
    worst_sev = min(entries, key=lambda e: _severity_rank(e["effective_severity"]))["effective_severity"] if entries else "NORMAL"
    overall_color = SEVERITY_COLORS.get(worst_sev, "#888")

    lines = ["<html><body>"]
    lines.append(f'<p><strong>[Daily] Overnight Monitoring Report (last {scan_days} days)</strong></p>')
    lines.append(f'<p>Generated: {now.strftime("%Y-%m-%d %H:%M")}</p>')
    lines.append(f'<p>Scan window: {hours_window}</p>')
    lines.append(f'<p>Total reports in table: {len(entries)}</p>')

    # Persistent issues callout — use LLM decisions (action field) instead of day counting
    if persistent:
        ignored_html = []
        downgraded_html = []
        for sys_name, kws in sorted(persistent.items()):
            sys_entries = [e for e in all_entries if e["system_name"] == sys_name]
            if not sys_entries:
                continue
            orig_sev = sys_entries[0]["original_severity"]
            eff_sev = sys_entries[0]["effective_severity"]
            llm_action = sys_entries[0].get("llm_action", "")
            ignore_reason = sys_entries[0].get("ignore_reason", "")
            dates_display = persistent_dates.get(sys_name, sorted(set(e["date"] for e in entries if e["system_name"] == sys_name)))
            day_count = len(dates_display)
            reason_str = f" — {ignore_reason}" if ignore_reason else ""
            
            if llm_action == "ignore" or (not llm_action and day_count >= 5):
                ignored_html.append(
                    f'<p style="margin:5px 0 0 20px;color:#28a745;">'
                    f'<b>{sys_name}</b>: {orig_sev} \u2192 NORMAL (ignored, {day_count} days){reason_str}</p>'
                )
            elif (llm_action == "downgrade" and orig_sev not in ("NORMAL", "INFO")) or (not llm_action and orig_sev != eff_sev and orig_sev != "NORMAL"):
                downgraded_html.append(
                    f'<p style="margin:5px 0 0 20px;color:#856404;">'
                    f'<b>{sys_name}</b>: {orig_sev} \u2192 {eff_sev} ({day_count} days){reason_str}</p>'
                )

        parts = []
        if ignored_html:
            parts.append('<div style="background:#d4edda;border:1px solid #28a745;padding:10px;margin:10px 0;">')
            parts.append(f'<p style="margin:0;font-weight:bold;color:#155724;">'
                         f'\u2705 {len(ignored_html)} systems ignored (AI-decided — treated as NORMAL):</p>')
            parts.extend(ignored_html)
            parts.append('</div>')
        if downgraded_html:
            parts.append('<div style="background:#fff3cd;border:1px solid #ffc107;padding:10px;margin:10px 0;">')
            parts.append(f'<p style="margin:0;font-weight:bold;color:#856404;">'
                         f'\u26a0\ufe0f {len(downgraded_html)} systems downgraded (AI-decided):</p>')
            parts.extend(downgraded_html)
            parts.append('</div>')
        lines.extend(parts)

    # Severity breakdown
    sev_bars = []
    for sev in SEVERITY_ORDER:
        count = sev_counts.get(sev, 0)
        if count > 0:
            color = SEVERITY_COLORS.get(sev, "#888")
            sev_bars.append(
                f'<span style="color:{color};font-weight:bold;">{sev}: {count}</span>'
            )
    if sev_bars:
        lines.append(f'<p>Severity breakdown: {" | ".join(sev_bars)}</p>')

    # Per-day table
    for date in dates:
        day_entries = [e for e in entries if e["date"] == date]
        lines.append(f'<h3 style="margin:15px 0 5px 0;border-bottom:1px solid #ddd;padding-bottom:3px;">{date}</h3>')
        lines.append('<table border="1" cellpadding="4" cellspacing="0" style="border-collapse:collapse;width:100%;font-size:13px;">')
        lines.append('<tr style="background:#f0f0f0;">'
                     '<th>System</th>'
                     '<th>Time</th>'
                     '<th>Severity</th>'
                     '<th>File</th>'
                     '<th>Summary</th>'
                     '</tr>')

        for e in day_entries:
            sev = e["effective_severity"]
            color = SEVERITY_COLORS.get(sev, "#888")

            summary_html = (
                _truncate_summary(e["summary"], max_chars=150)
                .replace("<", "&lt;")
                .replace(">", "&gt;")
                .replace("\n", "<br>")
            ) if e["summary"] else '<span style="color:#888;">(no summary)</span>'

            lines.append("<tr>")
            lines.append(f'<td>{e["system_name"]}</td>')
            lines.append(f'<td>{e["mtime"].strftime("%Y-%m-%d %H:%M")}</td>')
            lines.append(f'<td style="color:{color};font-weight:bold;">{sev}</td>')
            lines.append(f'<td style="font-size:11px;color:#888;max-width:200px;word-break:break-all;">{e["filename"]}</td>')
            lines.append(f'<td style="max-width:400px;">{summary_html}</td>')
            lines.append("</tr>")

        # Add "No reports" rows for systems missing from this date
        seen_systems = {e["system_name"] for e in day_entries}
        for sys_name in ALL_SYSTEM_NAMES:
            if sys_name not in seen_systems:
                lines.append("<tr>")
                lines.append(f'<td>{sys_name}</td>')
                lines.append('<td>—</td>')
                lines.append('<td style="color:#888;">No reports</td>')
                lines.append('<td>—</td>')
                lines.append('<td style="color:#888;">No reports</td>')
                lines.append("</tr>")

        lines.append("</table>")

    # Healthy systems summary
    # Group 3PAR sub-entries (PROD/DR/UAT) into a single combined entry
    three_par_keys = ("3PAR Storage (PROD)", "3PAR Storage (DR)", "3PAR Storage (UAT)")
    three_par_entries = [e for e in all_entries if e["system_name"] in three_par_keys]
    healthy = []
    for _, sys_name, _, _, _, _ in ALL_LOG_DIRS:
        # Skip the 3PAR base entry — handled as a combined group below
        if sys_name == "3PAR Storage":
            continue
        sys_entries = [e for e in all_entries if e["system_name"] == sys_name]
        if sys_entries:
            worst = min(sys_entries, key=lambda e: _severity_rank(e["effective_severity"]))["effective_severity"]
            if worst == "NORMAL":
                dates_sys = sorted(set(e["date"] for e in sys_entries))
                healthy.append((sys_name, f"All NORMAL ({len(dates_sys)} days)"))
        else:
            healthy.append((sys_name, "No reports"))

    # Combined 3PAR entry: show only if ALL sub-envs are NORMAL
    if three_par_entries:
        # Check every sub-entry across all 3PAR envs
        three_par_worst = min(
            three_par_entries, key=lambda e: _severity_rank(e["effective_severity"])
        )["effective_severity"]
        if three_par_worst == "NORMAL":
            three_par_dates = sorted(set(e["date"] for e in three_par_entries))
            healthy.append(("3PAR Storage (PROD + DR + UAT)", f"All NORMAL ({len(three_par_dates)} days)"))

    if healthy:
        lines.append(f'<h3 style="margin:20px 0 5px 0;border-bottom:1px solid #ddd;padding-bottom:3px;">Healthy Systems</h3>')
        lines.append("<ul>")
        for name, status in healthy:
            color = "#27ae60" if "NORMAL" in status else "#888"
            lines.append(f'<li style="color:{color};"><b>{name}</b>: {status}</li>')
        lines.append("</ul>")

    lines.append("<hr>")
    lines.append('<p style="color:#888;font-size:12px;">Generated by Automated Daily Monitor</p>')
    lines.append("</body></html>")
    return "".join(lines)


def _send_dingtalk(content, at_all=False):
    """Send plain text message to DingTalk webhook.
    Uses same pattern as Zabbix/Kibana/Prometheus senders.
    """
    import requests
    webhook_url = os.getenv("DINGTALK_WEBHOOK_URL", "")
    if not webhook_url:
        print("[dingtalk] WARNING: DINGTALK_WEBHOOK_URL not set")
        return False

    payload = {"msgtype": "text", "text": {"content": content}}
    if at_all:
        payload["at"] = {"isAtAll": True}

    try:
        resp = requests.post(webhook_url, json=payload, timeout=10)
        result = resp.json()
        if result.get("errcode") == 0:
            print(f"[dingtalk] Message sent successfully")
            # Log to ding_message.txt
            log_dir = os.path.join(BASE_DIR, "logs")
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir, "ding_message.txt")
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(f"\n--- [{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] ---\n")
                f.write(content)
                f.write("\n")
            return True
        else:
            print(f"[dingtalk] Send failed: {result}")
            return False
    except Exception as e:
        print(f"[dingtalk] Error: {e}")
        return False




def _build_dingtalk_message(entries, persistent, hours_window="18:00–06:30", scan_days=7):
    """Build a concise plain-text summary for DingTalk group — only persistent issues."""
    now = datetime.now()

    # Collect full date ranges for persistent systems
    persistent_dates = {}
    if persistent:
        for sys_name, kws in persistent.items():
            sys_dates = sorted(set(e["date"] for e in entries if e["system_name"] == sys_name))
            persistent_dates[sys_name] = sys_dates

    # Show only the most recent overnight window in the table
    table_start = (now - timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
    entries = [e for e in entries if e["mtime"] >= table_start]

    lines = []
    lines.append(f"[Daily] Overnight Monitor Report")
    lines.append(f"Time: {now.strftime('%Y-%m-%d %H:%M')}")
    lines.append(f"Scan window: {hours_window} | Days: {scan_days}")
    lines.append("")

    # Separate persistent issues by LLM decision
    ignored_systems = []
    downgraded_systems = []
    for sys_name, kws in sorted(persistent.items()):
        sys_entries = [e for e in entries if e["system_name"] == sys_name]
        if not sys_entries:
            continue
        day_count = len(persistent_dates.get(sys_name, []))
        orig_sev = sys_entries[0]["original_severity"]
        eff_sev = sys_entries[0]["effective_severity"]
        llm_action = sys_entries[0].get("llm_action", "")
        ignore_reason = sys_entries[0].get("ignore_reason", "")
        
        if llm_action == "ignore" or (not llm_action and day_count >= 5):
            ignored_systems.append((sys_name, orig_sev, eff_sev, day_count, ignore_reason))
        elif (llm_action == "downgrade" and orig_sev not in ("NORMAL", "INFO")) or (not llm_action and orig_sev != eff_sev and orig_sev != "NORMAL"):
            downgraded_systems.append((sys_name, orig_sev, eff_sev, day_count, ignore_reason))

    if ignored_systems:
        lines.append("\u2705 Ignored Issues (AI-decided — treated as NORMAL):")
        for sys_name, orig_sev, eff_sev, day_count, reason in ignored_systems:
            lines.append(f"  \u2022 {sys_name}: {orig_sev} \u2192 NORMAL ({day_count} days)")
            if reason:
                lines.append(f"    Reason: {reason}")
        lines.append("")

    if downgraded_systems:
        lines.append("\U0001f4c9 Downgraded Issues (AI-decided):")
        for sys_name, orig_sev, eff_sev, day_count, reason in downgraded_systems:
            lines.append(f"  \u2022 {sys_name}: {orig_sev} \u2192 {eff_sev} ({day_count} days)")
            if reason:
                lines.append(f"    Reason: {reason}")
        lines.append("")

    lines.append("\u2014 Automated Monitor")

    return "\n".join(lines)

def run_daily_summary(scan_days=7, hour_start=18, hour_end=6, minute_end=30, dingtalk=True):
    """Scan overnight logs, detect persistent issues, downgrade severity, send reports.

    Args:
        scan_days: How many days back to scan.
        hour_start: Start of overnight window (default 18).
        hour_end: End of overnight window (default 6).
        minute_end: End minute (default 30, so window ends at 06:30).
        dingtalk: Also send a concise summary to DingTalk group.

    Returns:
        bool: True if reports were sent.
    """
    now = datetime.now()

    # Dedup: prevent sending multiple emails on the same calendar day
    lock_dir = os.path.join(BASE_DIR, "logs")
    os.makedirs(lock_dir, exist_ok=True)
    lock_file = os.path.join(lock_dir, "daily_email_sent.lock")
    today_key = now.strftime("%Y-%m-%d")
    if os.path.exists(lock_file):
        try:
            with open(lock_file, "r") as f:
                last_sent = f.read().strip()
            if last_sent == today_key:
                print(f"Already sent daily report today ({today_key}), skipping duplicate")
                return False
        except Exception:
            pass

    entries, persistent = _scan_overnight_logs(days=scan_days, hour_start=hour_start, hour_end=hour_end, minute_end=minute_end)

    if not entries:
        print(f"No analysis reports found in overnight window ({hour_start:02d}:00-{hour_end:02d}:{minute_end:02d}) over last {scan_days} days")
        return False

    # Apply smart ignore/downgrade via LangChain (falls back to rule-based on failure)
    entries = _llm_decide_ignore(entries, persistent)

    print(f"Found {len(entries)} reports across {len(set(e['date'] for e in entries))} days")
    print(f"Persistent issues: {len(persistent)} systems")
    for sys_name, kws in persistent.items():
        print(f"  {sys_name}: {kws}")

    hours_window = f"{hour_start:02d}:00–{hour_end:02d}:{minute_end:02d}"

    # Send email (HTML detailed report)
    subject = f"[{now.strftime('%Y-%m-%d %A')}] Overnight Severity Report ({scan_days} days)"
    html = _build_daily_html(entries, persistent, hours_window=hours_window, scan_days=scan_days)
    print(f"Sending email: {subject}")
    email_ok = send_email(subject, html)

    # Send DingTalk (concise text report)
    dt_ok = False
    if dingtalk:
        dt_msg = _build_dingtalk_message(entries, persistent, hours_window=hours_window, scan_days=scan_days)
        print(f"Sending DingTalk message ({len(dt_msg)} chars):")
        print(dt_msg[:300])
        dt_ok = _send_dingtalk(dt_msg)

    # Write lock file on successful email send
    if email_ok:
        try:
            with open(lock_file, "w") as f:
                f.write(today_key)
        except Exception:
            pass

    return email_ok and dt_ok


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    if "--daily" in sys.argv:
        run_daily_summary()
    else:
        print("Usage: python email_sender.py --daily")
