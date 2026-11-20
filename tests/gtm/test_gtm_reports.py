"""Rebuilt pod call reports (owner decisions, 2026-10-27): one call-counting rule, outcomes that add
up, prospects booked counted once, targets, the booked list, previews that write nothing, and the
switch that makes the classic job send the rebuilt email."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text

from gtm.modules.reports import calls, hooks
from gtm.modules.reports import settings as report_settings
from gtm.modules.reports.periods import Clock, business_days_before, period
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for

US = Clock.from_settings(None, cutoff_tz="Asia/Kolkata", cutoff_hour=6, label_tz="America/Chicago")
INDIA = Clock.from_settings(None, cutoff_tz="Asia/Kolkata", cutoff_hour=0, label_tz="Asia/Kolkata")
DAY = date(2026, 10, 20)  # a Tuesday


def at(hour: int, minute: int = 0, day: date = DAY) -> datetime:
    """A moment on ``day`` in Chicago time, as naive UTC (inside the US sales day labelled ``day`` for working hours)."""
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=ZoneInfo("America/Chicago")).astimezone(UTC).replace(tzinfo=None)


async def _targets(db_session, **weekly) -> None:
    settings = {"weekly_targets": weekly, "rag_bands": {"green_min": 1, "amber_min": 0.7}}
    await db_session.execute(
        text("INSERT INTO workspace_settings (id, analytics_settings) VALUES (1, CAST(:s AS json)) "
             "ON CONFLICT (id) DO UPDATE SET analytics_settings = CAST(:s AS json)"),
        {"s": json.dumps(settings)},
    )  # fmt: skip


def test_a_pod_sales_day_and_the_periods():
    assert US.window(DAY) == (datetime(2026, 10, 20, 0, 30), datetime(2026, 10, 21, 0, 30))  # 06:00 IST to 06:00 IST
    assert INDIA.window(DAY) == (datetime(2026, 10, 19, 18, 30), datetime(2026, 10, 20, 18, 30))
    assert US.day_of(datetime(2026, 10, 21, 0, 29)) == DAY and US.day_of(datetime(2026, 10, 21, 0, 31)) == date(2026, 10, 21)
    assert US.latest_day(datetime(2026, 10, 21, 3, 0)) == DAY  # 08:30 IST on the 21st: the 20th has ended
    assert period("weekly", date(2026, 10, 23)).start == date(2026, 10, 19)
    assert (period("prior_quarter", date(2026, 8, 22)).start, period("prior_quarter", date(2026, 8, 22)).end) == (date(2026, 5, 1), date(2026, 7, 31))
    assert period("month_to_date", DAY).weekdays == 14
    assert business_days_before(date(2026, 10, 19), 5) == [date(2026, 10, 12), date(2026, 10, 13), date(2026, 10, 14), date(2026, 10, 15), date(2026, 10, 16)]


async def test_calls_count_once_by_the_disposition_and_their_outcomes_add_up(db_session):
    rep = await make_user(db_session, role="sdr", name="Jacob Rivers")
    owner = await make_user(db_session, role="ae", name="Owner Person")
    account = await make_account(db_session, sdr_id=rep, assigned_to_id=owner)
    prospect = await make_prospect(db_session, account, assigned_to_id=owner)
    # A Marketing Lead deal is not one being worked, so calls at the account still count (a worked deal or a customer takes them out of outreach, 20 Nov).
    deal = await make_deal(db_session, account, assigned_to_id=owner, stage="new_stage_18")
    # One Aircall call in two rows, taken by Jacob (his Aircall name is longer than his CRM name).
    await add_activity(db_session, type="call", source="aircall", call_id="ac-1", aircall_user_name="Jacob Rivers (US)", contact_id=prospect, created_at=at(9))
    await add_activity(db_session, type="call", source="aircall", call_id="ac-1", aircall_user_name="Jacob Rivers (US)", call_outcome="answered", call_duration=200,
                       contact_id=prospect, created_at=at(9, 5))  # fmt: skip
    # The stored disposition wins over the label it was logged with, so renaming one changes nothing.
    await add_activity(db_session, type="call", medium="call", source="manual", created_by_id=rep, contact_id=prospect, call_outcome="connected",
                       content="Demo booked call with Pat", metadata={"call_disposition": "demo_scheduled_booked"}, created_at=at(10))  # fmt: skip
    # An old row with only its label: no answer, even though its outcome said connected.
    await add_activity(db_session, type="call", source="manual", created_by_id=rep, contact_id=prospect, call_outcome="connected", content="No Answer/Busy Signal call with Pat", created_at=at(11))
    await add_activity(db_session, type="call", source="manual", created_by_id=rep, contact_id=prospect, content="Call Back Later/Rescheduled call with Pat", created_at=at(12))
    await add_activity(db_session, type="call", source="manual", created_by_id=rep, contact_id=prospect, call_outcome="voicemail", created_at=at(13))
    await add_activity(db_session, type="call", source="manual", created_by_id=rep, contact_id=prospect, created_at=at(14))
    # An Aircall agent who isn't on the team isn't credited to the deal's owner; an old row with no agent is.
    await add_activity(db_session, type="call", source="aircall", call_id="ac-2", aircall_user_name="Former Rep", deal_id=deal, call_outcome="answered", created_at=at(15))
    await add_activity(db_session, type="call", source="aircall", call_id="ac-3", deal_id=deal, call_outcome="missed", created_at=at(16))

    found = await calls.load(db_session, *US.window(DAY))
    mine = sorted((c for c in found if c.rep_id == rep), key=lambda c: c.at)
    assert len(found) == 8 and len(mine) == 6
    assert [c.outcome for c in mine] == ["connected", "connected", "no_answer", "connected", "voicemail", "unknown"]
    assert [c.booked for c in mine] == [False, True, False, False, False, False]
    assert mine[3].callback is True
    assert next(c for c in found if c.key == "aircall:ac-2").rep_id is None
    assert next(c for c in found if c.key == "aircall:ac-3").rep_id == owner


async def _roster(api, token: str, pod: str, emails: list[str], label: str = "US Pod") -> dict:
    response = await api.put(f"/api/v2/reports/settings/pods/{pod}", json={"label": label, "emails": emails}, headers=bearer(token))
    assert response.status_code == 200, response.text
    return response.json()


async def test_the_pod_report_rows_targets_flags_and_booked_list(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    jacob = await make_user(db_session, role="sdr", name="Jacob", email="jacob.t@beacon.test")
    mahesh = await make_user(db_session, role="sdr", name="Mahesh", email="mahesh.t@beacon.test")
    quiet = await make_user(db_session, role="sdr", name="Quiet", email="quiet.t@beacon.test")
    view = await _roster(api, admin, "us", ["Jacob.T@beacon.test", "mahesh.t@beacon.test", "quiet.t@beacon.test", "gone@beacon.test"])
    assert [m["user_id"] for m in next(p for p in view["pods"] if p["key"] == "us")["members"]] == [str(jacob), str(mahesh), str(quiet), None]
    await _targets(db_session, sdr={"calls_connected": 10})

    account = await make_account(db_session, name="Acme", events=["Ortus London", "SaaStr", "Web Summit"], sdr_id=jacob, assigned_to_id=mahesh)  # both work it
    pat = await make_prospect(db_session, account, first_name="Pat", last_name="Lee", title="VP Delivery")
    deal = await make_deal(db_session, account, name="Acme – Beacon", is_marketing_lead=True, stage="new_stage_18")
    booked = {"call_disposition": "demo_scheduled_booked"}
    await add_activity(db_session, type="call", source="manual", created_by_id=jacob, contact_id=pat, deal_id=deal, metadata=booked, created_at=at(9))
    await add_activity(db_session, type="call", source="manual", created_by_id=mahesh, contact_id=pat, metadata=booked, created_at=at(10))  # the same prospect again
    orphan = await add_activity(db_session, type="call", source="manual", created_by_id=mahesh, metadata=booked, created_at=at(11))  # no prospect, no deal
    for minute in range(3):
        await add_activity(db_session, type="call", source="manual", created_by_id=jacob, contact_id=pat, metadata={"call_disposition": "no_answer_busy_signal"},
                           created_at=at(12, minute))  # fmt: skip
    await insert_row(db_session, "meetings", title="Cancelled demo", deal_id=deal, scheduled_at=at(9, day=DAY + timedelta(days=1)), status="cancelled",
                     meeting_type="demo", manually_linked=False, is_internal=False)  # fmt: skip
    meeting = await insert_row(db_session, "meetings", title="Acme demo", deal_id=deal, scheduled_at=at(10, day=DAY + timedelta(days=2)), status="scheduled",
                               meeting_type="demo", manually_linked=False, is_internal=False)  # fmt: skip
    await insert_row(db_session, "call_recordings", created_by_id=jacob, status="ready", audio_duration_seconds=330, created_at=at(9, 30))
    await insert_row(db_session, "call_recordings", created_by_id=jacob, status="uploaded", audio_duration_seconds=600, created_at=at(9, 40))
    # Jacob's usual day: ten calls on each of the five weekdays before.
    for day in business_days_before(DAY, 5):
        for minute in range(10):
            await add_activity(db_session, type="call", source="manual", created_by_id=jacob, contact_id=pat, created_at=at(9, minute, day=day))

    response = await api.get("/api/v2/reports/pods/us/preview", params={"type": "daily", "date": DAY.isoformat()}, headers=bearer(admin))
    assert response.status_code == 200, response.text
    report, mail = response.json()["report"], response.json()["email"]
    rows = {r["name"]: r for r in report["rows"]}
    assert [r["name"] for r in report["rows"]] == ["Jacob", "Mahesh", "Quiet", "Gone"]
    j = rows["Jacob"]
    assert (j["calls"], j["connected"], j["no_answer"], j["unknown"], j["booked"], j["talk_minutes"], j["prospects"]) == (4, 1, 3, 0, 1, 5.5, 1)
    assert (j["target"], j["rag"], j["average"]) == (2.0, "red", 10.0)  # a weekly 10 is 2 a weekday; 1 of 2 is below amber
    assert j["flags"] == ["Below half their usual day (10 calls a day over the five weekdays before)."]
    assert rows["Mahesh"]["booked"] == 0 and rows["Mahesh"]["calls"] == 1  # Pat counts for Jacob, who booked first; the orphan call (no account) is Unassigned, nobody's
    assert rows["Quiet"]["flags"] == ["No calls logged."] and rows["Gone"]["user_id"] is None
    totals = report["totals"]
    assert (totals["calls"], totals["connected"], totals["booked"], totals["target"]) == (5, 2, 1, 6.0)
    assert totals["connected"] + totals["voicemail"] + totals["no_answer"] + totals["unknown"] == totals["calls"]

    first = report["booked"][0]
    assert (first["rep"], first["prospect"]["name"], first["title"], first["account"]["name"], first["deal"]["name"]) == ("Jacob", "Pat Lee", "VP Delivery", "Acme", "Acme – Beacon")
    assert first["meeting"]["id"] == str(meeting) and first["meeting_label"] == "Thu 22 Oct, 10:00 AM CDT"
    assert first["mql"] is True and first["events"][:2] == ["Ortus London", "SaaStr"]
    assert len(report["booked"]) == 1  # the booked call with no account is Unassigned, so it is on nobody's report

    assert mail["subject"] == "US Pod Daily Call Report - 2026-10-20"
    assert f"/prospects/{pat}" in mail["html"] and f"/meetings/{meeting}" in mail["html"]
    assert "What changed in this report" in mail["html"] and "1 / 2 (behind)" in mail["text"]  # the state is in words, not only colour
    assert "Team" in mail["text"] and "Pat Lee" in mail["text"]
    # Previews write nothing: the classic preview linked orphaned booked calls to deals.
    assert (await db_session.execute(text("SELECT deal_id FROM activities WHERE id = :id"), {"id": orphan})).scalar() is None

    ae = token_for(await make_user(db_session, role="ae"), "ae")
    assert (await api.get("/api/v2/reports/pods/us/preview", headers=bearer(ae))).status_code == 403
    assert (await api.get("/api/v2/reports/pods/us/preview", params={"type": "custom", "start": "2026-10-21", "end": "2026-10-20"}, headers=bearer(admin))).status_code == 422


async def test_the_india_pod_says_so_and_a_weekly_report_has_no_usual_day(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    dyuthith = await make_user(db_session, role="sdr", name="Dyuthith", email="dyuthith.t@beacon.test")
    await _roster(api, admin, "india", ["dyuthith.t@beacon.test"], label="India Pod")
    mine = await make_prospect(db_session, await make_account(db_session, name="Dyu Co", sdr_id=dyuthith), email="p@dyu.example")
    await add_activity(db_session, type="call", source="manual", created_by_id=dyuthith, contact_id=mine, call_outcome="connected", created_at=datetime(2026, 10, 20, 6, 0))
    response = await api.get("/api/v2/reports/pods/india/preview", params={"type": "weekly", "date": "2026-10-23"}, headers=bearer(admin))
    body = response.json()
    assert body["email"]["subject"] == "India Pod Weekly Call Report - 2026-10-19 to 2026-10-23"
    assert body["report"]["rows"][0]["calls"] == 1 and body["report"]["rows"][0]["average"] is None
    assert "Usual day" not in body["email"]["text"] and "India time" in body["report"]["timezone"]


async def test_someone_left_out_of_the_call_report_stays_on_the_pod(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    caller = await make_user(db_session, role="sdr", name="Dyuthith", email="dyuthith.k@beacon.test")
    yash = await make_user(db_session, role="admin", name="Yash", email="yash.k@beacon.test")  # not a rep role: only the roster lists him for activity
    body = {"label": "India Pod", "emails": ["dyuthith.k@beacon.test", "Yash.K@beacon.test"], "call_report_skip": ["YASH.k@beacon.test", "stray@beacon.test"]}
    view = await _roster_with(api, admin, body)
    assert [(m["name"], m["on_call_report"]) for m in view] == [("Dyuthith", True), ("Yash", False)]  # the address off the roster is ignored
    shared = await make_prospect(db_session, await make_account(db_session, name="Shared Co", sdr_id=caller, assigned_to_id=yash), email="p@shared.example")
    for rep in (caller, yash):
        await add_activity(db_session, type="call", source="manual", created_by_id=rep, contact_id=shared, call_outcome="connected", created_at=datetime(2026, 10, 20, 6, 0))

    report = (await api.get("/api/v2/reports/pods/india/preview", params={"type": "weekly", "date": "2026-10-23"}, headers=bearer(admin))).json()["report"]
    assert [r["name"] for r in report["rows"]] == ["Dyuthith"] and report["totals"]["calls"] == 1
    activity = (await api.get("/api/v2/reports/activity/preview", params={"start": "2026-10-19", "end": "2026-10-25"}, headers=bearer(admin))).json()["report"]
    assert "Yash" in [r["name"] for r in activity["rows"]]
    # The roster is replaced whole: saved without the list, he's back in the rows.
    assert all(m["on_call_report"] for m in await _roster_with(api, admin, {"label": "India Pod", "emails": body["emails"]}))


async def _roster_with(api, token: str, body: dict) -> list[dict]:
    response = await api.put("/api/v2/reports/settings/pods/india", json=body, headers=bearer(token))
    assert response.status_code == 200, response.text
    return next(p for p in response.json()["pods"] if p["key"] == "india")["members"]


async def test_switching_a_report_sends_the_rebuilt_email_from_the_classic_job(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae = token_for(await make_user(db_session, role="ae"), "ae")
    rep = await make_user(db_session, role="sdr", name="Jacob", email="jacob.s@beacon.test")
    await _roster(api, admin, "us", ["jacob.s@beacon.test"])
    await add_activity(db_session, type="call", source="manual", created_by_id=rep, call_outcome="connected", created_at=at(10))

    assert await hooks.pod_email(db_session, "sales_report", "daily", DAY, DAY) is None  # still classic
    assert (await api.put("/api/v2/reports/settings/engines/us", json={"engine": "new"}, headers=bearer(ae))).status_code == 403
    view = (await api.put("/api/v2/reports/settings/engines/us", json={"engine": "new"}, headers=bearer(admin))).json()
    us = next(r for r in view["reports"] if r["key"] == "us")
    today = datetime.now(UTC).date()
    assert (us["engine"], us["since"], us["notes_until"]) == ("new", today.isoformat(), (today + timedelta(days=13)).isoformat())
    assert next(r for r in view["reports"] if r["key"] == "india")["engine"] == "classic"

    mail = await hooks.pod_email(db_session, "sales_report", "daily", DAY, DAY)
    assert mail is not None and mail.subject == "US Pod Daily Call Report - 2026-10-20" and "What changed" in mail.html
    assert await hooks.pod_email(db_session, "india_sales_report", "daily", DAY, DAY) is None
    assert await hooks.pod_email(db_session, "weekly_digest", "daily", DAY, DAY) is None

    # Switching again keeps the date it was first switched; the note stops after two weeks.
    row = await report_settings.record(db_session)
    row.engines = {"us": {"engine": "new", "since": (today - timedelta(days=14)).isoformat()}}
    await db_session.commit()
    await api.put("/api/v2/reports/settings/engines/us", json={"engine": "new"}, headers=bearer(admin))
    assert report_settings.engine_of(await report_settings.record(db_session), "us")[1] == today - timedelta(days=14)
    assert "What changed" not in (await hooks.pod_email(db_session, "sales_report", "daily", DAY, DAY)).html


async def test_a_failing_rebuilt_report_falls_back_to_the_classic_email(db_session):
    from app.services.report_delivery import rebuilt_email

    async def broken():
        await db_session.execute(text("SELECT * FROM no_such_table"))

    async def working():
        return "rebuilt"

    assert await rebuilt_email(db_session, broken, "us pod report") is None
    assert (await db_session.execute(text("SELECT 1"))).scalar() == 1  # the session is still usable
    assert await rebuilt_email(db_session, working, "us pod report") == "rebuilt"
