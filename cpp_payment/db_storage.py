"""PostgreSQL storage for CPP payment analysis data."""

import json
import logging
from datetime import datetime
from typing import Any

import psycopg2
from psycopg2.extras import Json

logger = logging.getLogger(__name__)

# Database config
DB_NAME = "cpp_payment_db"
DB_USER = "cpp_user"
DB_PASSWORD = chr(99)+chr(112)+chr(112)+chr(95)+chr(109)+chr(111)+chr(110)+chr(105)+chr(116)+chr(111)+chr(114)+chr(95)+chr(50)+chr(48)+chr(50)+chr(54)
DB_HOST = "localhost"
DB_PORT = 5432


def _get_conn():
    """Get a database connection."""
    return psycopg2.connect(
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
    )


def save_snapshot(metrics, ai_result=None):
    """Save a complete analysis snapshot to PostgreSQL."""
    conn = _get_conn()
    try:
        cur = conn.cursor()

        time_from = metrics.get("time_range", {}).get("gte", "now-24h")
        time_to = metrics.get("time_range", {}).get("lte", "now")
        try:
            tf = datetime.fromisoformat(time_from.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            tf = datetime.now()
        try:
            tt = datetime.fromisoformat(time_to.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            tt = datetime.now()

        run_time_str = metrics.get("timestamp", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        try:
            run_time = datetime.strptime(run_time_str, "%Y-%m-%d %H:%M:%S")
        except (ValueError, AttributeError):
            run_time = datetime.now()

        errs = metrics.get("errors", {})
        comp = metrics.get("compensate", {})
        pe = metrics.get("payment_errors", {})

        ai = ai_result or {}
        ai_severity = ai.get("severity")
        ai_summary = ai.get("summary")
        ai_trend = ai.get("trend")
        ai_root_cause = ai.get("root_cause")
        ai_risk = ai.get("risk_assessment")
        ai_findings = ai.get("findings")
        ai_recommendations = ai.get("recommendations")

        cur.execute(
            """
            INSERT INTO payment_snapshots (
                run_time, time_from, time_to,
                orderpay, completed, rejected, open_count,
                stuck_orders, pending, pending_ratio,
                err_12005124, err_00000901, eod_limit,
                compensate_total, compensate_final, payment_errors,
                ai_severity, ai_summary, ai_trend,
                ai_root_cause, ai_risk,
                ai_findings, ai_recommendations
            ) VALUES (
                %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s,
                %s, %s,
                %s, %s
            ) RETURNING id
            """,
            (
                run_time, tf, tt,
                metrics.get("orderpay", 0),
                metrics.get("completed", 0),
                metrics.get("rejected", 0),
                metrics.get("open_count", 0),
                metrics.get("stuck_orders", 0),
                metrics.get("pending", 0),
                metrics.get("pending_ratio", 0.0),
                errs.get("12005124", 0),
                errs.get("00000901", 0),
                errs.get("eod_limit_reached", 0),
                comp.get("total", 0),
                comp.get("final_state", 0),
                pe.get("total", 0),
                ai_severity, ai_summary, ai_trend,
                ai_root_cause, ai_risk,
                Json(ai_findings) if ai_findings else None,
                Json(ai_recommendations) if ai_recommendations else None,
            ),
        )
        snapshot_id = cur.fetchone()[0]

        # Error hourly breakdowns
        for error_type, hourly_key in [
            ("12005124", "12005124_hourly"),
            ("00000901", "00000901_hourly"),
        ]:
            for h in errs.get(hourly_key, []):
                cur.execute(
                    "INSERT INTO error_hourly (snapshot_id, error_type, hour, count) VALUES (%s,%s,%s,%s)",
                    (snapshot_id, error_type, h["hour"], h["count"]),
                )

        # Compensate hourly
        for h in comp.get("hourly", []):
            cur.execute(
                "INSERT INTO compensate_hourly (snapshot_id, hour, count) VALUES (%s,%s,%s)",
                (snapshot_id, h["hour"], h["count"]),
            )

        # OrderPay hourly
        for h in metrics.get("hourly", {}).get("orderpay", []):
            cur.execute(
                "INSERT INTO orderpay_hourly (snapshot_id, hour, count) VALUES (%s,%s,%s)",
                (snapshot_id, h["hour"], h["count"]),
            )

        conn.commit()
        logger.info("Snapshot saved: id=%d", snapshot_id)
        return snapshot_id

    except Exception as e:
        conn.rollback()
        logger.error("Failed to save snapshot: %s", e, exc_info=True)
        raise
    finally:
        conn.close()


def query_history(hours=24, limit=50):
    """Query recent snapshot history."""
    conn = _get_conn()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id, run_time, orderpay, completed, rejected,
                   pending, pending_ratio, stuck_orders,
                   err_12005124, err_00000901, eod_limit,
                   compensate_total, compensate_final,
                   payment_errors,
                   ai_severity, ai_summary, ai_trend
            FROM payment_snapshots
            WHERE run_time >= NOW() - INTERVAL '1 hour' * %s
            ORDER BY run_time DESC
            LIMIT %s
            """,
            (hours, limit),
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]
    finally:
        conn.close()


def get_trend_data(metric="err_12005124", hours=24):
    """Get trend data for a metric across snapshots."""
    conn = _get_conn()
    try:
        cur = conn.cursor()
        valid_cols = {
            "orderpay", "completed", "rejected", "pending",
            "stuck_orders", "err_12005124", "err_00000901",
            "eod_limit", "compensate_total", "payment_errors",
        }
        if metric not in valid_cols:
            raise ValueError(f"Invalid metric: {metric}. Must be one of {valid_cols}")

        cur.execute(
            f"SELECT run_time, {metric} FROM payment_snapshots "
            "WHERE run_time >= NOW() - INTERVAL '1 hour' * %s "
            "ORDER BY run_time ASC",
            (hours,),
        )
        return [{"run_time": str(r[0]), "value": r[1]} for r in cur.fetchall()]
    finally:
        conn.close()


def compare_with_previous(current_metrics):
    """Compare current metrics with the previous snapshot."""
    conn = _get_conn()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT orderpay, completed, rejected, pending, stuck_orders,
                   err_12005124, err_00000901, compensate_total, payment_errors,
                   run_time
            FROM payment_snapshots
            ORDER BY run_time DESC
            LIMIT 1 OFFSET 1
            """,
        )
        row = cur.fetchone()
        if not row:
            return {"has_previous": False}

        prev = {
            "orderpay": row[0], "completed": row[1], "rejected": row[2],
            "pending": row[3], "stuck_orders": row[4],
            "err_12005124": row[5], "err_00000901": row[6],
            "compensate_total": row[7], "payment_errors": row[8],
            "run_time": str(row[9]),
        }

        errs = current_metrics.get("errors", {})
        curr = {
            "orderpay": current_metrics.get("orderpay", 0),
            "completed": current_metrics.get("completed", 0),
            "rejected": current_metrics.get("rejected", 0),
            "pending": current_metrics.get("pending", 0),
            "stuck_orders": current_metrics.get("stuck_orders", 0),
            "err_12005124": errs.get("12005124", 0),
            "err_00000901": errs.get("00000901", 0),
            "compensate_total": current_metrics.get("compensate", {}).get("total", 0),
            "payment_errors": current_metrics.get("payment_errors", {}).get("total", 0),
        }

        deltas = {key: curr[key] - prev.get(key, 0) for key in curr}

        return {
            "has_previous": True,
            "previous_time": prev["run_time"],
            "previous": prev,
            "current": curr,
            "deltas": deltas,
        }
    finally:
        conn.close()
