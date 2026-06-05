"""Media file manager — screenshot persistence and cleanup."""

from __future__ import annotations

import datetime
import logging
import shutil
from pathlib import Path

from ..config import MEDIA_DIR, MEDIA_RETENTION_DAYS

logger = logging.getLogger(__name__)


def save_screenshot(
    image_bytes: bytes,
    dashboard_key: str,
    timestamp: str | None = None,
) -> str:
    """Save screenshot bytes to MEDIA_DIR.

    Parameters
    ----------
    image_bytes : bytes
        Raw PNG image data.
    dashboard_key : str
        Dashboard identifier used in the filename.
    timestamp : str, optional
        Timestamp string (default: ``%Y%m%d_%H%M%S``).

    Returns
    -------
    str
        Absolute path to the saved screenshot.
    """
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    if timestamp is None:
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{dashboard_key}_{timestamp}.png"
    filepath = MEDIA_DIR / filename
    filepath.write_bytes(image_bytes)
    logger.debug("Screenshot saved: %s", filepath)
    return str(filepath)


def cleanup_old_media(days: int | None = None) -> tuple[int, int]:
    """Delete media files older than *days*.

    Parameters
    ----------
    days : int, optional
        Retention period (default: ``MEDIA_RETENTION_DAYS`` from config).

    Returns
    -------
    tuple[int, int]
        ``(deleted_count, freed_bytes)``
    """
    if days is None:
        days = MEDIA_RETENTION_DAYS

    logger.info("Cleaning up media files older than %d day(s)...", days)
    now = datetime.datetime.now()
    deleted = 0
    freed = 0

    if not MEDIA_DIR.exists():
        logger.debug("MEDIA_DIR does not exist, nothing to clean")
        return 0, 0

    for item in MEDIA_DIR.iterdir():
        age_days = (now - datetime.datetime.fromtimestamp(item.stat().st_mtime)).days
        if age_days >= days:
            try:
                size = item.stat().st_size
                if item.is_file():
                    item.unlink()
                elif item.is_dir():
                    # Calculate total size before removing directory
                    dir_size = sum(f.stat().st_size for f in item.rglob("*") if f.is_file())
                    size = dir_size
                    shutil.rmtree(item)
                deleted += 1
                freed += size
                logger.debug("  Deleted: %s (%d days old)", item.name, age_days)
            except Exception as exc:
                logger.warning("  Error deleting %s: %s", item.name, exc)

    logger.info("Cleanup: %d files deleted, %d bytes freed", deleted, freed)
    return deleted, freed
