"""F3-c: an edit to a deal-cycle email is kept for the rep's own writing style when it's approved, goes with its draft, and never turns an approve into an error."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import select, text

from gtm.modules.dealcycle import api as deal_api
from gtm.modules.dealcycle import drafts, intake, payload
from gtm.modules.dealcycle.vocabulary import APPROVED
from gtm.modules.outreach import rep_learning
from gtm.modules.outreach.models import RepStyleNoteRecord
from tests.gtm.test_gtm_deal_cycle import NOW, allow, connected, fake_run, scene

_n = RepStyleNoteRecord
GENERATED = "Hi Dana,\n\nI wanted to share a quick thought about your rollout plans. Saw the team moved onto Salesforce in March. We cut implementation time on that migration.\n\nBest,\nSam"
EDITED = "Hi Dana,\n\nSaw the team moved onto Salesforce in March. We cut implementation time on that migration.\n\nBest,\nSam"


async def saved(db_session, monkeypatch):
    ae, sdr, _, deal = await scene(db_session)
    await connected(db_session, sdr)
    await allow(monkeypatch, "dana@acme.example", ae.email.lower())
    row = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": GENERATED}, NOW)
    return ae, sdr, deal, row


async def test_an_edited_deal_email_is_kept_when_approved_and_an_unedited_one_is_not(db_session, monkeypatch):
    ae, sdr, deal, row = await saved(db_session, monkeypatch)
    await drafts.approve(db_session, sdr, row.id, NOW)
    await rep_learning.capture_deal(db_session, row.id, NOW)
    assert (await db_session.scalars(select(_n))).all() == [], "nothing was changed, so nothing is learned"

    other = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Notes", "body": GENERATED}, NOW)
    await drafts.edit(db_session, sdr, other.id, drafts.CycleDraftEdit(body=EDITED), NOW)
    await drafts.approve(db_session, sdr, other.id, NOW)
    await rep_learning.capture_deal(db_session, other.id, NOW)
    kept = (await db_session.scalars(select(_n))).one()
    assert (kept.message_type, kept.kind, kept.deal_draft_id, kept.draft_id, kept.user_id) == ("deal_email", "pair", other.id, None, other.sender_id)
    assert kept.original == other.generated_body and kept.final == other.body


async def test_a_second_approve_updates_the_same_kept_edit(db_session, monkeypatch):
    ae, sdr, deal, row = await saved(db_session, monkeypatch)
    await drafts.edit(db_session, sdr, row.id, drafts.CycleDraftEdit(body=EDITED), NOW)
    await rep_learning.capture_deal(db_session, row.id, NOW)
    await rep_learning.capture_deal(db_session, row.id, NOW + timedelta(minutes=1))
    assert len((await db_session.scalars(select(_n))).all()) == 1


async def test_what_was_kept_goes_with_its_draft_and_is_only_shown_while_it_lives(db_session, monkeypatch):
    ae, sdr, deal, row = await saved(db_session, monkeypatch)
    await drafts.edit(db_session, sdr, row.id, drafts.CycleDraftEdit(body=EDITED), NOW)
    await rep_learning.capture_deal(db_session, row.id, NOW)
    told = await rep_learning.for_item(db_session, row.sender_id, "deal_email")
    assert told["rep_examples"] == [{"before": row.generated_body, "after": row.body}]
    await db_session.execute(text("DELETE FROM deal_cycle_drafts WHERE id = :id"), {"id": row.id})
    assert (await db_session.scalars(select(_n))).all() == []


async def test_the_deal_run_is_told_only_the_rule_the_reps_ok(db_session, monkeypatch):
    ae, sdr, deal, row = await saved(db_session, monkeypatch)
    db_session.add_all([
        _n(id=uuid.uuid4(), user_id=row.sender_id, message_type="deal_email", kind="rule", rule_key="em_dash", text="You take out em dashes.", evidence=3, status="active", created_at=NOW, updated_at=NOW),
        _n(id=uuid.uuid4(), user_id=row.sender_id, message_type="deal_email", kind="rule", rule_key="shorter", text="You usually shorten drafts.", evidence=4, status="proposed", created_at=NOW, updated_at=NOW),
    ])
    await db_session.flush()
    styles = await rep_learning.for_senders(db_session, [row.sender_id, None, row.sender_id])
    assert styles == {str(row.sender_id): {"rep_rules": ["You take out em dashes."], "rep_examples": []}}


async def test_an_error_keeping_a_deal_edit_never_fails_the_approve(db_session, monkeypatch):
    ae, sdr, deal, row = await saved(db_session, monkeypatch)

    def boom(*_args):
        raise RuntimeError("learning broke")

    monkeypatch.setattr(rep_learning, "worth_keeping", boom)
    await drafts.edit(db_session, sdr, row.id, drafts.CycleDraftEdit(body=EDITED), NOW)
    await deal_api.approve_deal_draft(row.id, db_session, _actor(sdr))
    assert row.status == APPROVED and (await db_session.scalars(select(_n))).all() == []


def _actor(user):
    return user


async def test_the_deal_runs_payload_carries_each_reps_ok_d_rules(db_session, monkeypatch):
    """The payload passed user rows where ids were wanted, so every run logged an error and went out with no rep styles (Deploy, 11 Nov 2026)."""
    ae, sdr, deal, row = await saved(db_session, monkeypatch)
    db_session.add(_n(id=uuid.uuid4(), user_id=ae.user_id, message_type="deal_email", kind="rule", rule_key="em_dash", text="You take out em dashes.", evidence=3, status="active", created_at=NOW, updated_at=NOW))
    await db_session.flush()
    data = json.loads((await payload.build(db_session, await fake_run(db_session, deal), NOW))["data"])
    assert data["rep_style"][str(ae.user_id)]["rep_rules"] == ["You take out em dashes."]
    assert str(sdr.user_id) in data["rep_style"]
