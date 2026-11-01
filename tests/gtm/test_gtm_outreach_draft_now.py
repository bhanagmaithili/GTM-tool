"""An admin's test of the drafter: one contact, at any hour, and nothing sent."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.outreach import actions, draft_now, page
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.schemas import RegenerateDraft
from gtm.modules.outreach.settings import _store
from gtm.modules.outreach.vocabulary import DRAFTER_SLOT
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.schemas import StepIn
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.modules.sourcing import results, runs
from gtm.modules.sourcing.models import StudioJobSlotRecord
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from tests.gtm.factories import bearer, make_account, make_prospect, token_for
from tests.gtm.sourcing_helpers import FakeStudio, wire_agents
from tests.gtm.test_gtm_outreach import admin_actor, rep_actor, sequence_with
from tests.gtm.test_gtm_outreach_sending import FakeGmail, gmail, sender, sessions_of, workspace_in_utc  # noqa: F401

_d = OutreachDraftRecord
# 3am on a Sunday, well outside any sending window.
NIGHT = datetime(2026, 11, 1, 10, 30)


async def scene(session, *, wire: bool = True, **contact):
    admin = await admin_actor(session)
    await session.execute(text("DELETE FROM outreach_inbox WHERE user_id = :id"), {"id": admin.user_id})
    sequence = await sequence_with(session, admin, [StepIn(kind="email", wait_amount=0, goal="Say hello", thread_reply=False, ai_draft=True), StepIn(kind="email", wait_amount=2, goal="Follow up", thread_reply=True, ai_draft=True)], name="Test default")
    conf = outreach_settings(await engine.settings(session))
    await _store(session, admin, {"outreach": {**conf, "default_sequence_id": str(sequence)}})
    if wire:
        await wire_agents(session, DRAFTER_SLOT)
    company = await make_account(session, name="Test Co", domain="test-draftnow.example", assigned_to_id=admin.user_id)
    await make_prospect(session, company, first_name="Test", last_name="Person", email="Test@Draftnow.example", **contact)
    await session.flush()
    return admin


async def _draft(session) -> _d:
    return await session.scalar(select(_d).join(ProspectRecord, ProspectRecord.id == _d.contact_id).where(ProspectRecord.email == "Test@Draftnow.example").execution_options(populate_existing=True))


async def test_one_draft_is_written_at_any_hour_with_no_inbox_and_nothing_goes(db_session, gmail):  # noqa: F811
    admin = await scene(db_session)
    card = await draft_now.draft_now(db_session, admin, " test@draftnow.example ", NIGHT)
    assert card.contact.name == "Test Person" and card.drafting is True and card.channel == "email"
    enrollment = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.id == card.enrollment_id))
    assert enrollment.status == "active" and enrollment.sender_id == admin.user_id
    # It's on this admin's own list, due today, rather than a rep's.
    view = await page.build(db_session, admin, None, "UTC", NIGHT)
    assert [row.id for row in view.due_today] == [card.id] and not view.upcoming

    # The real run, there and back, in the shape Studio really sends.
    studio = FakeStudio()
    await runs.tick(db_session, studio, NIGHT)
    assert studio.agent_calls[0]["agent_id"] == f"agent-{DRAFTER_SLOT}"
    sent = studio.started[0][1]
    assert sent["mode"] == "single" and sent["items"][0]["draft_id"] == str(card.id) and sent["items"][0]["context"]
    answer = {"agent_response": {"files": [], "result": '{"subject": "Quick question", "body": "Hello Test", "inputs": {"touches": []}}', "sessionId": "s1"}, "metadata": {"crm_run_id": studio.agent_calls[0]["metadata"]["crm_run_id"], "job": DRAFTER_SLOT}}
    assert await results.receive(db_session, answer, NIGHT + timedelta(seconds=5)) == {"ok": True}
    draft = await _draft(db_session)
    assert draft.status == "draft" and draft.subject == "Quick question" and draft.body == "Hello Test" and draft.drafting_run_id is None
    # Nothing goes: it isn't approved, and there's no inbox.
    await sender.run_sends(sessions_of(db_session), gmail, NIGHT + timedelta(hours=8))
    assert gmail.sent == [] and (await _draft(db_session)).status == "draft"


async def test_regenerate_works_on_it_at_any_hour_too(db_session):
    admin = await scene(db_session)
    card = await draft_now.draft_now(db_session, admin, "test@draftnow.example", NIGHT)
    studio = FakeStudio()
    await runs.tick(db_session, studio, NIGHT)
    await results.receive(db_session, {"agent_response": {"result": '{"subject": "S", "body": "First"}'}, "metadata": {"crm_run_id": studio.agent_calls[0]["metadata"]["crm_run_id"]}}, NIGHT)
    again = await actions.regenerate(db_session, admin, card.id, RegenerateDraft(instruction="Shorter"), NIGHT + timedelta(minutes=1))
    assert again.drafting is True


async def test_only_an_admin_can(api, db_session):
    await scene(db_session)
    rep = await rep_actor(db_session, role="sdr", inboxes=0)
    with pytest.raises(Forbidden):
        await draft_now.draft_now(db_session, rep, "test@draftnow.example", NIGHT)
    await db_session.commit()
    answer = await api.post("/api/v2/outreach/draft-now", json={"email": "test@draftnow.example"}, headers=bearer(token_for(rep.user_id, "sdr")))
    assert answer.status_code == 403


async def test_it_works_through_the_route(api, db_session):
    admin = await scene(db_session)
    await db_session.commit()
    answer = await api.post("/api/v2/outreach/draft-now", json={"email": "test@draftnow.example"}, headers=bearer(token_for(admin.user_id, "admin")))
    assert answer.status_code == 201 and answer.json()["contact"]["name"] == "Test Person" and answer.json()["drafting"] is True


async def test_someone_unknown_or_who_cant_be_contacted_is_refused_and_leaves_nothing(db_session):
    admin = await scene(db_session)
    with pytest.raises(NotFound, match="that email"):
        await draft_now.draft_now(db_session, admin, "nobody@draftnow.example", NIGHT)
    contact = await db_session.scalar(select(ProspectRecord).where(ProspectRecord.email == "Test@Draftnow.example"))
    contact.do_not_contact = True
    await db_session.flush()
    with pytest.raises(Unprocessable, match="do not contact"):
        await draft_now.draft_now(db_session, admin, "test@draftnow.example", NIGHT)
    assert await db_session.scalar(select(EnrollmentRecord.id).where(EnrollmentRecord.contact_id == contact.id)) is None


async def test_someone_already_in_a_campaign_is_refused(db_session):
    admin = await scene(db_session)
    await draft_now.draft_now(db_session, admin, "test@draftnow.example", NIGHT)
    with pytest.raises(Unprocessable, match="Already in"):
        await draft_now.draft_now(db_session, admin, "test@draftnow.example", NIGHT)


async def test_with_no_drafter_it_says_so(db_session):
    admin = await scene(db_session, wire=False)
    slot = await db_session.get(StudioJobSlotRecord, DRAFTER_SLOT)
    slot.studio_id = None
    await db_session.flush()
    with pytest.raises(Conflict, match="no agent ID"):
        await draft_now.draft_now(db_session, admin, "test@draftnow.example", NIGHT)
