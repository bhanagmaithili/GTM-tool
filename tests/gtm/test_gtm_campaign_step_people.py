"""Campaign analytics on the campaign page and per person (R3.4a, R3.4b; Rakesh, 20 Nov 2026): every number of every step opens to the names behind it and the
two always agree; what is left is counted; and the People tab says which campaigns someone is in, whoever runs them and wherever."""
from __future__ import annotations

from sqlalchemy import select, text

from gtm.modules.sequences import engine, step_people, views
from gtm.modules.sequences.models import RunRecord
from gtm.modules.timeline import campaign as timeline
from gtm.modules.prospects.models import ProspectRecord
from tests.gtm.factories import bearer, make_account, token_for
from tests.gtm.test_gtm_outreach import call_step, email_step, enrolled, now, person, rep_actor, sequence_with

STATES = ("reached", "done", "waiting", "skipped", "replies", "meetings", "bounced", "to_come")
PHONE = "+1 415 555 0100"


async def _run(session, enrollment, number: int) -> RunRecord:
    return await session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.step_number == number).execution_options(populate_existing=True))


async def _campaign(session):
    """Seven people in a three-step campaign (email, call, email), each left somewhere different."""
    rep = await rep_actor(session)
    account = await make_account(session, name="Stepco", domain="stepco.example", assigned_to_id=rep.user_id)
    sequence = await sequence_with(session, rep, [email_step(), call_step(1), email_step(2)], name="Three touches")
    names = ("Ana", "Ben", "Cy", "Di", "Eli", "Fay", "Gus")
    people = {name: await person(session, rep, account, name, phone=None if name == "Fay" else PHONE) for name in names}
    rows = {name: await enrolled(session, rep, sequence, contact) for name, contact in people.items()}

    async def sent(name: str, number: int) -> None:
        await engine.advance(session, await _run(session, rows[name], number), status="sent" if number != 2 else "done", at=now())

    # Ana: nothing done. Ben: email sent, call waiting. Cy: email and call done, last email waiting. Di: all three done. Eli: email sent, then replied.
    # Fay: email sent, no phone so the call is skipped, last email waiting. Gus: email skipped by hand.
    for name in ("Ben", "Cy", "Di", "Eli", "Fay"):
        await sent(name, 1)
    for name in ("Cy", "Di"):
        await sent(name, 2)
    await sent("Di", 3)
    await engine.end(session, rows["Eli"], "replied", now=now())
    await engine.skip(session, await _run(session, rows["Gus"], 1))
    await session.flush()
    return rep, sequence, people, rows


async def test_every_number_of_every_step_equals_the_names_behind_it(db_session):
    rep, sequence, people, _rows = await _campaign(db_session)

    results = await views.results(db_session, rep, sequence)

    assert results.enrolled == 7 and [step.number for step in results.steps] == [1, 2, 3]
    seen = {}
    for step in results.steps:
        for state in STATES:
            listed = await step_people.people_at(db_session, rep, sequence, step.number, state)
            assert listed.total == getattr(step, state) == len(listed.people), (step.number, state)
            seen[(step.number, state)] = [one.name.split()[0] for one in listed.people]
    # By name, in order, for a few of them.
    assert seen[(1, "done")] == ["Ben", "Cy", "Di", "Eli", "Fay"] and seen[(1, "waiting")] == ["Ana"] and seen[(1, "skipped")] == ["Gus"] and seen[(1, "replies")] == ["Eli"]
    assert seen[(2, "waiting")] == ["Ben", "Gus"] and seen[(2, "done")] == ["Cy", "Di"] and seen[(2, "skipped")] == ["Fay"]
    # What is left: who is still in the campaign and hasn't got to the step. Eli replied, so isn't to come to anything.
    assert seen[(2, "to_come")] == ["Ana"] and seen[(3, "to_come")] == ["Ana", "Ben", "Gus"]
    assert seen[(1, "to_come")] == [] and "Eli" not in seen[(3, "to_come")]


async def test_a_step_nobody_has_reached_is_listed_with_who_is_to_come_and_an_empty_campaign_lists_nothing(db_session):
    rep = await rep_actor(db_session)
    account = await make_account(db_session, name="Earlyco", domain="earlyco.example", assigned_to_id=rep.user_id)
    sequence = await sequence_with(db_session, rep, [email_step(), email_step(2), email_step(3)], name="Early days")
    assert (await views.results(db_session, rep, sequence)).steps == []
    await enrolled(db_session, rep, sequence, await person(db_session, rep, account, "Ana"))

    steps = (await views.results(db_session, rep, sequence)).steps

    assert [(step.number, step.reached, step.waiting, step.to_come) for step in steps] == [(1, 1, 1, 0), (2, 0, 0, 1), (3, 0, 0, 1)]


async def test_the_names_read_over_the_api_with_where_each_person_stands(api, db_session):
    rep, sequence, people, rows = await _campaign(db_session)
    await db_session.commit()
    headers = bearer(token_for(rep.user_id, "ae"))

    done = await api.get(f"/api/v2/sequences/{sequence}/results/steps/1/people", params={"state": "replies"}, headers=headers)

    assert done.status_code == 200, done.text
    [eli] = done.json()["people"]
    assert (eli["name"], eli["account"], eli["rep"], eli["campaign"], eli["prospect_id"]) == ("Eli Lee", "Stepco", "Ada Rep", "Stopped · Replied", str(people["Eli"]))
    assert (await api.get(f"/api/v2/sequences/{sequence}/results/steps/1/people", params={"state": "nonsense"}, headers=headers)).status_code == 422


async def test_the_people_tab_names_every_campaign_someone_is_in_whoever_runs_it(api, db_session):
    ae, sdr = await rep_actor(db_session, "ae"), await rep_actor(db_session, "sdr")
    account = await make_account(db_session, name="Twoco", domain="twoco.example", assigned_to_id=ae.user_id, sdr_id=sdr.user_id)
    dana = await person(db_session, ae, account, "Dana", sdr_id=sdr.user_id)
    mo = await person(db_session, ae, account, "Mo", sdr_id=sdr.user_id)
    first = await sequence_with(db_session, sdr, [email_step(), email_step(2)], name="SDR track")
    second = await sequence_with(db_session, ae, [email_step(), email_step(2), email_step(3)], name="AE track")
    theirs = await enrolled(db_session, sdr, first, dana)
    await engine.advance(db_session, await _run(db_session, theirs, 1), status="sent", at=now())
    mine = await db_session.get(type(theirs), (await enrolled_as(db_session, ae, second, dana)))
    await db_session.commit()

    rows = {row["name"].split()[0]: row for row in (await api.get("/api/v2/campaign-timeline", params={"account_id": str(account)}, headers=bearer(token_for(ae.user_id, "ae")))).json()["rows"]}

    # Both campaigns, each with its rep, its step and what is done. Before, one of the two was shown and the other not mentioned.
    assert [(c["name"], c["status"], c["step"], c["of"], c["done"], c["here"]) for c in rows["Dana"]["campaigns"]] == [("SDR track", "In progress", 2, 2, 1, True), ("AE track", "In progress", 1, 3, 0, True)]
    assert all(c["rep"] == "Ada Rep" and c["sequence_id"] for c in rows["Dana"]["campaigns"])
    # The touches and the step to act on are the viewer's own campaign's: the AE sees their three steps, not the SDR's two.
    assert rows["Dana"]["current"]["label"] == "Step 1 of 3" and mine.sender_id == ae.user_id
    assert rows["Mo"]["campaigns"] == [] and rows["Mo"]["pace"]["state"] == "none"


async def enrolled_as(session, actor, sequence, contact):
    """A second campaign for someone already in one, by another rep: one each (migration 339)."""
    from gtm.modules.sequences import enroll
    from gtm.modules.sequences.models import EnrollmentRecord
    from gtm.modules.sequences.schemas import EnrollIn

    result = await enroll.enroll(session, actor, sequence, EnrollIn(prospect_ids=[contact], send_as="me"))
    assert result.enrolled + result.queued == 1, result.skipped
    return await session.scalar(select(EnrollmentRecord.id).where(EnrollmentRecord.contact_id == contact, EnrollmentRecord.sequence_id == sequence))


async def test_another_workspaces_campaign_is_named_as_such_and_this_workspaces_own_is_the_one_shown(db_session):
    """Enrollments carry a workspace and the timeline reads them all: a Partnerships campaign is said to be one, and never stands in for Sales' own."""
    rep, sdr = await rep_actor(db_session), await rep_actor(db_session, "sdr")
    account = await make_account(db_session, name="Sharedco", domain="sharedco.example", assigned_to_id=rep.user_id, sdr_id=sdr.user_id)
    dana = await person(db_session, rep, account, "Dana", sdr_id=sdr.user_id)
    ours = await enrolled(db_session, rep, await sequence_with(db_session, rep, [email_step(), email_step(2), email_step(3)], name="Sales track"), dana)
    theirs = await enrolled_as(db_session, sdr, await sequence_with(db_session, sdr, [email_step(), email_step(2)], name="Partner track"), dana)  # added later
    await db_session.execute(text("UPDATE enrollments SET workspace = 'partner' WHERE id = :id"), {"id": theirs})
    await db_session.flush()
    db_session.expire_all()

    shown = await timeline.timeline_for(db_session, [await db_session.get(ProspectRecord, dana)], None)

    [person_row] = shown.rows
    assert person_row.current.label == "Step 1 of 3"  # Sales' own campaign, though the other was added later
    assert [(ref.name, ref.here, ref.sequence_id is None, ref.of) for ref in person_row.campaigns] == [("Sales track", True, False, 3), ("A Partnerships campaign", False, True, 2)]
    assert ours.id == person_row.campaigns[0].enrollment_id
