#!/usr/bin/env python3
"""Clean up media and analysis log files older than 7 days across all monitors."""

import datetime
import glob
import os
from pathlib import Path

BASE = Path("/home/hermes")

MEDIA_DIRS = [
    BASE / "3par" / "media",
    BASE / "Zabbix" / "media",
    BASE / "prometheus" / "reports",
    BASE / "Kibana" / "media",
    BASE / "Grafana" / "media",
]

LOG_DIRS = [
    BASE / "Zabbix" / "logs",
    BASE / "prometheus" / "logs",
    BASE / "3par" / "logs",
    BASE / "Kibana" / "logs",
    BASE / "Grafana" / "logs",
]

# Sub-directories under log dirs that also need cleanup (mirrors prompts/ structure)
LOG_SUBDIRS = [
    "dashboard",
    "alerts",
]

RETENTION_DAYS = 7


def clean_dir(media_dir, pattern="*"):
    """Clean files older than RETENTION_DAYS in a directory."""
    if not media_dir.is_dir():
        return 0, 0

    now = datetime.datetime.now()
    deleted = 0
    freed = 0

    for fpath in media_dir.glob(pattern):
        if not fpath.is_file():
            continue
        age_days = (now - datetime.datetime.fromtimestamp(fpath.stat().st_mtime)).days
        if age_days >= RETENTION_DAYS:
            size = fpath.stat().st_size
            try:
                fpath.unlink()
                deleted += 1
                freed += size
                print(f"  Deleted: {fpath.name} ({age_days}d old, {size // 1024} KB)")
            except Exception as e:
                print(f"  Error deleting {fpath.name}: {e}")

    return deleted, freed


def main():
    total_deleted = 0
    total_freed = 0

    # Clean media directories
    for media_dir in MEDIA_DIRS:
        if not media_dir.is_dir():
            print(f"  SKIP (not found): {media_dir}")
            continue

        print(f"\nCleaning {media_dir} (files older than {RETENTION_DAYS} days)...")
        deleted, freed = clean_dir(media_dir)
        print(f"  → {deleted} files deleted, {freed // 1024 // 1024} MB freed")
        total_deleted += deleted
        total_freed += freed

    # Clean log directories
    for log_dir in LOG_DIRS:
        if not log_dir.is_dir():
            print(f"  SKIP (not found): {log_dir}")
            continue

        print(f"\nCleaning {log_dir} (analysis/ding_send files older than {RETENTION_DAYS} days)...")
        # Clean analysis files
        deleted_a, freed_a = clean_dir(log_dir, "*analysis_*.txt")
        # Clean ding_send files
        deleted_d, freed_d = clean_dir(log_dir, "ding_send_*.txt")
        deleted = deleted_a + deleted_d
        freed = freed_a + freed_d
        print(f"  → {deleted} files deleted, {freed // 1024} KB freed")
        total_deleted += deleted
        total_freed += freed

        # Clean prompt/response sub-directories (mirrors prompts/ structure)
        for subdir_name in LOG_SUBDIRS:
            subdir = log_dir / subdir_name
            if not subdir.is_dir():
                continue
            print(f"\nCleaning {subdir} (prompt/response files older than {RETENTION_DAYS} days)...")
            deleted_s, freed_s = clean_dir(subdir, "*_prompt.txt")
            deleted_r, freed_r = clean_dir(subdir, "*_response.json")
            deleted = deleted_s + deleted_r
            freed = freed_s + freed_r
            print(f"  → {deleted} files deleted, {freed // 1024} KB freed")
            total_deleted += deleted
            total_freed += freed

    print(f"\nTotal: {total_deleted} files deleted, {total_freed // 1024 // 1024} MB freed")


if __name__ == "__main__":
    main()
