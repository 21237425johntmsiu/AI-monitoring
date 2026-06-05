"""Capture module - browser, login, dashboard, DOM extraction."""

from .login import login_and_capture_tokens
from .dashboard import capture_single_dashboard, capture_all_dashboards
from .dom_extractor import extract_metrics, save_dashboard_analysis
