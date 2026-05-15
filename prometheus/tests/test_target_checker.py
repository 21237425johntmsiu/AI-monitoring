import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from prometheus.target_checker import check_targets


def test_check_targets_identifies_down_targets():
    mock_response = {
        "status": "success",
        "data": {
            "activeTargets": [
                {
                    "labels": {"job": "kube-etcd", "instance": "10.252.227.23:2379"},
                    "scrapePool": "kube-etcd",
                    "lastError": "connection refused",
                    "lastScrape": "2026-04-29T16:25:00Z",
                    "lastScrapeDuration": 0.05,
                    "health": "down",
                },
                {
                    "labels": {"job": "node-exporter", "instance": "10.252.227.10:9100"},
                    "scrapePool": "node-exporter",
                    "lastError": "",
                    "lastScrape": "2026-04-29T16:30:00Z",
                    "lastScrapeDuration": 0.03,
                    "health": "up",
                },
            ],
            "droppedTargets": [],
        },
    }

    report = check_targets(mock_response)

    assert report["total_targets"] == 2
    assert report["healthy_targets"] == 1
    assert report["unhealthy_targets"] == 1
    assert len(report["down_targets"]) == 1
    assert report["down_targets"][0]["instance"] == "10.252.227.23:2379"
    assert report["down_targets"][0]["last_error"] == "connection refused"


def test_check_targets_identifies_slow_scrapes():
    mock_response = {
        "status": "success",
        "data": {
            "activeTargets": [
                {
                    "labels": {"job": "node-exporter", "instance": "10.252.227.10:9100"},
                    "scrapePool": "node-exporter",
                    "lastError": "",
                    "lastScrape": "2026-04-29T16:30:00Z",
                    "lastScrapeDuration": 45.2,
                    "health": "up",
                },
            ],
            "droppedTargets": [],
        },
    }

    report = check_targets(mock_response)

    assert len(report["slow_scrapes"]) == 1
    assert report["slow_scrapes"][0]["scrape_duration_seconds"] == 45.2


def test_check_targets_all_healthy():
    mock_response = {
        "status": "success",
        "data": {
            "activeTargets": [
                {
                    "labels": {"job": "kube-etcd", "instance": "10.252.227.23:2379"},
                    "scrapePool": "kube-etcd",
                    "lastError": "",
                    "lastScrape": "2026-04-29T16:30:00Z",
                    "lastScrapeDuration": 0.05,
                    "health": "up",
                },
            ],
            "droppedTargets": [],
        },
    }

    report = check_targets(mock_response)

    assert report["total_targets"] == 1
    assert report["healthy_targets"] == 1
    assert report["unhealthy_targets"] == 0
    assert report["down_targets"] == []
    assert report["slow_scrapes"] == []


def test_check_targets_empty():
    mock_response = {
        "status": "success",
        "data": {"activeTargets": [], "droppedTargets": []},
    }

    report = check_targets(mock_response)

    assert report["total_targets"] == 0
    assert report["healthy_targets"] == 0
    assert report["unhealthy_targets"] == 0
    assert report["down_targets"] == []
    assert report["slow_scrapes"] == []


def test_check_targets_down_and_slow():
    """A target that is both down AND slow should appear in both lists."""
    mock_response = {
        "status": "success",
        "data": {
            "activeTargets": [
                {
                    "labels": {"job": "kube-etcd", "instance": "10.252.227.23:2379"},
                    "scrapePool": "kube-etcd",
                    "lastError": "timeout",
                    "lastScrape": "2026-04-29T16:25:00Z",
                    "lastScrapeDuration": 60.5,
                    "health": "down",
                },
            ],
            "droppedTargets": [],
        },
    }

    report = check_targets(mock_response)

    assert report["unhealthy_targets"] == 1
    assert len(report["down_targets"]) == 1
    assert report["down_targets"][0]["scrape_duration_seconds"] == 60.5
    assert len(report["slow_scrapes"]) == 1
    assert report["slow_scrapes"][0]["scrape_duration_seconds"] == 60.5
