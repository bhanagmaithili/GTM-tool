"""F2-b: a scheduled email that gets held is told to the rep, with why, once. Nothing here sends, and an error in it never stops anything."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select

from app.models.activity import Activity
from gtm.modules.dealcycle import drafts, intake, scheduled_hold
from gtm.modules.dealcycle.vocabulary import APPROVED, DRAFT
from gtm.modules.outreach import actions, scheduled_held, system_tasks, tick
from gtm.modules.outreach.vocabulary import REPLY_HOLD
from gtm.modules.prospects.models import ProspectRecord
from tests.gtm.deal_cycle_helpers import FakeTokens, FakeWorkspace
from tests.gtm.test_gtm_deal_cycle import NOW, allow, connected, scene as deal_scene
from tests.gtm.test_gtm_outreach_sending import FakeGmail, moment, scene, written

_tasks = system_tasks.tasks


async def held_tasks(session):
    return (await session.execute(select(_tasks.c.title, _tasks.c.description, _tasks.c.assigned_to_id, _tasks.c.recommended_action).where(_tasks.c.system_key.like("scheduled_held:%")))).all()


async def scheduled(db_session):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "Hello Dana", "Quick question")
    await actions.approve(db_session, rep, draft.id, moment(), moment() + timedelta(days=3))
    return rep, contact, draft


async def test_a_scheduled_email_whose_prospect_opts_out_is_told_to_the_rep_once(db_session):
    rep, contact, draft = await scheduled(db_session)
    assert await scheduled_held.sweep(db_session, moment()) == 0, "nothing is stopping it yet"
    person = await db_session.get(ProspectRecord, contact)
    person.do_not_contact, person.do_not_contact_reason = True, "Opted out by replying"
    await db_session.flush()
    assert await scheduled_held.sweep(db_session, moment()) == 1
    assert await scheduled_held.sweep(db_session, moment()) == 0, "once"
    (title, description, assigned, action), = await held_tasks(db_session)
    assert assigned == rep.user_id and action == "scheduled_held" and "was held" in title and "do not contact" in description and "Nothing was sent" in description
    await db_session.refresh(draft)
    assert draft.send_after is not None, "telling the rep changes nothing about the email"


async def test_a_reply_a_stopped_campaign_and_not_interested_are_each_said_plainly(db_session):
    rep, contact, draft = await scheduled(db_session)
    draft.status, draft.hold_reason = "held", REPLY_HOLD
    await db_session.flush()
    assert await scheduled_held.sweep(db_session, moment()) == 1
    assert "they replied" in (await held_tasks(db_session))[0].description

    rep2, contact2, draft2 = await scheduled(db_session)
    draft2.status = "discarded"
    (await db_session.get(ProspectRecord, contact2)).sequence_status = "not_interested"
    await db_session.flush()
    assert await scheduled_held.sweep(db_session, moment()) == 1
    assert any("not interested" in row.description for row in await held_tasks(db_session))


async def test_an_email_that_wasnt_scheduled_is_left_alone(db_session):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "Hello Dana", "Quick question")
    await actions.approve(db_session, rep, draft.id, moment())
    (await db_session.get(ProspectRecord, contact)).do_not_contact = True
    await db_session.flush()
    assert await scheduled_held.sweep(db_session, moment()) == 0 and await held_tasks(db_session) == []


async def test_an_error_telling_the_rep_never_stops_the_tick(db_session, monkeypatch):
    async def boom(*_args):
        raise RuntimeError("notice broke")

    await scheduled(db_session)
    monkeypatch.setattr(scheduled_held, "_sweep", boom)
    assert await scheduled_held.sweep(db_session, moment()) == 0
    result = await tick.run(db_session, moment(), allowed=True)
    assert result["scheduled_held"] == 0 and {"campaigns_released", "draft_runs_planned", "linkedin_returned"} <= set(result)


# Deal-cycle replies


async def deal_reply(db_session, monkeypatch):
    ae, sdr, _, deal = await deal_scene(db_session)
    await connected(db_session, sdr)
    await allow(monkeypatch, "dana@acme.example", ae.email.lower())
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": "Hi Dana", "attachments": []}, NOW)
    await drafts.approve(db_session, sdr, draft.id, NOW, NOW + timedelta(days=1))
    return sdr, draft


async def test_a_deal_reply_is_held_and_told_when_they_write_back_before_its_time(db_session, monkeypatch):
    sdr, draft = await deal_reply(db_session, monkeypatch)
    db_session.add(Activity(id=uuid.uuid4(), type="email", medium="email", email_from="Dana@Acme.example", content="Actually, wait", created_at=NOW + timedelta(hours=2)))
    await db_session.flush()
    gmail = FakeGmail()
    assert (await drafts.run_sends(db_session, gmail, FakeWorkspace(), FakeTokens(), NOW + timedelta(days=2))) == {"sent": 0, "failed": 0}
    assert gmail.sent == [] and draft.status == DRAFT and draft.send_after is None and "wrote back" in draft.error
    assert any("wrote back" in row.title for row in await held_tasks(db_session))


async def test_a_deal_reply_nobody_wrote_back_to_still_goes_at_its_time(db_session, monkeypatch):
    sdr, draft = await deal_reply(db_session, monkeypatch)
    db_session.add(Activity(id=uuid.uuid4(), type="email", medium="email", email_from="dana@acme.example", content="Earlier", created_at=NOW - timedelta(hours=2)))
    await db_session.flush()
    assert await scheduled_hold.hold_replied(db_session, NOW + timedelta(hours=1)) == 0 and draft.status == APPROVED
    assert (await drafts.run_sends(db_session, FakeGmail(), FakeWorkspace(), FakeTokens(), NOW + timedelta(days=2)))["sent"] == 1


async def test_an_error_in_the_deal_hold_never_stops_the_worker_sending(db_session, monkeypatch):
    sdr, draft = await deal_reply(db_session, monkeypatch)

    async def boom(*_args):
        raise RuntimeError("hold broke")

    monkeypatch.setattr(scheduled_hold, "_hold", boom)
    assert (await drafts.run_sends(db_session, FakeGmail(), FakeWorkspace(), FakeTokens(), NOW + timedelta(days=2)))["sent"] == 1
