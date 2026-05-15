# /root/agent/prometheus/tests/test_ai_analyzer.py
import pytest
import sys
import os
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from prometheus.ai_analyzer import (
    analyze_alerts,
    build_prompt,
    parse_ai_response,
    rule_based_fallback,
)


def test_build_prompt_contains_alert_data():
    alert_report = {
        "active_alerts": [
            {
                "name": "etcdHighNumberOfFailedGRPCRequests",
                "state": "pending",
                "severity": "warning",
                "instance": "10.252.227.23:2379",
                "value": "100",
                "message": "etcd cluster kube-etcd: 100% Watch failures",
            }
        ],
        "total_active": 1,
        "severity": "WARNING",
    }
    target_report = {
        "down_targets": [],
        "slow_scrapes": [],
        "unhealthy_targets": 0,
    }
    metrics = {}

    prompt = build_prompt(alert_report, target_report, metrics)

    assert "etcdHighNumberOfFailedGRPCRequests" in prompt
    assert "10.252.227.23:2379" in prompt
    assert "JSON" in prompt


def test_parse_ai_response_valid_json():
    ai_output = '''
    {
      "summary": "etcd Watch requests failing",
      "severity": "WARNING",
      "root_cause": "Network issue to etcd instance",
      "recommendations": ["Check etcd health", "Verify network"],
      "risk_level": "HIGH",
      "affected_services": ["etcd"]
    }
    '''
    result = parse_ai_response(ai_output)

    assert result["severity"] == "WARNING"
    assert result["risk_level"] == "HIGH"
    assert len(result["recommendations"]) == 2


def test_parse_ai_response_no_json():
    result = parse_ai_response("This is not JSON at all")
    assert result is None


def test_parse_ai_response_partial_json():
    ai_output = "Some text before\n{\"summary\": \"test\", \"severity\": \"NORMAL\", \"root_cause\": \"\", \"recommendations\": [], \"risk_level\": \"LOW\", \"affected_services\": []}\nSome text after"
    result = parse_ai_response(ai_output)

    assert result is not None
    assert result["summary"] == "test"


def test_rule_based_fallback():
    alert_report = {
        "active_alerts": [
            {"name": "etcdNoLeader", "severity": "critical", "state": "firing"}
        ],
        "total_active": 1,
        "severity": "CRITICAL",
    }
    target_report = {"down_targets": [{"instance": "10.0.0.1", "job": "etcd"}]}

    result = rule_based_fallback(alert_report, target_report)

    assert result["severity"] == "CRITICAL"
    assert result["risk_level"] == "CRITICAL"
    assert len(result["recommendations"]) > 0


def test_analyze_alerts_calls_dashscope():
    alert_report = {"active_alerts": [], "total_active": 0, "severity": "NORMAL"}
    target_report = {"down_targets": [], "slow_scrapes": [], "unhealthy_targets": 0}
    metrics = {}

    with patch("prometheus.ai_analyzer.call_dashscope") as mock_call:
        mock_call.return_value = (
            '{"summary": "All clear", "severity": "NORMAL", "root_cause": "", '
            '"recommendations": [], "risk_level": "LOW", "affected_services": []}'
        )

        result = analyze_alerts(alert_report, target_report, metrics)

        mock_call.assert_called_once()
        assert result["severity"] == "NORMAL"


def test_analyze_alerts_fallback_on_failure():
    alert_report = {"active_alerts": [], "total_active": 0, "severity": "NORMAL"}
    target_report = {"down_targets": [], "slow_scrapes": [], "unhealthy_targets": 0}
    metrics = {}

    with patch("prometheus.ai_analyzer.call_dashscope", side_effect=Exception("API down")):
        result = analyze_alerts(alert_report, target_report, metrics)

        assert result["severity"] == "NORMAL"
        assert "fallback" in result.get("source", "")
