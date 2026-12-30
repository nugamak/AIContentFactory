"""Resolve one account-local minute without silently choosing a DST fold or a nonexistent time."""
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from factory.backend.review.service import ReviewError


def scheduled_utc(local, timezone):
    try:
        wall = datetime.strptime(local, "%Y-%m-%dT%H:%M")
        zone = ZoneInfo(timezone)
        choices = {wall.replace(tzinfo=zone, fold=f).astimezone(UTC) for f in (0, 1)}
        valid = [d for d in choices if d.astimezone(zone).replace(tzinfo=None) == wall]
    except (ValueError, TypeError, OverflowError, ZoneInfoNotFoundError):
        raise ReviewError("SOCIAL_INVALID_TIME", "Invalid local date or time zone.", 422) from None
    if len(valid) != 1:
        raise ReviewError("SOCIAL_DST_TIME_AMBIGUOUS_OR_MISSING", "Choose an unambiguous local minute.", 422)
    return valid[0]
