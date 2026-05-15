import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from prometheus.alert_checker import check_alerts, classify_severity


def test_classify_severity_critical():
    alerts = [
        {"labels": {"alertname": "etcdNoLeader", "severity": "critical"}, "state": "firing"},
        {"labels": {"alertname": "Watchdog", "severity": "none"}, "state": "firing"},
    ]
    assert classify_severity(alerts) == "CRITICAL"


def test_classify_severity_warning():
    alerts = [
        {"labels": {"alertname": "etcdHighFsync", "severity": "warning"}, "state": "pending"},
        {"labels": {"alertname": "Watchdog", "severity": "none"}, "state": "firing"},
    ]
    assert classify_severity(alerts) == "WARNING"


def test_classify_severity_normal_watchdog_only():
    alerts = [
        {"labels": {"alertname": "Watchdog", "severity": "none"}, "state": "firing"},
    ]
    assert classify_severity(alerts) == "NORMAL"


def test_classify_severity_normal_no_alerts():
    assert classify_severity([]) == "NORMAL"


def test_check_alerts_parses_active_alerts():
    mock_response = {
        "status": "success",
        "data": {
            "alerts": [
                {
                    "labels": {
                        "alertname": "etcdHighNumberOfFailedGRPCRequests",
                        "severity": "warning",
                        "instance": "10.252.227.23:2379",
                        "grpc_method": "Watch",
                    },
                    "annotations": {
                        "message": "etcd cluster kube-etcd: 100% of requests for Watch failed",
                    },
                    "state": "pending",
                    "activeAt": "2026-04-29T08:21:03.905814293Z",
                    "value": "100",
                },
                {
                    "labels": {"alertname": "Watchdog", "severity": "none"},
                    "annotations": {"message": "Always firing"},
                    "state": "firing",
                    "activeAt": "2025-10-29T18:50:45.470372903Z",
                    "value": "1",
                },
            ]
        },
    }

    report = check_alerts(mock_response)

    assert report["total_active"] == 2
    assert report["by_severity"]["warning"] == 1
    assert report["by_severity"]["none"] == 1
    assert report["active_alerts"][0]["name"] == "etcdHighNumberOfFailedGRPCRequests"
    assert report["active_alerts"][0]["instance"] == "10.252.227.23:2379"
    assert report["severity"] == "WARNING"


def test_check_alerts_empty_alerts():
    mock_response = {"status": "success", "data": {"alerts": []}}
    report = check_alerts(mock_response)

    assert report["total_active"] == 0
    assert report["severity"] == "NORMAL"
    assert report["active_alerts"] == []
