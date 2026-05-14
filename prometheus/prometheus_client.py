"""Core Prometheus HTTP API client."""

import requests
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

from prometheus.config import (
    PROMETHEUS_API,
    VERIFY_SSL,
    CONNECT_TIMEOUT,
    READ_TIMEOUT,
)


class PrometheusAPIError(Exception):
    """Raised when Prometheus API returns an error or connection fails."""

    def __init__(self, message, status_code=None, response=None):
        super().__init__(message)
        self.status_code = status_code
        self.response = response


class PrometheusClient:
    """Wrapper around the Prometheus HTTP API."""

    def __init__(self, base_url=PROMETHEUS_API, verify_ssl=VERIFY_SSL):
        self.base_url = base_url.rstrip("/") + "/"
        self.verify_ssl = verify_ssl
        self.session = requests.Session()
        self.session.verify = verify_ssl

    def _request(self, endpoint, params=None, max_retries=1):
        """Make a GET request to the Prometheus API with retry logic."""
        url = f"{self.base_url}{endpoint.lstrip('/')}"
        last_error = None

        for attempt in range(max_retries + 1):
            try:
                resp = self.session.get(
                    url,
                    params=params,
                    timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                )
                if resp.status_code >= 500 and attempt < max_retries:
                    last_error = f"Server error {resp.status_code}"
                    continue
                if resp.status_code != 200:
                    raise PrometheusAPIError(
                        f"API error: {resp.status_code} - {resp.text}",
                        status_code=resp.status_code,
                        response=resp,
                    )
                return resp.json()
            except PrometheusAPIError:
                raise
            except Exception as e:
                last_error = str(e)
                if attempt < max_retries:
                    continue
                raise PrometheusAPIError(f"Request failed: {last_error}") from e

    def get_alerts(self, state=None):
        """GET /api/v1/alerts - Returns active, pending, or inactive alerts."""
        params = {}
        if state:
            params["state"] = state
        return self._request("alerts", params=params)

    def get_rules(self, rule_type=None):
        """GET /api/v1/rules - Returns alert/recording rule groups."""
        params = {}
        if rule_type:
            params["type"] = rule_type
        return self._request("rules", params=params)

    def query_instant(self, promql, time=None):
        """GET /api/v1/query - Instant PromQL query."""
        params = {"query": promql}
        if time:
            params["time"] = time
        return self._request("query", params=params)

    def query_range(self, promql, start, end, step="60s"):
        """GET /api/v1/query_range - Range PromQL query."""
        params = {"query": promql, "start": start, "end": end, "step": step}
        return self._request("query_range", params=params)

    def get_targets(self, state=None):
        """GET /api/v1/targets - Active/dropped scrape targets."""
        params = {}
        if state:
            params["state"] = state
        return self._request("targets", params=params)

    def get_targets_metadata(self):
        """GET /api/v1/targets/metadata - Target metadata."""
        return self._request("targets/metadata")
