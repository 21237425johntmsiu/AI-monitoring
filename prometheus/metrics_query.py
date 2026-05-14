"""PromQL query runner for predefined and custom metrics."""

from datetime import datetime, timedelta, timezone


def parse_query_result(response):
    """Parse a Prometheus query response into a list of metric dicts.

    Handles both vector (instant) and matrix (range) result types.
    """
    data = response.get("data", {})
    result_type = data.get("resultType", "")
    results = data.get("result", [])

    parsed = []
    for r in results:
        item = {"metric": r.get("metric", {})}
        if result_type == "vector":
            ts, val = r.get("value", [None, None])
            item["timestamp"] = ts
            item["value"] = val
        elif result_type == "matrix":
            item["values"] = r.get("values", [])
        parsed.append(item)
    return parsed


def run_custom_query(client, promql):
    """Run an arbitrary PromQL instant query.

    Args:
        client: PrometheusClient instance
        promql: PromQL expression string

    Returns:
        List of parsed metric dicts
    """
    response = client.query_instant(promql)
    return parse_query_result(response)


def run_range_query(client, promql, hours=1, step="60s"):
    """Run a PromQL range query.

    Args:
        client: PrometheusClient instance
        promql: PromQL expression string
        hours: Number of hours to look back
        step: Query resolution step size

    Returns:
        List of parsed metric dicts with values array
    """
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=hours)
    response = client.query_range(
        promql,
        start=start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        end=end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        step=step,
    )
    return parse_query_result(response)


def query_predefined_metrics(client):
    """Run a set of predefined queries for known alert categories.

    Returns:
        Dict mapping query name to parsed results
    """
    queries = {
        "istio_cpu_usage": (
            "sum by(cluster, namespace, container_name, pod_name) "
            "(rate(container_cpu_usage_seconds_total{container_name=~\"istio.*\",pod_name!=\"\"}[1m]))"
        ),
        "istio_memory_usage": (
            "container_memory_rss{container_name=~\"istio.*\",pod_name!=\"\"}"
        ),
        "kafka_cpu_usage": (
            "sum by(cluster, namespace, container_name, pod_name) "
            "(rate(container_cpu_usage_seconds_total{container_name=~\"kafka-broker\",pod_name!=\"\"}[1m]))"
        ),
        "kafka_memory_usage": (
            "container_memory_rss{container_name=~\"kafka-broker\",pod_name!=\"\"}"
        ),
        "etcd_grpc_latency": (
            "histogram_quantile(0.99, sum by(job, instance, grpc_service, grpc_method, le) "
            "(rate(grpc_server_handling_seconds_bucket{grpc_type=\"unary\",job=~\".*etcd.*\"}[5m])))"
        ),
        "etcd_http_latency": (
            "histogram_quantile(0.99, rate(etcd_http_successful_duration_seconds_bucket[5m]))"
        ),
        "etcd_commit_duration": (
            "histogram_quantile(0.99, rate(etcd_disk_backend_commit_duration_seconds_bucket{job=~\".*etcd.*\"}[5m]))"
        ),
        "etcd_fsync_duration": (
            "histogram_quantile(0.99, rate(etcd_disk_wal_fsync_duration_seconds_bucket{job=~\".*etcd.*\"}[5m]))"
        ),
        "etcd_leader_changes": (
            "rate(etcd_server_leader_changes_seen_total{job=~\".*etcd.*\"}[15m])"
        ),
        "kube_api_health": "absent(up{job=\"apiserver\"} == 1)",
        "kube_controller_health": "absent(up{job=\"kube-controller-manager\"} == 1)",
        "kube_scheduler_health": "absent(up{job=\"kube-scheduler\"} == 1)",
        "kubelet_health": "absent(up{job=\"kubelet\"} == 1)",
        "up": "up",
    }

    results = {}
    for name, promql in queries.items():
        try:
            results[name] = run_custom_query(client, promql)
        except Exception as e:
            results[name] = {"error": str(e)}

    return results
