import pytest
import sys
import os
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from prometheus.metrics_query import (
    query_predefined_metrics,
    run_custom_query,
    run_range_query,
    parse_query_result,
)


def test_parse_query_result_vector():
    mock_result = {
        "status": "success",
        "data": {
            "resultType": "vector",
            "result": [
                {"metric": {"job": "node"}, "value": [1714392600.0, "42.5"]},
            ],
        },
    }
    parsed = parse_query_result(mock_result)

    assert len(parsed) == 1
    assert parsed[0]["metric"] == {"job": "node"}
    assert parsed[0]["value"] == "42.5"


def test_parse_query_result_matrix():
    mock_result = {
        "status": "success",
        "data": {
            "resultType": "matrix",
            "result": [
                {
                    "metric": {"job": "node"},
                    "values": [[1714392600.0, "42.5"], [1714392660.0, "43.1"]],
                }
            ],
        },
    }
    parsed = parse_query_result(mock_result)

    assert len(parsed) == 1
    assert len(parsed[0]["values"]) == 2


def test_parse_query_result_empty():
    mock_result = {"status": "success", "data": {"resultType": "vector", "result": []}}
    parsed = parse_query_result(mock_result)
    assert parsed == []


def test_run_custom_query():
    mock_client = MagicMock()
    mock_client.query_instant.return_value = {
        "status": "success",
        "data": {"resultType": "vector", "result": []},
    }

    result = run_custom_query(mock_client, "up")

    mock_client.query_instant.assert_called_once_with("up")
    assert result == []


def test_run_range_query():
    mock_client = MagicMock()
    mock_client.query_range.return_value = {
        "status": "success",
        "data": {"resultType": "matrix", "result": []},
    }

    result = run_range_query(mock_client, "up", hours=2)

    mock_client.query_range.assert_called_once()
    assert result == []


def test_query_predefined_metrics_runs_all():
    mock_client = MagicMock()
    mock_client.query_instant.return_value = {
        "status": "success",
        "data": {"resultType": "vector", "result": []},
    }

    results = query_predefined_metrics(mock_client)

    assert isinstance(results, dict)
    assert len(results) > 0
    assert mock_client.query_instant.call_count > 0
