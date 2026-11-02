"""How it's going with one person and across an account (spec 37): the People tab's Outreach column and the account list's."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, text

from gtm.modules.outreach import linkedin_touch
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.modules.timeline.pace import late_before, working_days_since
from gtm.platform.auth import Actor
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, token_for
from tests.gtm.test_gtm_campaign_timeline import email, states, timeline
from tests.gtm.test_gtm_outreach import company_for, connect_step, draft_of, email_step, enrolled, message_step, person, rep_actor, sequence_with

LONG_AGO = timedelta(days=12)


async def pace_of(api, db_session, contact: uuid.UUID) -> dict:
    await db_session.commit()
    return (await timeline(api, db_session, prospect_id=[str(contact)]))["rows"][0]["pace"]


async def run_at(session, enrollment: EnrollmentRecord, number: int) -> RunRecord:
    return await session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.step_number == number).execution_options(populate_existing=True))


async def due(session, run: RunRecord, ago: timedelta) -> None:
    run.due_at = utc_now_naive() - ago
    await session.flush()


async def campaign_on(session, rep: Actor, name: str, steps: int = 3, company: uuid.UUID | None = None) -> tuple[uuid.UUID, uuid.UUID, EnrollmentRecord]:
    company = company or await company_for(session, rep, name=name)
    contact = await person(session, rep, company, name.replace(" ", ""))
    sequence = await sequence_with(session, rep, [email_step(index) for index in range(steps)], name=f"{name} {uuid.uuid4().hex[:4]}")
    return company, contact, await enrolled(session, rep, sequence, contact)


async def accounts(api, rep: Actor, **params: Any) -> list[dict]:
    response = await api.get("/api/v2/accounts", params={"limit": 50, **params}, headers=bearer(token_for(rep.user_id)))
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_late_means_more_than_a_working_day_past_due():
    monday, tuesday, saturday = datetime(2026, 11, 2, 10), datetime(2026, 11, 3, 10), datetime(2026, 11, 7, 10)
    # Friday's step isn't late on Monday, but it is by Tuesday.
    assert late_before(monday) == datetime(2026, 10, 30)
    assert late_before(tuesday) == datetime(2026, 11, 2)
    assert late_before(saturday) == datetime(2026, 11, 6)
    assert working_days_since(datetime(2026, 10, 29, 16), monday) == 2
    assert working_days_since(datetime(2026, 10, 30, 16), tuesday) == 2
    assert working_days_since(monday, monday) == 0


async def test_a_step_past_due_reads_as_late_and_points_at_its_draft(api, db_session):
    rep = await rep_actor(db_session)
    _company, contact, enrollment = await campaign_on(db_session, rep, "Latecorp")
    run = await run_at(db_session, enrollment, 1)
    await due(db_session, run, LONG_AGO)

    pace = await pace_of(api, db_session, contact)
    draft = await draft_of(db_session, contact)
    assert pace["state"] == "late" and pace["act"] == "step" and pace["late_days"] >= 8
    assert pace["step"]["run_id"] == str(run.id) and pace["step"]["kind"] == "email" and (pace["step"]["number"], pace["step"]["of"]) == (1, 3)
    assert pace["step"]["draft_id"] == str(draft.id) and pace["step"]["sender_id"] == str(rep.user_id)

    # Due now: on time, and still something for the rep to do.
    await due(db_session, run, timedelta(minutes=5))
    pace = await pace_of(api, db_session, contact)
    assert (pace["state"], pace["act"], pace["late_days"]) == ("not_started", "step", None)

    # Due later: nothing to do yet.
    await due(db_session, run, -timedelta(days=2))
    pace = await pace_of(api, db_session, contact)
    assert (pace["state"], pace["act"]) == ("not_started", None) and pace["step"]["due_at"]

    # Once something's gone it's on time rather than not started.
    await engine.advance(db_session, run, status="sent", at=utc_now_naive())
    assert (await pace_of(api, db_session, contact))["state"] == "on_time"


async def test_a_manual_linkedin_task_can_be_late_and_stops_being_once_done(api, db_session):
    rep = await rep_actor(db_session)
    await db_session.execute(text("UPDATE linkedin_send_rep SET enabled = false WHERE user_id = :id"), {"id": rep.user_id})
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    enrollment = await enrolled(db_session, rep, await sequence_with(db_session, rep, [connect_step(), email_step(3)]), contact)
    linkedin = await run_at(db_session, enrollment, 1)
    await due(db_session, linkedin, LONG_AGO)

    pace = await pace_of(api, db_session, contact)
    note = await db_session.scalar(text("SELECT id FROM outreach_draft WHERE run_id = :id"), {"id": linkedin.id})
    assert (pace["state"], pace["step"]["kind"], pace["step"]["draft_id"]) == ("late", "linkedin", str(note))

    assert await engine.complete_task(db_session, linkedin.task_id)
    pace = await pace_of(api, db_session, contact)
    assert pace["state"] == "on_time" and pace["step"]["kind"] == "email"


async def test_an_answer_since_the_campaign_began_says_how_it_went_and_an_older_one_or_an_acceptance_doesnt_hide_a_late_step(api, db_session):
    rep = await rep_actor(db_session)
    _company, contact, enrollment = await campaign_on(db_session, rep, "Answercorp")
    await due(db_session, await run_at(db_session, enrollment, 1), LONG_AGO)
    before = enrollment.enrolled_at - timedelta(days=30)
    await email(db_session, contact, before, event="email_sent")
    await email(db_session, contact, before + timedelta(days=1), event="lead_not_interested")
    assert (await pace_of(api, db_session, contact))["state"] == "late"

    await linkedin_touch.set_link(db_session, contact, rep.user_id, "connected", utc_now_naive())
    assert (await pace_of(api, db_session, contact))["state"] == "late"

    await email(db_session, contact, enrollment.enrolled_at + timedelta(minutes=1), event="email_sent")
    await email(db_session, contact, enrollment.enrolled_at + timedelta(minutes=2), event="lead_not_interested")
    pace = await pace_of(api, db_session, contact)
    assert (pace["state"], pace["act"], pace["step"]) == ("negative", "response", None)


async def test_someone_paused_finished_taken_out_or_never_in_a_campaign(api, db_session):
    rep = await rep_actor(db_session)
    company, contact, enrollment = await campaign_on(db_session, rep, "Statecorp")
    await due(db_session, await run_at(db_session, enrollment, 1), LONG_AGO)

    await engine.pause(db_session, enrollment, until=None, reason="On holiday")
    assert (await pace_of(api, db_session, contact))["state"] == "paused"
    await engine.end(db_session, enrollment, "manual", now=utc_now_naive())
    assert (await pace_of(api, db_session, contact))["state"] == "finished"

    other = await person(db_session, rep, company, "Never")
    assert await pace_of(api, db_session, other) == {"state": "none", "late_days": None, "step": None, "act": None, "also": None}
    taken_out = await enrolled(db_session, rep, await sequence_with(db_session, rep, [email_step()]), other)
    await engine.end(db_session, taken_out, "removed", now=utc_now_naive())
    assert (await pace_of(api, db_session, other))["state"] == "none"


async def test_a_message_waiting_for_an_acceptance_is_still_to_come_and_the_campaign_carries_on(api, db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana", linkedin_url="https://www.linkedin.com/in/dana-pace/")
    await linkedin_touch.set_link(db_session, contact, rep.user_id, "pending", utc_now_naive())
    enrollment = await enrolled(db_session, rep, await sequence_with(db_session, rep, [message_step(), email_step(1)]), contact)
    await db_session.commit()

    row = (await timeline(api, db_session, prospect_id=[str(contact)]))["rows"][0]
    assert states(row) == ["planned", "planned"]
    assert row["pace"]["step"]["kind"] == "email"
    assert (await run_at(db_session, enrollment, 1)).outcome == "waiting_accept"


async def test_the_account_list_counts_touches_says_how_its_going_and_filters_and_sorts_by_it(api, db_session):
    rep = await rep_actor(db_session)
    late_company, late_person, late_run = await campaign_on(db_session, rep, "Listlate")
    await due(db_session, await run_at(db_session, late_run, 1), LONG_AGO)
    _same, _on_time_person, on_time_run = await campaign_on(db_session, rep, "Listontime", company=late_company)
    await due(db_session, await run_at(db_session, on_time_run, 1), -timedelta(days=2))
    # One step that can't run for them comes off the total.
    skipped = await run_at(db_session, on_time_run, 1)
    skipped.status, skipped.outcome = "skipped", "no_usable_email"
    fine_company, _fine_person, fine_run = await campaign_on(db_session, rep, "Listfine")
    await engine.advance(db_session, await run_at(db_session, fine_run, 1), status="sent", at=utc_now_naive())
    await due(db_session, await run_at(db_session, fine_run, 2), -timedelta(days=2))
    nothing = await company_for(db_session, rep, name="Listnothing")
    ended_company, _ended_person, ended_run = await campaign_on(db_session, rep, "Listended")
    await engine.advance(db_session, await run_at(db_session, ended_run, 1), status="sent", at=utc_now_naive())
    await engine.end(db_session, ended_run, "manual", now=utc_now_naive())
    await email(db_session, late_person, late_run.enrolled_at + timedelta(minutes=1), event="email_sent")
    await email(db_session, late_person, late_run.enrolled_at + timedelta(minutes=2), event="lead_interested")
    await db_session.commit()

    shown = {item["id"]: item["outreach"] for item in await accounts(api, rep, mine=True)}
    late = shown[str(late_company)]
    assert (late["status"], late["total"], late["done"], late["late"], late["positive"], late["negative"]) == ("late", 5, 0, 1, 1, 0)
    assert late["late_detail"].startswith("1 email · oldest ")
    assert (shown[str(fine_company)]["status"], shown[str(fine_company)]["total"], shown[str(fine_company)]["done"], shown[str(fine_company)]["late_detail"]) == ("on_time", 3, 1, None)
    assert (shown[str(ended_company)]["status"], shown[str(ended_company)]["total"], shown[str(ended_company)]["done"]) == ("finished", 1, 1)
    assert shown[str(nothing)] is None

    def ids(items: list[dict]) -> set[str]:
        return {item["id"] for item in items}

    assert ids(await accounts(api, rep, mine=True, outreach="late")) == {str(late_company)}
    assert ids(await accounts(api, rep, mine=True, outreach="on_time")) == {str(fine_company)}
    assert ids(await accounts(api, rep, mine=True, outreach="finished")) == {str(ended_company)}
    assert ids(await accounts(api, rep, mine=True, outreach="none")) == {str(nothing)}
    assert (await accounts(api, rep, mine=True, sort="late_desc"))[0]["id"] == str(late_company)

    summary = (await api.get("/api/v2/accounts/summary", params={"mine": True, "outreach": "late"}, headers=bearer(token_for(rep.user_id)))).json()
    # A count leaves out its own filter, so it shows where a click would go.
    assert (summary["outreach_late"], summary["outreach_on_time"], summary["outreach_none"]) == (1, 1, 1)
    assert summary["total"] == 1


async def test_an_account_with_no_campaign_still_says_who_was_reached_and_how_they_answered(api, db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep, name="Listhistory")
    keen, cross, quiet = [await person(db_session, rep, company, first) for first in ("Keen", "Cross", "Quiet")]
    await person(db_session, rep, company, "Untouched")
    at = utc_now_naive() - timedelta(days=30)
    for contact in (keen, cross, quiet):
        await email(db_session, contact, at, event="email_sent")
    await email(db_session, keen, at + timedelta(minutes=1), event="lead_interested")
    await email(db_session, cross, at + timedelta(minutes=1), event="lead_not_interested")
    untouched = await company_for(db_session, rep, name="Listuntouched")
    await person(db_session, rep, untouched, "Nobody")
    await db_session.commit()

    shown = {item["id"]: item["outreach"] for item in await accounts(api, rep, mine=True)}
    said = shown[str(company)]
    assert (said["status"], said["total"], said["done"], said["late"], said["late_detail"]) == ("none", 0, 0, 0, None)
    assert (said["people"], said["reached"], said["positive"], said["negative"]) == (4, 3, 1, 1)
    people_tab = (await timeline(api, db_session, account_id=str(company)))["summary"]
    assert (said["people"], said["reached"], said["positive"], said["negative"]) == (people_tab["people"], people_tab["reached"], people_tab["positive"], people_tab["negative"])
    assert shown[str(untouched)] is None

    # Saying how people answered doesn't put it in a campaign.
    assert {item["id"] for item in await accounts(api, rep, mine=True, outreach="none")} == {str(company), str(untouched)}
    assert await accounts(api, rep, mine=True, outreach="finished") == []


async def test_the_people_list_narrows_to_those_running_late(api, db_session):
    rep = await rep_actor(db_session)
    company, late_person, late_run = await campaign_on(db_session, rep, "Peoplelate")
    await due(db_session, await run_at(db_session, late_run, 1), LONG_AGO)
    await campaign_on(db_session, rep, "Peoplefine", company=company)
    await db_session.commit()

    response = await api.get("/api/v2/prospects", params={"account_id": str(company), "outreach": "late"}, headers=bearer(token_for(rep.user_id)))
    assert response.status_code == 200, response.text
    assert [item["id"] for item in response.json()["items"]] == [str(late_person)]


async def test_the_prospects_list_says_how_it_has_gone_with_someone_since_their_campaign_began(api, db_session):
    rep = await rep_actor(db_session)
    company, contact, enrollment = await campaign_on(db_session, rep, "Dotcorp")
    await db_session.commit()

    async def state() -> str | None:
        response = await api.get("/api/v2/prospects", params={"account_id": str(company)}, headers=bearer(token_for(rep.user_id)))
        assert response.status_code == 200, response.text
        return response.json()["items"][0]["campaign"]["latest_state"]

    assert await state() == "planned"
    # What happened before this campaign began isn't how this one's going.
    before = enrollment.enrolled_at - timedelta(days=30)
    await email(db_session, contact, before, event="email_sent")
    await email(db_session, contact, before + timedelta(days=1), event="lead_not_interested")
    await db_session.commit()
    assert await state() == "planned"

    await email(db_session, contact, enrollment.enrolled_at + timedelta(minutes=1), event="email_sent")
    await db_session.commit()
    assert await state() == "sent"

    await email(db_session, contact, enrollment.enrolled_at + timedelta(minutes=2), event="lead_interested")
    await db_session.commit()
    assert await state() == "positive"

    # A later touch with no answer yet doesn't hide the answer.
    await email(db_session, contact, enrollment.enrolled_at + timedelta(minutes=30), event="email_sent")
    await db_session.commit()
    assert await state() == "positive"


async def test_the_summaries_match_what_each_accounts_people_tab_says(api, db_session):
    rep = await rep_actor(db_session)
    first, contact, enrollment = await campaign_on(db_session, rep, "Sumone")
    second, _other, _run = await campaign_on(db_session, rep, "Sumtwo")
    await email(db_session, contact, enrollment.enrolled_at + timedelta(minutes=1), event="email_sent")
    await email(db_session, contact, enrollment.enrolled_at + timedelta(minutes=2), event="lead_interested")
    await db_session.commit()

    response = await api.get("/api/v2/campaign-timeline/summaries", params={"account_id": [str(first), str(second)]}, headers=bearer(token_for(rep.user_id)))
    assert response.status_code == 200, response.text
    found = response.json()
    assert found[str(first)] == (await timeline(api, db_session, account_id=str(first)))["summary"]
    assert found[str(second)] == (await timeline(api, db_session, account_id=str(second)))["summary"]
    assert found[str(first)]["positive"] == 1 and found[str(second)]["positive"] == 0

    assert (await api.get("/api/v2/campaign-timeline/summaries", headers=bearer(token_for(rep.user_id)))).status_code == 422


async def test_someone_who_is_to_get_no_more_outreach_isnt_late_or_linked_however_their_campaign_stands(api, db_session):
    rep = await rep_actor(db_session)
    company, contact, enrollment = await campaign_on(db_session, rep, "Stopcorp")
    await due(db_session, await run_at(db_session, enrollment, 1), LONG_AGO)
    assert (await pace_of(api, db_session, contact))["state"] == "late"

    async def marked(**fields: Any) -> dict:
        person = await db_session.get(ProspectRecord, contact, populate_existing=True)
        for name, value in fields.items():
            setattr(person, name, value)
        await db_session.flush()
        return await pace_of(api, db_session, contact)

    for fields, state, act in (
        ({"sequence_status": "replied"}, "replied", "response"),
        ({"sequence_status": "not_interested"}, "negative", "response"),
        ({"sequence_status": "meeting_booked"}, "meeting", None),
        ({"sequence_status": "unsubscribed"}, "opted_out", None),
        ({"sequence_status": None, "do_not_contact": True}, "do_not_contact", None),
    ):
        pace = await marked(**fields)
        assert (pace["state"], pace["act"], pace["step"], pace["also"]) == (state, act, None, None), fields

    # Nor does it count as late across the account: stopped before anything went, they were never really in it.
    shown = {item["id"]: item["outreach"] for item in await accounts(api, rep, mine=True)}
    assert shown[str(company)] is None
    assert str(company) not in {item["id"] for item in await accounts(api, rep, mine=True, outreach="late")}
    response = await api.get("/api/v2/prospects", params={"account_id": str(company), "outreach": "late"}, headers=bearer(token_for(rep.user_id)))
    assert response.json()["items"] == []


async def test_someone_at_a_parked_account_isnt_late_or_linked(api, db_session):
    rep = await rep_actor(db_session)
    company, contact, enrollment = await campaign_on(db_session, rep, "Parkedcorp")
    await due(db_session, await run_at(db_session, enrollment, 1), LONG_AGO)
    await db_session.execute(text("UPDATE companies SET account_status = 'dnd' WHERE id = :c"), {"c": company})

    pace = await pace_of(api, db_session, contact)
    assert (pace["state"], pace["step"]) == ("account_inactive", None)
    assert str(company) not in {item["id"] for item in await accounts(api, rep, outreach="late", origin="all", status="dnd")}


async def test_the_email_a_campaign_waits_on_is_linked_beside_a_manual_linkedin_step(api, db_session):
    rep = await rep_actor(db_session)
    await db_session.execute(text("UPDATE linkedin_send_rep SET enabled = false WHERE user_id = :id"), {"id": rep.user_id})
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    enrollment = await enrolled(db_session, rep, await sequence_with(db_session, rep, [connect_step(), email_step()]), contact)
    await due(db_session, await run_at(db_session, enrollment, 1), timedelta(hours=2))
    email_run = await run_at(db_session, enrollment, 2)
    await due(db_session, email_run, timedelta(hours=1))

    pace = await pace_of(api, db_session, contact)
    draft_id = await db_session.scalar(text("SELECT id FROM outreach_draft WHERE run_id = :id"), {"id": email_run.id})
    assert (pace["act"], pace["step"]["kind"], pace["also"]["kind"], pace["also"]["draft_id"]) == ("step", "linkedin", "email", str(draft_id))

    # Not due yet, it isn't offered.
    await due(db_session, email_run, -timedelta(days=2))
    assert (await pace_of(api, db_session, contact))["also"] is None
