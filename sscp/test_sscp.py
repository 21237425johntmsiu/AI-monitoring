"""Tests for SSCP Schedule Jobs Monitor utility functions."""

import datetime
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


class TestParseDatetime:
    """Tests for datetime parsing in run_jobs_check.py."""

    def setup_method(self):
        from run_jobs_check import parse_datetime
        self.parse = parse_datetime

    def test_parse_ddmmyy_hms(self):
        """Parse DD/MM/YY HH:MM:SS format."""
        result = self.parse("15/05/26 03:00:00")
        assert result is not None
        assert result.day == 15
        assert result.month == 5
        assert result.year == 2026
        assert result.hour == 3
        assert result.minute == 0
        assert result.second == 0

    def test_parse_dmyyyy_hms(self):
        """Parse DD/MM/YYYY HH:MM:SS format."""
        result = self.parse("15/05/2026 03:00:00")
        assert result is not None
        assert result.year == 2026

    def test_parse_empty_string(self):
        """Empty string returns None."""
        assert self.parse("") is None
        assert self.parse(None) is None

    def test_parse_invalid_format(self):
        """Invalid format returns None."""
        assert self.parse("2026-05-15") is None
        assert self.parse("not a date") is None


class TestIsWithinToday:
    """Tests for date validation."""

    def setup_method(self):
        from run_jobs_check import is_within_today
        self.check = is_within_today

    def test_today_date_returns_true(self):
        """Today's date should return True."""
        today = datetime.datetime.now().strftime("%d/%m/%y %H:%M:%S")
        ok, msg = self.check(today)
        assert ok is True

    def test_yesterday_date_returns_false(self):
        """Yesterday's date should return False."""
        yesterday = (datetime.datetime.now() - datetime.timedelta(days=1))
        yesterday_str = yesterday.strftime("%d/%m/%y %H:%M:%S")
        ok, msg = self.check(yesterday_str)
        assert ok is False

    def test_empty_string_returns_false(self):
        """Empty string returns False."""
        ok, msg = self.check("")
        assert ok is False

    def test_invalid_date_returns_false(self):
        """Invalid date returns False."""
        ok, msg = self.check("not a date")
        assert ok is False


class TestBuildReport:
    """Tests for report building."""

    def setup_method(self):
        from run_jobs_check import build_report
        self.build = build_report

    def test_all_ok_produces_normal_severity(self):
        """All jobs OK produces NORMAL severity."""
        results = [
            {"job": "test1", "status": "OK", "datetime_ok": True, "datetime_msg": "ok", "detail": {}},
            {"job": "test2", "status": "OK", "datetime_ok": True, "datetime_msg": "ok", "detail": {}},
        ]
        report = self.build(results)
        assert report["severity"] == "NORMAL"

    def test_one_fail_produces_warning(self):
        """One failing job produces WARNING severity."""
        results = [
            {"job": "test1", "status": "OK", "datetime_ok": True, "datetime_msg": "ok", "detail": {}},
            {"job": "test2", "status": "ERROR", "datetime_ok": False, "datetime_msg": "failed", "detail": None},
        ]
        report = self.build(results)
        assert report["severity"] == "WARNING"

    def test_report_group_sub_jobs(self):
        """Report group with sub-jobs."""
        results = [
            {
                "job": "report",
                "is_report_group": True,
                "datetime_ok": False,
                "datetime_msg": "Checked 2 sub-jobs",
                "sub_jobs": [
                    {"datetime_ok": True},
                    {"datetime_ok": False},
                ],
            },
        ]
        report = self.build(results)
        assert report["severity"] == "WARNING"
        assert report["jobs"][0]["name"] == "report"

    def test_report_contains_timestamp(self):
        """Report always contains a timestamp."""
        results = [
            {"job": "test1", "status": "OK", "datetime_ok": True, "datetime_msg": "ok", "detail": {}},
        ]
        report = self.build(results)
        assert "timestamp" in report
        assert "severity" in report
        assert "jobs" in report


class TestSaveReport:
    """Tests for report saving."""

    def setup_method(self):
        from run_jobs_check import save_report, LOG_DIR
        self.save = save_report
        self.log_dir = LOG_DIR

    def test_save_report_creates_file(self):
        """Saving a report creates a file in logs/."""
        report = {
            "timestamp": "2026-05-16 02:00:00 CST",
            "severity": "NORMAL",
            "jobs": [
                {"name": "test1", "job": "test1", "status": "OK", "datetime_ok": True, "datetime_msg": "ok", "detail": {
                    "last_execute_time": "16/05/26 02:00:00",
                    "task_status": "Succeeded",
                    "fail_times": "0",
                }},
            ],
        }
        self.save(report)
        # Check that a file was created
        files = list(self.log_dir.glob("sscp_jobs_*.txt"))
        assert len(files) > 0
        # Clean up - keep only latest 5
        files.sort(key=lambda f: f.stat().st_mtime)
        for f in files[:-5]:
            f.unlink()


class TestDingtalkSender:
    """Tests for DingTalk sender module."""

    def setup_method(self):
        # Clear webhook URL to prevent actual sends
        os.environ["DINGTALK_WEBHOOK_URL"] = ""
        from dingtalk_sender import send_via_webhook, _write_log
        self.send = send_via_webhook
        self.write_log = _write_log

    def test_write_log_creates_file(self):
        """Writing a log creates a file."""
        self.write_log("test message")
        from dingtalk_sender import LOG_DIR
        files = list(Path(LOG_DIR).glob("ding_send_*.txt"))
        assert len(files) > 0

    def test_send_without_webhook_returns_ok(self):
        """Send with no webhook URL returns ok."""
        result = self.send("test message")
        assert result["errcode"] == 0
        assert result["errmsg"] == "ok"
