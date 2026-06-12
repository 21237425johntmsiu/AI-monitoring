#!/usr/bin/env python3
"""Quick test for LLM-based ignore logic."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from email_sender import _llm_classify_issue, _llm_decide_ignore
from datetime import datetime, timedelta
import json

print("=" * 60)
print("TEST 1: _llm_classify_issue")
print("=" * 60)

tests = [
    ("Kibana (SSCP Scheduled Job Monitoring)", "WARNING",
     "batch_failed count: 12, ScheduleSuccessCount: 458. AI Analysis: 12 batch jobs failed."),
    ("3PAR Storage (PROD)", "WARNING",
     "CPG SSD_r6 usage at 87%. No unprotected volumes. Compaction ratio 1.8:1."),
    ("Prometheus (K8s Metrics)", "WARNING",
     "kube-proxy CPU throttling detected on 3 nodes. Usage stable over 24h."),
    ("Grafana (Computer Resources)", "NORMAL",
     "All panels OK. CPU and memory usage within normal range."),
]

for sys_name, sev, summary in tests:
    result = _llm_classify_issue(sys_name, sev, summary)
    print(f"\n  System: {sys_name}")
    print(f"  Result: {json.dumps(result, ensure_ascii=False)}")

print("\n" + "=" * 60)
print("TEST 2: _llm_decide_ignore")
print("=" * 60)

now = datetime.now()
entries = []

# Kibana: 6 days persistent WARNING, stable — should be downgraded or ignored
for i in range(6):
    d = now - timedelta(days=i)
    entries.append({
        "system_name": "Kibana (SSCP Scheduled Job Monitoring)",
        "date": d.strftime("%Y-%m-%d"), "time": "04:00", "mtime": d,
        "severity": "WARNING",
        "summary": "batch_failed count: 3, ScheduleSuccessCount: 467. Stable, no escalation.",
        "keywords": ["batch_job_failure"],
        "llm_category": "batch_job", "llm_fingerprint": "SSCP batch minor failures",
        "llm_is_noise": False,
    })

# 3PAR: 5 days persistent, noise (no data at night)
for i in range(5):
    d = now - timedelta(days=i)
    entries.append({
        "system_name": "3PAR Storage (PROD)",
        "date": d.strftime("%Y-%m-%d"), "time": "03:00", "mtime": d,
        "severity": "WARNING",
        "summary": "Panel shows no results found for CPG utilization chart. Low traffic period.",
        "keywords": ["no_data_panels"],
        "llm_category": "no_data", "llm_fingerprint": "CPG chart no data at night",
        "llm_is_noise": True,
    })

# Prometheus: 4 days, escalating WARNING->HIGH
for i in range(4):
    d = now - timedelta(days=i)
    sev = "HIGH" if i < 2 else "WARNING"
    entries.append({
        "system_name": "Prometheus (K8s Metrics)",
        "date": d.strftime("%Y-%m-%d"), "time": "03:30", "mtime": d,
        "severity": sev,
        "summary": "kube-proxy CPU throttling on 5 nodes. Escalating from 3 to 5 nodes.",
        "keywords": ["k8s_daemonset", "cpu_throttle"],
        "llm_category": "k8s_resource", "llm_fingerprint": "kube-proxy CPU throttle escalating",
        "llm_is_noise": False,
    })

persistent = {
    "Kibana (SSCP Scheduled Job Monitoring)": {"batch_job_failure"},
    "3PAR Storage (PROD)": {"no_data_panels", "llm_monitoring_noise"},
    "Prometheus (K8s Metrics)": {"k8s_daemonset", "cpu_throttle"},
}

print(f"\n  Input: {len(entries)} entries, {len(persistent)} persistent systems")
result = _llm_decide_ignore(entries, persistent)

print(f"\n  Decisions:")
seen = set()
for e in result:
    key = e["system_name"]
    if key in seen:
        continue
    seen.add(key)
    action = e.get("llm_action", "?")
    reason = e.get("ignore_reason", "")
    print(f"    {key:50s} | {e['severity']:8s} -> {e['effective_severity']:8s} | action={action:10s} | {reason}")

print("\nDone.")
