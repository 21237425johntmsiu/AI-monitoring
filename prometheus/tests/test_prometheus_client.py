import pytest
import responses
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from prometheus.prometheus_client import PrometheusClient, PrometheusAPIError

PROMETHEUS_API = "https://prometheus001.sscp.mtr.com.hk/api/v1/"


@responses.activate
def test_get_alerts_returns_parsed_data():
    mock_data = {
        "status": "success",
        "data": {
            "alerts": [
                {
                    "labels": {"alertname": "Watchdog", "severity": "none"},
                    "annotations": {"message": "Always firing"},
                    "state": "firing",
                    "activeAt": "2025-10-29T18:50:45.470372903Z",
                    "value": "1",
                }
            ]
        },
    }
    responses.add(responses.GET, f"{PROMETHEUS_API}alerts", json=mock_data, status=200)

    client = PrometheusClient()
    result = client.get_alerts()

    assert result["status"] == "success"
    assert len(result["data"]["alerts"]) == 1
    assert result["data"]["alerts"][0]["labels"]["alertname"] == "Watchdog"


@responses.activate
def test_get_alerts_with_state_filter():
    mock_data = {"status": "success", "data": {"alerts": []}}
    responses.add(
        responses.GET,
        f"{PROMETHEUS_API}alerts",
        match=[responses.matchers.query_param_matcher({"state": "active"})],
        json=mock_data,
        status=200,
    )

    client = PrometheusClient()
    result = client.get_alerts(state="active")

    assert result["status"] == "success"


@responses.activate
def test_get_rules_returns_rule_groups():
    mock_data = {
        "status": "success",
        "data": {
            "groups": [
                {
                    "name": "etcd",
                    "rules": [
                        {
                            "name": "etcdNoLeader",
                            "type": "alerting",
                            "labels": {"severity": "critical"},
                        }
                    ],
                }
            ]
        },
    }
    responses.add(responses.GET, f"{PROMETHEUS_API}rules", json=mock_data, status=200)

    client = PrometheusClient()
    result = client.get_rules()

    assert len(result["data"]["groups"]) == 1
    assert result["data"]["groups"][0]["name"] == "etcd"


@responses.activate
def test_query_instant_returns_vector():
    mock_data = {
        "status": "success",
        "data": {
            "resultType": "vector",
            "result": [
                {
                    "metric": {"job": "node-exporter"},
                    "value": [1714392600.0, "42.5"],
                }
            ],
        },
    }
    responses.add(
        responses.GET,
        f"{PROMETHEUS_API}query",
        match=[responses.matchers.query_param_matcher({"query": "up"})],
        json=mock_data,
        status=200,
    )

    client = PrometheusClient()
    result = client.query_instant("up")

    assert result["data"]["resultType"] == "vector"
    assert len(result["data"]["result"]) == 1


@responses.activate
def test_query_range_returns_matrix():
    mock_data = {
        "status": "success",
        "data": {
            "resultType": "matrix",
            "result": [
                {
                    "metric": {"job": "node-exporter"},
                    "values": [[1714392600.0, "42.5"], [1714392660.0, "43.1"]],
                }
            ],
        },
    }
    responses.add(
        responses.GET,
        f"{PROMETHEUS_API}query_range",
        json=mock_data,
        status=200,
    )

    client = PrometheusClient()
    result = client.query_range("up", start="2024-04-29T00:00:00Z", end="2024-04-29T01:00:00Z", step="60s")

    assert result["data"]["resultType"] == "matrix"


@responses.activate
def test_get_targets_returns_target_list():
    mock_data = {
        "status": "success",
        "data": {
            "activeTargets": [
                {
                    "discoveredLabels": {"__address__": "10.252.227.23:2379"},
                    "labels": {"job": "kube-etcd", "instance": "10.252.227.23:2379"},
                    "scrapePool": "kube-etcd",
                    "scrapeUrl": "https://10.252.227.23:2379/metrics",
                    "globalUrl": "https://10.252.227.23:2379",
                    "lastError": "",
                    "lastScrape": "2026-04-29T16:25:00Z",
                    "lastScrapeDuration": 0.05,
                    "health": "up",
                }
            ],
            "droppedTargets": [],
        },
    }
    responses.add(responses.GET, f"{PROMETHEUS_API}targets", json=mock_data, status=200)

    client = PrometheusClient()
    result = client.get_targets()

    assert len(result["data"]["activeTargets"]) == 1
    assert result["data"]["activeTargets"][0]["health"] == "up"


@responses.activate
def test_get_targets_metadata_returns_metadata():
    mock_data = {
        "status": "success",
        "data": [
            {
                "target": {"job": "kube-etcd", "instance": "10.252.227.23:2379"},
                "type": "counter",
                "help": "Total number of etcd requests",
                "unit": "",
            }
        ],
    }
    responses.add(responses.GET, f"{PROMETHEUS_API}targets/metadata", json=mock_data, status=200)

    client = PrometheusClient()
    result = client.get_targets_metadata()

    assert result["status"] == "success"
    assert len(result["data"]) == 1
    assert result["data"][0]["target"]["job"] == "kube-etcd"


@responses.activate
def test_api_error_raises_exception():
    responses.add(responses.GET, f"{PROMETHEUS_API}alerts", json={"error": "bad request"}, status=400)

    client = PrometheusClient()
    with pytest.raises(PrometheusAPIError):
        client.get_alerts()


@responses.activate
def test_connection_error_raises_exception():
    responses.add(responses.GET, f"{PROMETHEUS_API}alerts", body=Exception("Connection refused"))

    client = PrometheusClient()
    with pytest.raises(PrometheusAPIError):
        client.get_alerts()
