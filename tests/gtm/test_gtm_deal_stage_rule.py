"""What a deal's stage does to the campaigns at its account (R1.2, Rakesh 20 Nov 2026): a demo pauses the people on the deal and nobody else, Qualified lead
ends what is left, a fall-back only asks the rep, and none of it happens until the setting is turned on."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, text

from gtm.modules.outreach import deal_stage_rule as rule, pauses
from gtm.modules.outreach.pause_models import CampaignPauseRecord
from gtm.modules.outreach.schemas import ResumeBody
from gtm.modules.outreach.vocabulary import RESUME_ACTION
from gtm.modules.sequences import engine, rules
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.tools import deal_stage_rule as tool
from tests.gtm.factories import bearer, make_account, make_deal, token_for
from tests.gtm.test_gtm_outreach import admin_actor, email_step, enrolled, now, person, rep_actor, sequence_with

LATER = timedelta(minutes=5)


async def _fresh(session, enrollment) -> EnrollmentRecord:
    return await session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.id == enrollment.id).execution_options(populate_existing=True))


async def _notes(session, contact) -> list[str]:
    return list((await session.execute(text("SELECT content FROM activities WHERE contact_id = :id AND type = 'note' AND source = 'campaign' ORDER BY created_at, content"), {"id": contact})).scalars().all())


async def _resume_tasks(session, contact) -> int:
    return int(await session.scalar(text("SELECT count(*) FROM tasks WHERE entity_id = :id AND recommended_action = :action AND status = 'open'"), {"id": contact, "action": RESUME_ACTION}))


async def _on_deal(session, deal, contact) -> None:
    await session.execute(text("INSERT INTO deal_contacts (deal_id, contact_id, role, added_at) VALUES (:d, :c, 'meeting', now())"), {"d": deal, "c": contact})


async def _stage(session, deal, stage: str) -> None:
    await session.execute(text("UPDATE deals SET stage = :stage, stage_entered_at = :at WHERE id = :id"), {"stage": stage, "at": now() + LATER, "id": deal})


async def _scene(session, stage: str = "demo_scheduled"):
    """Dana and Mo at one account, each in the rep's campaign; then a deal reaches ``stage`` with Dana on it."""
    rep = await rep_actor(session)
    account = await make_account(session, name="Demo Co", domain="democo.example", assigned_to_id=rep.user_id)
    sequence = await sequence_with(session, rep, [email_step(), email_step(2), email_step(3)], name="Outbound")
    dana, mo = await person(session, rep, account, "Dana"), await person(session, rep, account, "Mo")
    rows = {"Dana": await enrolled(session, rep, sequence, dana), "Mo": await enrolled(session, rep, sequence, mo)}
    deal = await make_deal(session, account, name="Demo Co - Beacon", stage=stage, stage_entered_at=now() + LATER, assigned_to_id=rep.user_id)
    await _on_deal(session, deal, dana)
    # Mo is on the deal's list too, but only because the account linker puts everyone at the account there: the demo isn't with Mo.
    await session.execute(text("INSERT INTO deal_contacts (deal_id, contact_id, role, added_at) VALUES (:d, :c, 'auto_linked', now())"), {"d": deal, "c": mo})
    await session.flush()
    return rep, account, sequence, {"Dana": dana, "Mo": mo}, rows, deal


async def test_it_ships_off_and_only_counts_what_it_would_do(db_session):
    _rep, _account, _sequence, people, rows, _deal = await _scene(db_session)

    assert await rule.run(db_session, now()) == {"paused": 0, "ended": 0, "asked": 0}
    found = await rule.would_affect(db_session)

    assert (found.on, found.would_pause, found.would_end, found.would_ask, found.accounts, found.capped) == (False, 1, 0, 0, 1, False)
    assert [(await _fresh(db_session, rows[name])).status for name in ("Dana", "Mo")] == ["active", "active"]
    assert await _notes(db_session, people["Dana"]) == []
    assert "would pause 1 campaign(s)" in "\n".join(tool.report(found)) and tool.report(found)[0] == "The rule is OFF."


async def test_a_demo_pauses_the_person_on_the_deal_with_a_note_and_their_colleague_carries_on(db_session):
    rep, _account, _sequence, people, rows, deal = await _scene(db_session)
    await tool.switch(db_session, True)

    assert await rule.run(db_session, now()) == {"paused": 1, "ended": 0, "asked": 0}

    dana, mo = await _fresh(db_session, rows["Dana"]), await _fresh(db_session, rows["Mo"])
    assert (dana.status, mo.status) == ("paused", "active")
    [pause] = (await db_session.scalars(select(CampaignPauseRecord))).all()
    assert (pause.enrollment_id, pause.scope, pause.reason, pause.deal_id, pause.rep_user_id, pause.review_status) == (dana.id, rule.SCOPE, "meeting_booked", deal, None, None)
    [note] = await _notes(db_session, people["Dana"])
    assert note.startswith("Campaign paused by the CRM: Meeting booked - A demo is scheduled with them on the deal “Demo Co - Beacon”.")
    assert await _notes(db_session, people["Mo"]) == []
    # It runs every minute and does it once.
    assert await rule.run(db_session, now()) == {"paused": 0, "ended": 0, "asked": 0}
    assert (await rule.would_affect(db_session)).would_pause == 0

    # The rep resumes by hand, as with any pause: it is their decision, and the rule doesn't pause it again while the deal stays where it is.
    await pauses.resume(db_session, rep, pause.id, ResumeBody(comment="They asked to keep hearing from us before the demo."), now())
    assert await rule.run(db_session, now()) == {"paused": 0, "ended": 0, "asked": 0}
    assert (await _fresh(db_session, rows["Dana"])).status == "active"


async def test_qualified_lead_ends_what_is_left_at_the_account_and_not_a_campaign_started_afterwards(db_session):
    rep, account, sequence, people, rows, deal = await _scene(db_session)
    await tool.switch(db_session, True)
    await rule.run(db_session, now())  # Dana paused for the demo
    await _stage(db_session, deal, "qualified_lead")

    assert await rule.run(db_session, now()) == {"paused": 0, "ended": 2, "asked": 0}

    for name in ("Dana", "Mo"):
        ended = await _fresh(db_session, rows[name])
        assert (ended.status, ended.stop_reason) == ("stopped", rule.END_REASON)
        assert (await _notes(db_session, people[name]))[-1] == "Campaign ended by the CRM: the deal “Demo Co - Beacon” reached Qualified lead, which ends early outreach at this account."
    # Dana's pause is closed with it, and nobody is asked to resume a campaign that has ended.
    [pause] = (await db_session.scalars(select(CampaignPauseRecord).execution_options(populate_existing=True))).all()
    assert pause.resumed_at is not None and await _resume_tasks(db_session, people["Dana"]) == 0
    assert await rule.run(db_session, now()) == {"paused": 0, "ended": 0, "asked": 0}
    # Someone added after the deal got there was added knowing it: theirs is left alone.
    await db_session.execute(text("UPDATE deals SET stage_entered_at = :at WHERE id = :id"), {"at": now() - timedelta(days=1), "id": deal})
    kim = await person(db_session, rep, account, "Kim")
    await db_session.execute(text("UPDATE sequence_settings SET settings = jsonb_set(settings, '{outreach,late_stages}', '[]'::jsonb) WHERE id = 1"))
    late = await enroll_past_the_deal(db_session, rep, sequence, kim)
    assert await rule.run(db_session, now()) == {"paused": 0, "ended": 0, "asked": 0} and (await _fresh(db_session, late)).status in ("active", "queued")


async def enroll_past_the_deal(session, rep, sequence, contact) -> EnrollmentRecord:
    from gtm.modules.sequences import enroll

    row = await enroll.begin(session, await session.get(type(await _sequence(session, sequence)), sequence), await _contact(session, contact), None, by=rep.user_id, sender=rep.user_id, conf=await engine.settings(session))
    await session.flush()
    return row


async def _sequence(session, sequence_id):
    from gtm.modules.sequences.models import SequenceRecord

    return await session.get(SequenceRecord, sequence_id)


async def _contact(session, contact_id):
    from gtm.modules.prospects.models import ProspectRecord

    return await session.get(ProspectRecord, contact_id)


async def test_a_cancelled_demo_or_a_deal_that_falls_back_asks_the_rep_once_and_resumes_nothing(db_session):
    rep, _account, _sequence, people, rows, deal = await _scene(db_session)
    await tool.switch(db_session, True)
    await rule.run(db_session, now())
    # Demo done is not a fall-back: it stays paused and nobody is asked.
    await _stage(db_session, deal, "demo_done")
    assert await rule.run(db_session, now()) == {"paused": 0, "ended": 0, "asked": 0}

    await _stage(db_session, deal, "discovery_done")
    assert (await rule.would_affect(db_session)).would_ask == 1
    assert await rule.run(db_session, now()) == {"paused": 0, "ended": 0, "asked": 1}

    assert (await _fresh(db_session, rows["Dana"])).status == "paused"
    assert await _resume_tasks(db_session, people["Dana"]) == 1
    task = (await db_session.execute(text("SELECT assigned_to_id, title FROM tasks WHERE entity_id = :id AND recommended_action = :a"), {"id": people["Dana"], "a": RESUME_ACTION})).one()
    assert (task.assigned_to_id, task.title) == (rep.user_id, "Resume campaign for Dana Lee?")
    assert (await _notes(db_session, people["Dana"]))[-1].startswith("The demo was cancelled or the deal moved back.")
    # The rep leaves it paused (the task is dismissed): they are not asked again every minute.
    await db_session.execute(text("UPDATE tasks SET status = 'dismissed' WHERE entity_id = :id AND recommended_action = :a"), {"id": people["Dana"], "a": RESUME_ACTION})
    assert await rule.run(db_session, now()) == {"paused": 0, "ended": 0, "asked": 0} and await _resume_tasks(db_session, people["Dana"]) == 0
    # The same Resume as any pause still works.
    [pause] = (await db_session.scalars(select(CampaignPauseRecord))).all()
    await pauses.resume(db_session, rep, pause.id, ResumeBody(comment="Demo is off for now, carrying on."), now())
    assert (await _fresh(db_session, rows["Dana"])).status == "active"


async def test_while_it_is_on_a_new_deal_at_the_account_no_longer_ends_everyones_campaign(db_session):
    """The older account-wide stop (a deal opened after they were added) gives way to this rule, and is unchanged while the rule is off."""
    _rep, _account, _sequence, _people, rows, deal = await _scene(db_session, stage="discovery_scheduled")
    await db_session.execute(text("UPDATE deals SET created_at = :at WHERE id = :id"), {"at": now() + LATER, "id": deal})
    mo = await _fresh(db_session, rows["Mo"])

    assert await rules.stop_now(db_session, mo, await engine.settings(db_session)) == "deal_opened"
    await tool.switch(db_session, True)
    assert rule.is_on(await engine.settings(db_session)) is True
    assert await rules.stop_now(db_session, mo, await engine.settings(db_session)) is None
    await tool.switch(db_session, False)
    assert await rules.stop_now(db_session, mo, await engine.settings(db_session)) == "deal_opened"


async def test_only_an_admin_reads_the_count_and_reading_it_changes_nothing(api, db_session):
    rep, _account, _sequence, _people, rows, _deal = await _scene(db_session)
    admin = await admin_actor(db_session)
    await db_session.commit()

    assert (await api.get("/api/v2/outreach/deal-stage-rule", headers=bearer(token_for(rep.user_id, "ae")))).status_code == 403
    seen = await api.get("/api/v2/outreach/deal-stage-rule", headers=bearer(token_for(admin.user_id, "admin")))

    nothing = {"on": False, "would_pause": 0, "would_end": 0, "would_ask": 0, "accounts": 0, "capped": False, "partner": None}
    assert seen.status_code == 200 and seen.json() == {"on": False, "would_pause": 1, "would_end": 0, "would_ask": 0, "accounts": 1, "capped": False, "partner": nothing}
    assert (await _fresh(db_session, rows["Dana"])).status == "active"
