"""Monitor Prometheus scrape target health."""

from prometheus.config import THRESHOLDS


def check_targets(targets_response):
    """Parse targets API response into a structured TargetReport.

    Args:
        targets_response: Raw JSON from GET /api/v1/targets

    Returns:
        dict with keys: total_targets, healthy_targets, unhealthy_targets,
                        down_targets, slow_scrapes
    """
    data = targets_response.get("data", {})
    active_targets = data.get("activeTargets", [])

    down_targets = []
    slow_scrapes = []
    healthy_count = 0
    scrape_threshold = THRESHOLDS["scrape_duration_seconds"]

    for target in active_targets:
        labels = target.get("labels", {})
        health = target.get("health", "unknown")
        scrape_duration = target.get("lastScrapeDuration", 0)

        if health == "down":
            down_targets.append({
                "job": labels.get("job", "unknown"),
                "instance": labels.get("instance", "unknown"),
                "health": health,
                "last_error": target.get("lastError", ""),
                "last_scrape": target.get("lastScrape", ""),
                "scrape_duration_seconds": scrape_duration,
            })
        else:
            healthy_count += 1

        if scrape_duration > scrape_threshold:
            slow_scrapes.append({
                "job": labels.get("job", "unknown"),
                "instance": labels.get("instance", "unknown"),
                "scrape_duration_seconds": scrape_duration,
            })

    return {
        "total_targets": len(active_targets),
        "healthy_targets": healthy_count,
        "unhealthy_targets": len(down_targets),
        "down_targets": down_targets,
        "slow_scrapes": slow_scrapes,
    }
