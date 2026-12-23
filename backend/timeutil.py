from datetime import datetime, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def utcnow() -> datetime:
    """Current UTC time as a naive datetime.

    The database (SQLite) stores naive UTC timestamps, so values written by
    this helper compare consistently with what is read back. Using
    ``datetime.now(timezone.utc)`` (then dropping the tzinfo) avoids the
    deprecated ``datetime.utcnow()``.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


def stats_zone(name: str | None) -> tzinfo:
    """Group UTC orders by the browser's calendar, defaulting to UTC for older clients."""
    if name and len(name) <= 128 and name.isascii():
        try:
            return ZoneInfo(name)
        except (ValueError, ZoneInfoNotFoundError, OSError):
            pass
    return timezone.utc
