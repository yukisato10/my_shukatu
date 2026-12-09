"""Compare reporting-day boundaries without changing a property's timezone."""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def same_day_boundaries(left: str | None, right: str | None, start: date, end: date) -> bool:
    if not left or not right or end < start:
        return False
    try:
        zones = ZoneInfo(left), ZoneInfo(right)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    # Include the next day's start to check the entire final reporting day.
    for offset in range((end - start).days + 2):
        day = start + timedelta(days=offset)
        instants = [datetime.combine(day, time.min, tzinfo=zone).astimezone(timezone.utc) for zone in zones]
        if instants[0] != instants[1]:
            return False
    return True
