"""Per-rep learning: pairs kept from a rep's edits, plain rules counted from them, proposed until the rep says OK, and never shared."""
from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select, text

from gtm.modules.outreach import actions, drafter, rep_learning, rep_learning_api, tick
from gtm.modules.outreach.models import RepStyleNoteRecord
from gtm.modules.outreach.rep_learning_api import RuleAnswer, SwitchChange
from gtm.modules.outreach.schemas import DraftEdit
from gtm.platform.errors import Forbidden
from tests.gtm.test_gtm_outreach import admin_actor, company_for, email_step, enrolled, now, person, rep_actor, sequence_with, set_slot, soon, written

_n = RepStyleNoteRecord
OPENER = "I wanted to share a quick thought about your rollout plans."
BODY = "Saw your team moved onto Salesforce in March. We cut implementation time on that migration."


def pair(extra: str = "") -> tuple[str, str]:
    return f"Hi Dana,\n\n{OPENER} {BODY}{extra}\n\nBest,\nRep", f"Hi Dana,\n\n{BODY}{extra}\n\nBest,\nRep"


def test_a_sentence_cut_again_and_again_becomes_a_rule_with_its_count():
    learned = rep_learning.derive([pair(f" Variant {i}.") for i in range(3)])
    assert {item.key for item in learned} == {"cut:i wanted to share", "opener:i wanted to"}
    assert next(item for item in learned if item.key == "cut:i wanted to share").evidence == 3


def test_two_cuts_is_not_a_habit():
    assert rep_learning.derive([pair(), pair()]) == []


def test_em_dashes_and_shortening_are_noticed():
    long = " ".join(["word"] * 60)
    pairs = [(f"Hi Dana,\n\nWe cut time — a lot. {long}\n\nBest,\nRep", "Hi Dana,\n\nWe cut time, a lot.\n\nBest,\nRep") for _ in range(5)]
    keys = {item.key for item in rep_learning.derive(pairs)}
    assert {"em_dash", "shorter"} <= keys


def test_tiny_edits_and_fixed_names_are_not_lessons():
    assert not rep_learning.worth_keeping("Hi Dana, we can help.", "Hi Dana, we can help!")
    assert not rep_learning.worth_keeping("Hi Dan, saw Acme grew to 400 people.", "Hi Dana, saw Acme grew to 450 people.")
    assert rep_learning.worth_keeping(*pair())


async def edited_and_approved(db_session, rep, *, body: str):
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact, body=pair()[0])
    await actions.edit(db_session, rep, draft.id, DraftEdit(subject="Hi", body=body), now())
    await actions.approve(db_session, rep, draft.id, now())
    return draft


async def test_an_edit_is_kept_for_that_rep_when_it_is_approved(db_session):
    rep = await rep_actor(db_session)
    draft = await edited_and_approved(db_session, rep, body=pair()[1])
    rows = (await db_session.scalars(select(_n).where(_n.kind == "pair"))).all()
    assert len(rows) == 1 and rows[0].user_id == rep.user_id and rows[0].draft_id == draft.id and rows[0].message_type == "email"


async def test_an_unchanged_draft_teaches_nothing(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact)
    await actions.approve(db_session, rep, draft.id, now())
    assert (await db_session.scalars(select(_n))).all() == []


async def seed_pairs(db_session, rep, count: int = 3):
    """Each kept edit belongs to a real draft: one whose draft has gone is forgotten."""
    company = await company_for(db_session, rep)
    for i in range(count):
        contact = await person(db_session, rep, company, f"Dana{i}")
        sequence = await sequence_with(db_session, rep, [email_step()], name=f"C{i}")
        await enrolled(db_session, rep, sequence, contact)
        draft = await written(db_session, contact)
        before, after = pair(f" Variant {i}.")
        db_session.add(_n(id=uuid.uuid4(), user_id=rep.user_id, message_type="email", kind="pair", draft_id=draft.id, original=before, final=after, evidence=0, created_at=now(), updated_at=now()))
    await db_session.flush()


async def test_rules_start_proposed_and_only_an_ok_reaches_the_agent(db_session):
    rep = await rep_actor(db_session)
    await seed_pairs(db_session, rep)
    assert await rep_learning.derive_all(db_session, now()) >= 1
    view = await rep_learning_api._view(db_session, rep, rep.user_id)
    assert view.rules and all(rule.status == "proposed" for rule in view.rules)
    assert (await rep_learning.for_item(db_session, rep.user_id, "email"))["rep_rules"] == []

    rule = view.rules[0]
    answered = await rep_learning_api.answer_rule(rule.id, RuleAnswer(status="active"), db_session, rep)
    told = await rep_learning.for_item(db_session, rep.user_id, "email")
    assert told["rep_rules"] == [rule.text] and len(told["rep_examples"]) <= 2 and answered.rules[0].status == "active"
    # The same night's run doesn't redo it, and a later one keeps the rep's answer.
    assert await rep_learning.derive_all(db_session, now()) == 0

    await rep_learning_api.switch_rep_learning(SwitchChange(enabled=False), db_session, await admin_actor(db_session))
    assert await rep_learning.for_item(db_session, rep.user_id, "email") == {"rep_rules": [], "rep_examples": []}


async def test_it_is_one_reps_own_and_the_agent_only_hears_their_own(db_session):
    rep, other = await rep_actor(db_session), await rep_actor(db_session, "sdr")
    db_session.add(_n(id=uuid.uuid4(), user_id=rep.user_id, message_type="email", kind="rule", rule_key="em_dash", text="You take out em dashes.", evidence=3, status="active", created_at=now(), updated_at=now()))
    await db_session.flush()
    with pytest.raises(Forbidden):
        await rep_learning_api.get_rep_learning(db_session, other, rep.user_id)
    assert (await rep_learning.for_item(db_session, other.user_id, "email"))["rep_rules"] == []
    admin = await admin_actor(db_session)
    assert len((await rep_learning_api.get_rep_learning(db_session, admin, rep.user_id)).rules) == 1
    with pytest.raises(Forbidden):
        await rep_learning_api.switch_rep_learning(SwitchChange(enabled=False), db_session, rep)
    reset = await rep_learning_api.reset_rep_learning(db_session, rep, None)
    assert reset.rules == [] and reset.edits_kept == 0


async def test_the_work_item_carries_only_that_reps_active_rules(db_session):
    rep = await rep_actor(db_session)
    db_session.add(_n(id=uuid.uuid4(), user_id=rep.user_id, message_type="email", kind="rule", rule_key="em_dash", text="You take out em dashes.", evidence=3, status="active", created_at=now(), updated_at=now()))
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact)
    draft.needs_refresh = True
    await set_slot(db_session)
    await drafter.plan(db_session, soon(), allowed=True)
    await db_session.refresh(draft)
    from gtm.modules.sourcing.models import StudioRunRecord

    run = await db_session.get(StudioRunRecord, draft.drafting_run_id)
    data = json.loads((await drafter.build(db_session, run, soon()))["data"])
    assert data["items"][0]["rep_rules"] == ["You take out em dashes."] and data["items"][0]["rep_examples"] == []


async def test_an_error_while_keeping_an_edit_never_fails_the_approve(db_session, monkeypatch):
    def boom(*_args):
        raise RuntimeError("learning broke")

    monkeypatch.setattr(rep_learning, "worth_keeping", boom)
    rep = await rep_actor(db_session)
    draft = await edited_and_approved(db_session, rep, body=pair()[1])
    await db_session.refresh(draft)
    assert draft.status in {"approved", "scheduled"}
    assert (await db_session.scalars(select(_n))).all() == []


async def test_an_error_in_the_daily_run_leaves_the_rest_of_the_tick_alone(db_session, monkeypatch):
    async def boom(*_args):
        raise RuntimeError("learning broke")

    monkeypatch.setattr(rep_learning, "_derive_all", boom)
    result = await tick.run(db_session, now(), allowed=True)
    assert result["rep_rules_proposed"] == 0 and {"campaigns_released", "signals_handled", "draft_runs_planned", "linkedin_returned"} <= set(result)
    # Tried once a day, not every minute.
    assert await rep_learning.derive_all(db_session, now()) == 0


async def test_what_was_kept_goes_when_the_prospect_is_deleted(db_session):
    rep = await rep_actor(db_session)
    draft = await edited_and_approved(db_session, rep, body=pair()[1])
    assert len((await db_session.scalars(select(_n))).all()) == 1
    # As the purge does it (app/services/record_purge.py): the enrollments go first, and their drafts, and what was kept from them, go with them.
    await db_session.execute(text("DELETE FROM enrollments WHERE contact_id = :id"), {"id": draft.contact_id})
    await db_session.execute(text("DELETE FROM contacts WHERE id = :id"), {"id": draft.contact_id})
    assert (await db_session.scalars(select(_n))).all() == []
