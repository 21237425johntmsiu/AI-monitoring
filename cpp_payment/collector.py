"""Collect CPP payment metrics from Elasticsearch."""

import logging
from datetime import datetime, timezone, timedelta
from typing import Any

from es_client import es_query, count_query, agg_query

logger = logging.getLogger(__name__)

HKT = timezone(timedelta(hours=8))


def _today_hkt_range() -> tuple[str, str]:
    """Return (gte, lte) in ISO format for today HKT 05:30 to now."""
    now_hkt = datetime.now(HKT)
    today_start = now_hkt.replace(hour=5, minute=30, second=0, microsecond=0)
    if now_hkt < today_start:
        today_start -= timedelta(days=1)
    gte = today_start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return gte, "now"


def _hourly_agg(result: dict) -> list[dict]:
    """Extract hourly bucket data from aggregation result."""
    buckets = (
        result.get("aggregations", {})
        .get("by_hour", {})
        .get("buckets", [])
    )
    return [
        {"hour": b["key_as_string"], "count": b["doc_count"]}
        for b in buckets
    ]


def _count(q: dict, idx: str | None = None) -> int:
    """Run a count-only query."""
    return count_query(q, index=idx)


def _count_with_hourly(
    must_clauses: list, idx: str | None = None
) -> tuple[int, list[dict]]:
    """Count + hourly aggregation in one query."""
    body = {
        "size": 0,
        "query": {"bool": {"must": must_clauses}},
        "aggs": {
            "by_hour": {
                "date_histogram": {
                    "field": "@timestamp",
                    "interval": "hour",
                    "format": "HH:mm",
                    "time_zone": "+08:00",
                }
            }
        },
    }
    r = es_query(body, index=idx)
    total = r.get("hits", {}).get("total", {})
    cnt = total.get("value", 0) if isinstance(total, dict) else int(total)
    return cnt, _hourly_agg(r)


def collect_metrics() -> dict[str, Any]:
    """Collect all payment metrics and return structured report."""
    gte, lte = _today_hkt_range()
    tf = {"range": {"@timestamp": {"gte": gte, "lte": lte}}}
    logger.info("Collecting metrics: %s to %s", gte, lte)

    # ── Core payment flow ──────────────────────────────────────────
    orderpay = _count({
        "query": {"bool": {"must": [
            tf, {"match_phrase": {"message": "mep/pay/orderPay"}},
        ]}}
    })

    completed = _count({
        "query": {"bool": {"must": [
            tf,
            {"match_phrase": {"message": "pay/receivePayResult"}},
            {"match_phrase": {"message": '"status":"COMPLETED"'}},
        ]}}
    })

    rejected = _count({
        "query": {"bool": {"must": [
            tf,
            {"match_phrase": {"message": "pay/receivePayResult"}},
            {"match_phrase": {"message": '"status":"REJECTED"'}},
        ]}}
    })

    open_count = _count({
        "query": {"bool": {"must": [
            tf,
            {"match_phrase": {"message": "pay/receivePayResult"}},
            {"match_phrase": {"message": '"status":"OPEN"'}},
        ]}}
    })

    # ── Error codes (with hourly breakdown) ────────────────────────
    err_12005, err_12005_hourly = _count_with_hourly([
        tf,
        {"match_phrase": {"message": "pay/receivePayResult"}},
        {"match_phrase": {"message": "12005124"}},
    ])

    err_901, err_901_hourly = _count_with_hourly([
        tf,
        {"match_phrase": {"message": "pay/receivePayResult"}},
        {"match_phrase": {"message": "00000901"}},
    ])

    eod_limit = _count({
        "query": {"bool": {"must": [
            tf, {"match_phrase": {"message": "EOD LIMIT REACHED"}},
        ]}}
    })

    # ── Compensate tasks (with hourly + final_state filter) ────────
    comp_body = {
        "size": 0,
        "query": {"bool": {"must": [
            tf, {"match_phrase": {"message": "compensateTask"}},
        ]}},
        "aggs": {
            "by_hour": {
                "date_histogram": {
                    "field": "@timestamp",
                    "interval": "hour",
                    "format": "HH:mm",
                    "time_zone": "+08:00",
                }
            },
            "final_state": {
                "filter": {"match_phrase": {"message": "is final state"}}
            },
        },
    }
    r_comp = es_query(comp_body)
    compensate_total = (
        r_comp.get("hits", {}).get("total", {}).get("value", 0)
    )
    compensate_final = (
        r_comp.get("aggregations", {}).get("final_state", {}).get("doc_count", 0)
    )
    compensate_hourly = _hourly_agg(r_comp)

    # ── sscp-payment ERROR logs ────────────────────────────────────
    payment_errors, payment_errors_hourly = _count_with_hourly([
        tf,
        {"match_phrase": {"kubernetes.container.name": "sscp-payment"}},
        {"term": {"level": "ERROR"}},
    ])

    # ── orderPay hourly breakdown ──────────────────────────────────
    _, orderpay_hourly = _count_with_hourly([
        tf, {"match_phrase": {"message": "mep/pay/orderPay"}},
    ])

    # ── Stuck orders (OPEN action, no COMPLETED action) ────────────
    stuck_body = {
        "size": 0,
        "query": {"bool": {
            "must": [
                tf,
                {"match_phrase": {"message": "pay/receivePayResult"}},
                {"match_phrase": {"message": '"statusResult":"OPEN"'}},
            ],
            "must_not": [
                {"match_phrase": {"message": '"statusResult":"COMPLETED"'}},
            ],
        }},
    }
    stuck_orders = es_query(stuck_body).get("hits", {}).get("total", {}).get("value", 0)

    # ── Pending estimate ───────────────────────────────────────────
    pending = max(0, orderpay - completed - rejected)
    pending_ratio = pending / max(orderpay, 1)

    now_hkt = datetime.now(HKT).strftime("%Y-%m-%d %H:%M:%S")
    return {
        "timestamp": now_hkt,
        "time_range": {"gte": gte, "lte": lte},
        "orderpay": orderpay,
        "completed": completed,
        "rejected": rejected,
        "open_count": open_count,
        "stuck_orders": stuck_orders,
        "pending": pending,
        "pending_ratio": round(pending_ratio, 4),
        "errors": {
            "12005124": err_12005,
            "12005124_hourly": err_12005_hourly,
            "00000901": err_901,
            "00000901_hourly": err_901_hourly,
            "eod_limit_reached": eod_limit,
        },
        "compensate": {
            "total": compensate_total,
            "final_state": compensate_final,
            "hourly": compensate_hourly,
        },
        "payment_errors": {
            "total": payment_errors,
            "hourly": payment_errors_hourly,
        },
        "hourly": {
            "orderpay": orderpay_hourly,
        },
    }
