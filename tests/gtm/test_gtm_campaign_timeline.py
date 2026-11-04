"""The campaign timeline (spec 37): which touches a person's row shows, what colours them, and the summary line above."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select, text

from gtm.modules.outreach import replies
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import RunRecord
from gtm.modules.timeline import touches as builder
from gtm.modules.timeline.touches import PLANNED, Touch
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_prospect, make_user, token_for
from tests.gtm.test_gtm_outreach import call_step, company_for, connect_step, email_step, enrolled, message_step, person, rep_actor, sequence_with

START = datetime(2026, 10, 1, 9)


def day(number: int) -> datetime:
    return START + timedelta(days=number)


async def address_of(session, contact: uuid.UUID) -> str:
    return await session.scalar(text("SELECT email FROM contacts WHERE id = :id"), {"id": contact})


async def email(session, contact: uuid.UUID, at: datetime, *, subject: str = "Hello", **meta: Any) -> uuid.UUID:
    """A campaign email or event to the prospect, logged as Instantly logs it: to their address."""
    to = await address_of(session, contact)
    return await add_activity(session, type="email", contact_id=contact, source=meta.pop("source", "instantly"), email_to=to, email_subject=subject, created_at=at, metadata=meta or {"event_type": "email_sent"})


async def timeline(api, db_session, **params: Any) -> dict:
    response = await api.get("/api/v2/campaign-timeline", params=params, headers=bearer(token_for(await make_user(db_session))))
    assert response.status_code == 200, response.text
    return response.json()


def states(row: dict) -> list[str]:
    return [touch["state"] for touch in row["touches"]]


async def test_a_reply_colours_the_touch_it_answers_and_earlier_ones_stay_sent(api, db_session):
    account = await make_account(db_session)
    contact = await make_prospect(db_session, account)
    for number in range(4):
        await email(db_session, contact, day(number))
    await email(db_session, contact, day(2) + timedelta(hours=2), source="personal_email_sync", event_type="reply_received", reply_category="interested", reply_summary="Wants a demo next week")

    row = (await timeline(api, db_session, account_id=account))["rows"][0]

    assert states(row) == ["sent", "sent", "positive", "sent"]
    third = row["touches"][2]
    assert (third["number"], third["reply_label"], third["reply_summary"]) == (3, "Interested", "Wants a demo next week")


async def test_the_summary_line_counts_people_not_touches(api, db_session):
    account = await make_account(db_session)
    positive, negative, quiet, never = [await make_prospect(db_session, account, first_name=name) for name in ("Pos", "Neg", "Quiet", "Never")]
    for number in range(3):
        await email(db_session, positive, day(number))
    await email(db_session, positive, day(2) + timedelta(hours=1), event_type="reply_received", reply_category="meeting_request")
    await email(db_session, negative, day(0))
    await email(db_session, negative, day(0) + timedelta(hours=1), event_type="lead_not_interested")
    await email(db_session, quiet, day(0))

    found = await timeline(api, db_session, account_id=account)

    assert found["summary"] == {"people": 4, "reached": 3, "positive": 1, "negative": 1, "no_reply": 1, "positive_touches": [3]}
    assert {row["name"].split()[0]: states(row) for row in found["rows"]}["Never"] == []
    assert never


async def test_instantlys_double_log_opens_and_clicks_arent_extra_touches_and_a_bounce_is_red(api, db_session):
    account = await make_account(db_session)
    contact = await make_prospect(db_session, account)
    await add_activity(db_session, type="email", contact_id=contact, source="instantly", external_source="instantly_history", email_to=await address_of(db_session, contact), email_subject="See what's changing", created_at=day(0), metadata={"event": "sent"})
    await add_activity(db_session, type="email", contact_id=contact, source="instantly", external_source="instantly", email_to=await address_of(db_session, contact), email_subject="(no subject)", created_at=day(0) + timedelta(seconds=2), metadata={"event_type": "email_sent"})
    await email(db_session, contact, day(0) + timedelta(hours=1), event_type="email_opened")
    await email(db_session, contact, day(0) + timedelta(hours=1), event_type="link_clicked")
    await email(db_session, contact, day(2), subject="Second")
    await email(db_session, contact, day(2) + timedelta(minutes=1), event="bounced")

    row = (await timeline(api, db_session, account_id=account))["rows"][0]

    assert states(row) == ["sent", "negative"]
    assert row["touches"][0]["first_line"] == "See what's changing"
    assert row["touches"][1]["reply_label"] == "Bounced"


async def test_synced_mail_reads_by_who_sent_it(api, db_session):
    rep = await make_user(db_session, role="ae", name="Alex Rep")
    account = await make_account(db_session)
    contact = await make_prospect(db_session, account, email="dana@acme.example")
    await add_activity(db_session, type="email", contact_id=contact, source="personal_email_sync", email_from="Alex <alex@beacon.li>", email_to="dana@acme.example", created_by_id=rep, created_at=day(0), email_subject="Hi", metadata={})
    await add_activity(db_session, type="email", contact_id=contact, source="personal_email_sync", email_from="Dana <dana@acme.example>", created_at=day(1), email_subject="Re: Hi", metadata={})
    await add_activity(db_session, type="email", contact_id=contact, source="personal_email_sync", email_from="other@elsewhere.example", created_at=day(2), email_subject="FYI", metadata={})

    row = (await timeline(api, db_session, account_id=account))["rows"][0]

    assert states(row) == ["sent"]
    assert (row["touches"][0]["by"], row["touches"][0]["reply_label"]) == ("Alex Rep", "Replied")


async def test_calls_take_their_colour_from_the_disposition(api, db_session):
    account = await make_account(db_session)
    contact = await make_prospect(db_session, account)
    for number, disposition in enumerate(("no_answer_busy_signal", "invalid_number_wrong_number", "interested_follow_up_required", "connected_not_interested", "demo_scheduled_booked")):
        await add_activity(db_session, type="call", contact_id=contact, source="manual", created_at=day(number), metadata={"call_disposition": disposition})

    row = (await timeline(api, db_session, account_id=account))["rows"][0]

    assert states(row) == ["sent", "sent", "positive", "negative", "meeting"]


async def test_older_history_shows_as_circles(api, db_session):
    rep = await make_user(db_session, role="sdr")
    account = await make_account(db_session)
    interested = await make_prospect(db_session, account, first_name="Status", sequence_status="interested", last_touched_at=day(3))
    accepted = await make_prospect(db_session, account, first_name="Logged")
    await add_activity(db_session, type="linkedin", contact_id=accepted, source="manual", content="Sent LinkedIn connect request to Dana", created_at=day(0), metadata={})
    await add_activity(db_session, type="linkedin", contact_id=accepted, source="manual", content="LinkedIn connect accepted — Dana", created_at=day(1), metadata={})
    linked = await make_prospect(db_session, account, first_name="Linked", linkedin_status="sent", linkedin_last_at=day(2))
    await insert_row(db_session, "contact_linkedin_link", contact_id=linked, user_id=rep, status="connected", source="heyreach", updated_at=day(2))
    only_sent = await make_prospect(db_session, account, first_name="Sent", linkedin_status="sent", linkedin_last_at=day(2))

    rows = {row["name"].split()[0]: row for row in (await timeline(api, db_session, account_id=account))["rows"]}

    assert [(touch["channel"], touch["state"]) for touch in rows["Status"]["touches"]] == [("email", "positive")]
    assert rows["Status"]["touches"][0]["at"].startswith("2026-10-04")
    assert [(touch["channel"], touch["state"]) for touch in rows["Logged"]["touches"]] == [("linkedin", "positive")]
    assert [(touch["channel"], touch["state"]) for touch in rows["Linked"]["touches"]] == [("linkedin", "positive")]
    assert [(touch["channel"], touch["state"]) for touch in rows["Sent"]["touches"]] == [("linkedin", "sent")]
    assert only_sent


async def test_a_long_history_keeps_its_latest_touches_and_says_how_many_came_before(api, db_session):
    account = await make_account(db_session)
    contact = await make_prospect(db_session, account)
    for number in range(45):
        await add_activity(db_session, type="call", contact_id=contact, source="manual", created_at=day(number), metadata={"call_disposition": "no_answer_busy_signal"})

    row = (await timeline(api, db_session, account_id=account))["rows"][0]

    assert (row["earlier"], len(row["touches"]), row["touches"][0]["number"], row["touches"][-1]["number"]) == (5, 40, 6, 45)


async def test_a_campaign_shows_whats_to_come_and_where_it_stands(api, db_session):
    rep = await rep_actor(db_session)
    await db_session.execute(text("UPDATE linkedin_send_rep SET enabled = false WHERE user_id = :id"), {"id": rep.user_id})
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [connect_step(), email_step(), call_step(1), message_step(1, condition="linkedin_connected"), email_step(2)])
    enrollment = await enrolled(db_session, rep, sequence, contact)
    await db_session.commit()

    row = (await timeline(api, db_session, prospect_id=[str(contact)]))["rows"][0]

    # The manual invite and the email are waiting, and nothing has gone yet.
    assert states(row) == ["planned"] * 5
    assert [touch["channel"] for touch in row["touches"]] == ["linkedin", "email", "call", "linkedin", "email"]
    assert row["current"]["label"] == "Step 2 of 5" and row["current"]["next_label"]

    # Doing the invite's task makes it a sent circle, wherever the campaign has got to.
    run = await db_session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.step_number == 1))
    assert await engine.complete_task(db_session, run.task_id)
    await db_session.commit()
    row = (await timeline(api, db_session, prospect_id=[str(contact)]))["rows"][0]
    assert states(row) == ["sent", "planned", "planned", "planned", "planned"]


async def test_an_opt_out_turns_the_touch_red_and_the_rest_stay_grey(api, db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step(), email_step(1), email_step(2)])
    enrollment = await enrolled(db_session, rep, sequence, contact)
    first = await db_session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.step_number == 1))
    await engine.advance(db_session, first, status="sent", at=day(0))
    await db_session.execute(text("UPDATE sequence_step_runs SET status = 'cancelled' WHERE enrollment_id = :id AND step_number <> 1"), {"id": enrollment.id})
    await engine.end(db_session, enrollment, "unsubscribed")
    await db_session.commit()

    row = (await timeline(api, db_session, prospect_id=[str(contact)]))["rows"][0]

    assert states(row)[0] == "negative"
    assert row["current"]["label"] == "Stopped · Opted out"


async def test_the_reply_agents_reading_stores_the_outcome_on_the_reply(db_session):
    account = await make_account(db_session)
    contact = await make_prospect(db_session, account)
    reply = await email(db_session, contact, day(0), source="personal_email_sync", event_type="reply_received")

    await replies._note_on_activity(db_session, reply, {"reply_category": "interested", "touch_outcome": "positive"})

    assert await db_session.scalar(text("SELECT metadata->>'touch_outcome' FROM activities WHERE id = :id"), {"id": reply}) == "positive"


async def test_it_needs_an_account_or_people(api, db_session):
    response = await api.get("/api/v2/campaign-timeline", headers=bearer(token_for(await make_user(db_session))))
    assert response.status_code == 400


def test_a_paused_campaign_names_nothing_as_next():
    coming = [Touch(channel="call", at=datetime(2026, 11, 3), state=PLANNED, step_name="Call Dana")]
    paused = builder._current(SimpleNamespace(status="paused", stop_reason=None, current_step=3), coming, 10)
    assert paused.next_label is None and paused.next_at is None and paused.label == "Paused"
    active = builder._current(SimpleNamespace(status="active", stop_reason=None, current_step=3), coming, 10)
    assert active.next_label == "Call Dana" and active.label == "Step 3 of 10"
