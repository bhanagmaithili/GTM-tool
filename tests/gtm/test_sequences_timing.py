"""Sequence timing and merge fields: pure rules, no database."""
from __future__ import annotations

from datetime import datetime, time

from gtm.modules.sequences.merge import render, unknown_fields, values_for
from gtm.modules.sequences.timing import day_start, due_after, in_window, next_open, region_of, window_for, zone
from gtm.modules.sequences.vocabulary import DEFAULT_SETTINGS

NEW_YORK = zone("America/New_York")
KOLKATA = zone("Asia/Kolkata")


def window(tz: str = "America/New_York", **settings: object):
    return window_for({**DEFAULT_SETTINGS, **settings}, None, tz)


def test_a_wait_in_business_days_skips_the_weekend_and_lands_in_their_hours():
    # Friday 30 Oct 2026, 15:00 in New York (19:00 UTC); 2 business days later is Tuesday, same time.
    friday = datetime(2026, 10, 30, 19, 0)
    assert due_after(friday, 2, "business_days", NEW_YORK, window()) == datetime(2026, 11, 3, 20, 0)  # EST from 1 Nov


def test_a_step_due_outside_their_hours_waits_for_the_window_to_open():
    late = datetime(2026, 10, 28, 23, 30)  # 19:30 in New York
    assert due_after(late, 0, "hours", NEW_YORK, window()) == datetime(2026, 10, 29, 13, 0)  # 9:00 next morning
    assert not in_window(late, NEW_YORK, window())
    assert in_window(datetime(2026, 10, 28, 15, 0), NEW_YORK, window())


def test_holidays_apply_to_their_region_only():
    holidays = [{"date": "2026-11-26", "region": "americas"}, {"date": "2026-11-27", "region": "india"}]
    wednesday = datetime(2026, 11, 25, 14, 0)  # 9:00 in New York
    assert due_after(wednesday, 1, "business_days", NEW_YORK, window(holidays=holidays)).date().isoformat() == "2026-11-27"
    in_india = window("Asia/Kolkata", holidays=holidays)
    assert due_after(datetime(2026, 11, 26, 4, 0), 1, "business_days", KOLKATA, in_india).date().isoformat() == "2026-11-30"
    assert region_of("Europe/London") == "europe" and region_of("Asia/Kolkata") == "india" and region_of(None) == "other"


def test_jitter_stays_inside_the_window():
    almost_closed = datetime(2026, 10, 28, 20, 55)  # 16:55 in New York
    sent = next_open(almost_closed, NEW_YORK, window(), jitter_minutes=10)
    assert sent == datetime(2026, 10, 29, 13, 10)


def test_a_sequence_can_keep_its_own_hours():
    custom = window_for(DEFAULT_SETTINGS, {"window_start": "07:30", "window_end": "11:00", "days": [1, 3]}, "America/New_York")
    assert custom.start == time(7, 30) and custom.end == time(11, 0) and custom.days == frozenset({1, 3})
    broken = window_for(DEFAULT_SETTINGS, {"window_start": "18:00", "window_end": "09:00"}, "UTC")
    assert broken.start == time(9) and broken.end == time(17)


def test_the_daily_cap_counts_from_midnight_in_the_workspace_zone():
    assert day_start(datetime(2026, 10, 28, 3, 0), NEW_YORK) == datetime(2026, 10, 27, 4, 0)


def test_merge_fields_fill_in_and_blanks_are_caught():
    values = values_for(first_name="Ada", last_name="Lovelace", title="", company="Acme", sender_name="Jacob Rao")
    text, missing = render("Hi {{first_name}} at {{ company }}, {{sender_first_name}} here. {{title}}", values)
    assert text.startswith("Hi Ada at Acme, Jacob here.") and missing == ["title"]
    assert unknown_fields("Hi {{first_name}} {{favourite_colour}}") == ["favourite_colour"]


def test_someone_with_no_time_zone_gets_the_workspace_zones_holidays_as_well_as_its_hours():
    # Their steps run on the workspace's clock (Asia/Kolkata here), so its region's holidays apply too.
    holidays = [{"date": "2026-11-27", "region": "india"}]
    no_zone = window_for({**DEFAULT_SETTINGS, "holidays": holidays, "workspace_timezone": "Asia/Kolkata"}, None, None)
    assert due_after(datetime(2026, 11, 26, 4, 0), 1, "business_days", KOLKATA, no_zone).date().isoformat() == "2026-11-30"
