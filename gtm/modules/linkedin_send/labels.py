"""The day LinkedIn's relative labels give: "Today", "Yesterday", "Mon", "Nov 3", "3 days ago". Approximate, never an exact time (Claude, 5 Nov)."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_AGO = re.compile(r"^(\d+)\s*(minute|min|hour|hr|day|week|wk|month|mo)s?\s+ago$")
_CLOCK = re.compile(r"^\d{1,2}:\d{2}\s*(am|pm)?$")  # a Messaging row of today shows only its clock time, no date (the real page, 13 Nov)
_DATE = re.compile(r"^([a-z]{3})[a-z]*\.?\s+(\d{1,2})(?:,?\s+(\d{4}))?$")


def day_of(label: str | None, seen: datetime) -> date | None:
    """The day the label points to, counted back from when it was read; None if it says nothing a day can come from."""
    text = re.sub(r"^(connected|sent)\s+(on\s+)?", "", " ".join((label or "").lower().split()))  # the extension sends "Connected 2 weeks ago" or "Connected on Oct 3, 2026" as read
    today = seen.date()
    if not text:
        return None
    if text in ("today", "now", "just now") or _CLOCK.match(text):
        return today
    if text == "yesterday":
        return today - timedelta(days=1)
    if text[:3] in _WEEKDAYS and len(text) <= 9:
        back = (today.weekday() - _WEEKDAYS.index(text[:3])) % 7
        return today - timedelta(days=back or 7)
    found = _AGO.match(text)
    if found:
        number, unit = int(found[1]), found[2]
        days = number * {"day": 1, "week": 7, "wk": 7, "month": 30, "mo": 30}.get(unit, 0)
        return today - timedelta(days=days)  # minutes and hours ago are today
    found = _DATE.match(text)
    if found and found[1] in _MONTHS:
        month, day = _MONTHS.index(found[1]) + 1, int(found[2])
        year = int(found[3]) if found[3] else today.year
        try:
            when = date(year, month, day)
        except ValueError:
            return None
        return date(year - 1, month, day) if when > today and not found[3] else when
    return None
