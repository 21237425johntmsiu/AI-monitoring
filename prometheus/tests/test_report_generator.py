import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from prometheus.report_generator import generate_report, format_dingtalk_message


def test_generate_report_combines_all_sources():
    alert_report = {
        "active_alerts": [
            {
                "name": "etcdHighNumberOfFailedGRPCRequests",
                "state": "pending",
                "severity": "warning",
                "instance": "10.252.227.23:2379",
                "value": "100",
                "message": "Watch failures",
            }
        ],
        "total_active": 1,
        "severity": "WARNING",
    }
    target_report = {
        "down_targets": [],
        "slow_scrapes": [],
        "unhealthy_targets": 0,
        "total_targets": 10,
    }
    ai_analysis = {
        "summary": "etcd Watch requests failing",
        "severity": "WARNING",
        "risk_level": "HIGH",
    }
    metrics = {"up": [{"metric": {"job": "etcd"}, "value": "1"}]}

    report = generate_report(alert_report, target_report, metrics, ai_analysis)

    assert report["severity"] == "WARNING"
    assert report["active_alerts_count"] == 1
    assert report["ai_summary"] == "etcd Watch requests failing"
    assert report["ai_risk_level"] == "HIGH"


def test_format_dingtalk_message_creates_formatted_text():
    report = {
        "severity": "CRITICAL",
        "active_alerts_count": 2,
        "down_targets_count": 1,
        "ai_summary": "Critical etcd failure",
        "ai_risk_level": "CRITICAL",
        "alert_details": [
            {"name": "etcdNoLeader", "state": "firing", "severity": "critical", "instance": "10.0.0.1", "message": "No leader"},
        ],
    }

    msg = format_dingtalk_message(report)

    assert "[CRITICAL]" in msg
    assert "etcdNoLeader" in msg
    assert "Critical etcd failure" in msg


def test_format_dingtalk_message_normal():
    report = {
        "severity": "NORMAL",
        "active_alerts_count": 0,
        "down_targets_count": 0,
        "ai_summary": "All systems normal",
        "ai_risk_level": "LOW",
        "alert_details": [],
    }

    msg = format_dingtalk_message(report)

    assert "[NORMAL]" in msg
    assert "All systems normal" in msg
