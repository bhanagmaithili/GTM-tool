"""X-9 Target output: who may set it, the validation, how the sequences follow it (runner period, once), the backlog seam and its 'running low' task, and the review load."""
from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from gtm.modules.content_sequences import backlog, runner, service
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.marketing_plan import target
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_content_sequences import BASE as SEQ, MARKETING, STEPS, _marketer
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_edit import BASE as CONTROL, _plan
from tests.gtm.factories import bearer, make_user, token_for


def test_a_target_reads_in_words_and_gives_the_days_between_runs():
    assert target.label(1, "fortnight") == "1 per fortnight" and target.label(3, "week") == "3 per week" and target.label(None, "once") == "Once" and target.label(None, None) is None
    assert target.days_between(1, "fortnight") == 14 and target.days_between(3, "week") == 2 and target.days_between(7, "week") == 1 and target.days_between(None, "once") is None
    target.check(None, None), target.check(1, "once"), target.check(4, "month"), target.check(1, "quarter"), target.check(2, "year")
    assert target.label(1, "quarter") == "1 per quarter" and target.days_between(1, "quarter") == 91 and target.days_between(2, "year") == 182  # Phase 1: the longer periods are real choices
    for bad in ((8, "week"), (0, "week"), (None, "week"), (2, "once"), (1, "decade"), (15, "fortnight"), (92, "quarter"), (366, "year")):  # more than one a day, no number, or not a period
        with pytest.raises(Unprocessable):
            target.check(*bad)


def test_the_cadence_takes_its_period_from_the_channel_when_it_has_a_target():
    seq = Sequence(name="s", rhythm="weekly", interval_days=None, start_date=date(2026, 11, 16), status="approved")
    assert service.Cadence(seq, None).from_channel is False and service.Cadence(seq, SimpleNamespace(target_count=None, target_per=None)).from_channel is False
    every_two = service.Cadence(seq, SimpleNamespace(target_count=3, target_per="week"))
    assert every_two.from_channel and service.latest_period(every_two, date(2026, 11, 19)) == date(2026, 11, 18) and service.next_due(every_two, date(2026, 11, 19)) == date(2026, 11, 20)
    monthly = service.Cadence(seq, SimpleNamespace(target_count=1, target_per="month"))
    assert service.latest_period(monthly, date(2026, 12, 20)) == date(2026, 12, 16)
    once = service.Cadence(seq, SimpleNamespace(target_count=1, target_per="once"))
    assert service.latest_period(once, date(2026, 11, 15)) is None and service.latest_period(once, date(2027, 3, 1)) == date(2026, 11, 16)
    assert service.next_due(once, date(2026, 11, 10)) == date(2026, 11, 16) and service.next_due(once, date(2026, 11, 17)) is None


async def test_the_owner_raghav_and_admins_set_the_target_others_may_not_and_a_bad_one_is_refused(api, db_session):
    owner, mine = await _person(db_session, "marketing")
    other, theirs = await _person(db_session, "marketing")
    raghav, head = await _person(db_session, "marketing_head")
    _, ceo = await _person(db_session, "ceo")
    cid = await _plan(db_session, owner)
    url = f"{CONTROL}/channels/{cid}/target"
    assert (await api.put(url, json={"count": 1, "per": "fortnight"}, headers=theirs)).status_code == 403  # not the owner
    done = await api.put(url, json={"count": 1, "per": "fortnight"}, headers=mine)
    assert done.status_code == 200 and done.json()["target_label"] == "1 per fortnight" and (done.json()["target_count"], done.json()["target_per"]) == (1, "fortnight")
    assert (await api.put(url, json={"count": 3, "per": "week"}, headers=head)).json()["target_label"] == "3 per week"
    assert (await api.put(url, json={"count": 20, "per": "week"}, headers=ceo)).status_code == 422  # more than one a day
    assert (await api.put(url, json={"count": 2, "per": "decade"}, headers=ceo)).status_code == 422
    assert (await api.put(url, json={"per": "once"}, headers=ceo)).json()["target_label"] == "Once"
    cleared = (await api.put(url, json={"count": None, "per": None}, headers=ceo)).json()
    assert cleared["target_label"] is None and cleared["target_per"] is None
    page = (await api.get(f"{CONTROL}/motions/be-found", headers=ceo)).json()
    assert next(c for c in page["channels"] if c["id"] == str(cid))["target_label"] is None
    assert (await db_session.execute(text("SELECT count(*) FROM mp_trail WHERE record_id = :c"), {"c": cid})).scalar() >= 3  # each change leaves a trail line


async def _approved(api, db_session, owner_headers, approver_headers, owner, start="2026-11-02"):
    made = await api.post(SEQ, headers=owner_headers, json={"name": "Blog", "channel": "Blog articles", "program": "be-found", "start_date": start, "approver_id": str(approver_headers["user"])})
    assert made.status_code == 201, made.text
    sid = made.json()["id"]
    await api.put(f"{SEQ}/{sid}/steps", headers=owner_headers, json=[{**s, "user_id": str(owner)} for s in STEPS])
    await api.post(f"{SEQ}/{sid}/submit", headers=owner_headers)
    approve_headers = {k: v for k, v in approver_headers.items() if k != "user"}
    assert (await api.post(f"{SEQ}/{sid}/approve", headers=approve_headers)).status_code == 200
    return sid


async def test_a_sequence_follows_its_channels_target_in_the_runner_and_in_its_detail(api, db_session):
    owner, mine = await _marketer(db_session)
    head_id, head = await _marketer(db_session, "marketing_head")
    ceo_user = await make_user(db_session, role="ceo")
    ceo = {**bearer(token_for(ceo_user, "ceo")), **MARKETING}
    cid = await _plan(db_session, owner)
    sid = await _approved(api, db_session, mine, {**head, "user": head_id}, owner)
    admin = await make_user(db_session, role="admin")
    await api.put(f"{SEQ}/settings", headers={**bearer(token_for(admin, "admin")), **MARKETING}, json={"runner_on": True})

    plain = (await api.get(f"{SEQ}/{sid}", headers=mine)).json()
    assert plain["channel_id"] == str(cid) and plain["channel_target"] is None and plain["rhythm_from_channel"] is False and plain["target_can_edit"] is True

    await api.put(f"{CONTROL}/channels/{cid}/target", json={"count": 3, "per": "week"}, headers=ceo)  # a run every 2 days
    detail = (await api.get(f"{SEQ}/{sid}", headers=mine)).json()
    assert detail["channel_target"] == "3 per week" and detail["rhythm_from_channel"] is True and detail["rhythm"] == "weekly"  # its own Repeats is kept but not used
    assert await runner.sweep(db_session, date(2026, 11, 3)) == 1 and await runner.sweep(db_session, date(2026, 11, 3)) == 0  # period 11-02 .. 11-04
    assert await runner.sweep(db_session, date(2026, 11, 4)) == 1  # the next run is two days on, not a week
    assert [r["period_start"] for r in (await api.get(f"{SEQ}/{sid}", headers=mine)).json()["runs"]] == ["2026-11-04", "2026-11-02"]

    await api.put(f"{CONTROL}/channels/{cid}/target", json={"per": "once"}, headers=ceo)
    assert await runner.sweep(db_session, date(2026, 11, 20)) == 0  # once: the start date's run already exists and there is no other
    await api.put(f"{CONTROL}/channels/{cid}/target", json={"count": None, "per": None}, headers=ceo)
    assert await runner.sweep(db_session, date(2026, 11, 20)) == 1  # no target: its own weekly rhythm again


async def test_a_low_backlog_opens_one_task_that_closes_itself_and_an_unknown_count_opens_none(api, db_session, monkeypatch):
    owner, _ = await _marketer(db_session)
    _, ceo = await _person(db_session, "ceo")
    cid = await _plan(db_session, owner)
    await api.put(f"{CONTROL}/channels/{cid}/target", json={"count": 3, "per": "week"}, headers=ceo)
    now = date(2026, 11, 17)
    from datetime import datetime

    stamp = datetime(2026, 11, 17, 9, 0)

    async def unknown(session, channel):
        return None

    monkeypatch.setattr(backlog, "accepted_count", unknown)  # the backlog reports no count (module missing): skipped, no task (X-8 fills the real count: test_gtm_marketing_backlog_seam)
    assert await backlog.next_item(db_session, None) is None and await backlog.check_low(db_session, stamp) == 0
    assert backlog.runs_needed(3, "week") == 14 and backlog.runs_needed(1, "fortnight") == 2 and backlog.runs_needed(None, "once") == 1 and now
    counts = {"n": 1}

    async def accepted(session, channel):
        return counts["n"]

    monkeypatch.setattr(backlog, "accepted_count", accepted)
    assert await backlog.check_low(db_session, stamp) == 1 and await backlog.check_low(db_session, stamp) == 0  # one task, not one per pass
    await db_session.commit()
    row = (await db_session.execute(text("SELECT assigned_to_id, status, title FROM tasks WHERE source = 'content_backlog_low'"))).one()
    assert row[0] == owner and row[1] == "open" and "Blog articles" in row[2]
    counts["n"] = 30
    await backlog.check_low(db_session, stamp)
    await db_session.commit()
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE source = 'content_backlog_low'"))).scalar() == "completed"


async def test_the_review_load_counts_the_pieces_a_week_will_start_and_those_waiting(api, db_session):
    owner, mine = await _marketer(db_session)
    head_id, head = await _marketer(db_session, "marketing_head")
    ceo_user = await make_user(db_session, role="ceo")
    ceo = {**bearer(token_for(ceo_user, "ceo")), **MARKETING}
    cid = await _plan(db_session, owner)
    await _approved(api, db_session, mine, {**head, "user": head_id}, owner)
    await api.put(f"{CONTROL}/channels/{cid}/target", json={"count": 3, "per": "week"}, headers=ceo)
    load = (await api.get(f"{SEQ}/review-load", headers=mine)).json()
    row = next(r for r in load["rows"] if r["channel"] == "Blog articles")
    assert row["expected_runs"] in (3, 4) and row["in_review"] == 0 and load["week_end"] == str(date.fromisoformat(load["week_start"]) + timedelta(days=6))
    other = (await api.get(f"{SEQ}/review-load?week=2026-11-04", headers=mine)).json()
    assert other["week_start"] == "2026-11-02"  # any day of the week names the week (Monday to Sunday)
    outsider = await make_user(db_session, role="ae")
    assert (await api.get(f"{SEQ}/review-load", headers={**bearer(token_for(outsider, "ae")), **MARKETING})).status_code == 403


def test_the_events_row_seeds_as_see_events_tab_not_on_track():
    from gtm.modules.marketing_plan import seed

    assert seed.state_of("See Events tab") == ("see_events", "See the Events tab") and seed.state_of("Blocked: client numbers") == ("blocked", "client numbers")


async def test_a_step_task_is_due_at_the_end_of_its_day_in_the_assignees_own_zone(api, db_session):
    from datetime import UTC, datetime, time
    from zoneinfo import ZoneInfo

    from gtm.modules.events.checklist import due_at_for, local_due_date

    la = await make_user(db_session, role="marketing")
    await db_session.execute(text("UPDATE users SET work_timezone = 'America/Los_Angeles' WHERE id = :u"), {"u": la})
    await db_session.commit()
    due = await due_at_for(db_session, la, date(2026, 11, 20))
    assert due == datetime(2026, 11, 21, 7, 59, 59)  # 23:59:59 on Friday 20 in Los Angeles is Saturday in UTC
    assert local_due_date(due, ZoneInfo("America/Los_Angeles")) == date(2026, 11, 20)  # the page shows Friday, not Saturday
    assert local_due_date(datetime.combine(date(2026, 11, 20), time.min), ZoneInfo("America/Los_Angeles")) == date(2026, 11, 20)  # a task made the old way keeps its date
    assert due.replace(tzinfo=UTC).astimezone(ZoneInfo("Asia/Kolkata")).date() == date(2026, 11, 21)
