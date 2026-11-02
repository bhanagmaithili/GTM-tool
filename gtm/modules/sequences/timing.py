"""When a step happens: a wait in business days, days or hours, landing inside the person's sending hours.

Times are stored in UTC (naive, like the rest of the database) and reasoned about in the prospect's own time zone:
a step due at 2am their time waits for the window to open; weekends and holidays in their region are skipped.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = ZoneInfo("UTC")


@dataclass(frozen=True)
class Window:
    start: time
    end: time
    days: frozenset[int]  # 0 is Monday
    holidays: frozenset[date]


def hhmm(value: object, default: time) -> time:
    try:
        hours, minutes = str(value).split(":")
        return time(int(hours), int(minutes))
    except (TypeError, ValueError):
        return default


def zone(name: str | None, fallback: str = "UTC") -> ZoneInfo:
    for candidate in (name, fallback, "UTC"):
        try:
            if candidate:
                return ZoneInfo(candidate)
        except (ZoneInfoNotFoundError, ValueError):
            continue
    return UTC


def region_of(tz_name: str | None) -> str:
    """The holiday region a time zone belongs to (Settings → Sequences lists holidays by region)."""
    name = tz_name or ""
    if name.startswith("America/"):
        return "americas"
    if name.startswith("Europe/"):
        return "europe"
    if name in ("Asia/Kolkata", "Asia/Calcutta"):
        return "india"
    if name.startswith(("Asia/", "Australia/", "Pacific/")):
        return "apac"
    return "other"


def window_for(settings: dict, overrides: dict | None, tz_name: str | None) -> Window:
    """The sending hours for one person: the sequence's own hours when set, else the workspace's; their region's holidays.
    Someone with no time zone of their own runs on the workspace's (``settings["workspace_timezone"]``), holidays included."""
    merged = {**settings, **{k: v for k, v in (overrides or {}).items() if v not in (None, "", [])}}
    region = region_of(tz_name or settings.get("workspace_timezone"))
    holidays = set()
    for item in settings.get("holidays") or []:
        if isinstance(item, dict) and item.get("region", "all") in ("all", region):
            try:
                holidays.add(date.fromisoformat(str(item.get("date"))))
            except ValueError:
                continue
    days = frozenset(int(d) for d in (merged.get("days") or [0, 1, 2, 3, 4]) if str(d).isdigit() and 0 <= int(d) <= 6)
    start, end = hhmm(merged.get("window_start"), time(9)), hhmm(merged.get("window_end"), time(17))
    if end <= start:
        start, end = time(9), time(17)
    return Window(start=start, end=end, days=days or frozenset({0, 1, 2, 3, 4}), holidays=frozenset(holidays))


def _working(day: date, window: Window) -> bool:
    return day.weekday() in window.days and day not in window.holidays


def fit(local: datetime, window: Window) -> datetime:
    """The first moment at or after ``local`` (timezone-aware) inside the sending hours."""
    tz = local.tzinfo
    day = local.date()
    for _ in range(400):
        if _working(day, window):
            start = datetime.combine(day, window.start, tzinfo=tz)
            end = datetime.combine(day, window.end, tzinfo=tz)
            if local <= start:
                return start
            if local < end:
                return local
        day += timedelta(days=1)
        local = datetime.combine(day, time(0), tzinfo=tz)
    return local


def add_business_days(local: datetime, count: int, window: Window) -> datetime:
    day = local.date()
    added = 0
    while added < count:
        day += timedelta(days=1)
        if _working(day, window):
            added += 1
    return datetime.combine(day, local.timetz())


def due_after(base: datetime, amount: int, unit: str, tz: ZoneInfo, window: Window, jitter_minutes: int = 0) -> datetime:
    """When a step waiting ``amount`` ``unit`` after ``base`` (UTC, naive) happens, as UTC naive."""
    local = base.replace(tzinfo=UTC).astimezone(tz)
    amount = max(0, int(amount or 0))
    if unit == "hours":
        target = local + timedelta(hours=amount)
    elif unit == "days":
        target = local + timedelta(days=amount)
    else:
        target = add_business_days(local, amount, window)
    when = fit(target, window)
    if jitter_minutes > 0:
        shifted = when + timedelta(minutes=jitter_minutes)
        if shifted.date() != when.date() or shifted.time() >= window.end:
            # Past closing: the same few minutes after the next opening instead.
            opening = fit(shifted, window)
            shifted = opening + timedelta(minutes=jitter_minutes)
            if shifted.time() >= window.end:
                shifted = opening
        when = shifted
    return when.astimezone(UTC).replace(tzinfo=None)


def in_window(moment: datetime, tz: ZoneInfo, window: Window) -> bool:
    local = moment.replace(tzinfo=UTC).astimezone(tz)
    return fit(local, window) == local


def next_open(moment: datetime, tz: ZoneInfo, window: Window, jitter_minutes: int = 0) -> datetime:
    """The next moment the window is open at or after ``moment`` (UTC naive), plus a little jitter."""
    return due_after(moment, 0, "hours", tz, window, jitter_minutes)


def opening_on(day: date, tz_name: str | None, settings: dict) -> datetime:
    """When the working day opens on this date where they are, as UTC naive. "Ask me on the 5th" means their 5th, not midnight in UTC."""
    tz = zone(tz_name, settings.get("workspace_timezone") or "UTC")
    return datetime.combine(day, window_for(settings, None, tz_name).start, tzinfo=tz).astimezone(UTC).replace(tzinfo=None)


def day_start(moment: datetime, tz: ZoneInfo) -> datetime:
    """Midnight of ``moment``'s day in ``tz``, as UTC naive: where a daily cap's count starts."""
    local = moment.replace(tzinfo=UTC).astimezone(tz)
    return datetime.combine(local.date(), time(0), tzinfo=tz).astimezone(UTC).replace(tzinfo=None)
