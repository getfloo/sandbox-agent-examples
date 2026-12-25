"""Resolve a London calendar entry without reading or changing the system clock."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from london import CASES

LONDON = ZoneInfo("Europe/London")


def candidates(wall):
    if wall.tzinfo is not None:
        raise ValueError("supply local fields and the offset separately")
    result = {}
    for fold in (0, 1):
        instant = wall.replace(tzinfo=LONDON, fold=fold).astimezone(timezone.utc)
        back = instant.astimezone(LONDON)
        if back.replace(tzinfo=None) == wall:
            result[back.strftime("%z")] = instant
    return result


def resolve(wall, offset=None):
    options = candidates(wall)
    if not options:
        raise ValueError("nonexistent time")
    if offset is None:
        if len(options) != 1:
            raise ValueError("choose an offset")
        return next(iter(options.values()))
    if offset not in options:
        raise ValueError("invalid offset")
    return options[offset]


def replay():
    # Reverse the four UTC examples, including both occurrences of 01:30.
    for stamp, (display, fold) in CASES:
        utc = datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)
        clock, offset = display.split()
        wall = datetime.combine(utc.date(), datetime.strptime(clock, "%H:%M").time())
        result = resolve(wall, offset)
        if result != utc or result.astimezone(LONDON).fold != fold:
            raise AssertionError((stamp, result))

    gap = datetime(2026, 3, 29, 1, 30)
    repeated = datetime(2026, 10, 25, 1, 30)
    for wall, offset, reason in (
        (gap, None, "nonexistent time"), (gap, "+0000", "nonexistent time"),
        (gap, "+0100", "nonexistent time"), (repeated, None, "choose an offset"),
        (repeated, "+0200", "invalid offset"),
    ):
        try:
            resolve(wall, offset)
        except ValueError as exc:
            if str(exc) != reason:
                raise
        else:
            raise AssertionError((wall, offset))

    normal = datetime(2026, 3, 29, 2, 30)
    if resolve(normal) != datetime(2026, 3, 29, 1, 30, tzinfo=timezone.utc):
        raise AssertionError("unique time did not resolve")
    events = [resolve(repeated, offset) for offset in ("+0100", "+0000", "+0100")]
    if len(set(events)) != 2 or events[0] != events[2]:
        raise AssertionError("lost an event or duplicated a retry")
    print("March 01:30 rejected, 02:30 resolves to 01:30 UTC")
    print("October 01:30 requires an offset: +0100 -> 00:30 UTC, +0000 -> 01:30 UTC")
    print("2 distinct instants after 1 retry")


if __name__ == "__main__":
    replay()
