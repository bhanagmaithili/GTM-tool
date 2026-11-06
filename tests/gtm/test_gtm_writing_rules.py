"""Writing rules: the checks on an agent's words, flags that never stop a send, the failures log, and the retry that's off until an admin turns it on."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from gtm.modules.outreach import actions, draft_check, drafter, writing_rules, writing_store
from gtm.modules.outreach.models import WritingCheckLogRecord
from gtm.modules.outreach.schemas import DraftEdit
from gtm.modules.outreach.writing_store import WritingRulesChange
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.errors import Forbidden
from tests.gtm.test_gtm_outreach import admin_actor, company_for, email_step, enrolled, now, person, rep_actor, sequence_with, set_slot, soon, written

RULES = writing_rules.Rules()


def rules_of(text: str, kind: str = "email") -> set[str]:
    return {item.rule for item in writing_rules.problems(text, kind, RULES)}  # type: ignore[arg-type]


def test_a_plain_message_breaks_nothing():
    assert rules_of("Hi Dana,\n\nSaw your team moved onto Salesforce in March. We cut implementation time on that migration.\n\nWorth a quick call?") == set()


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("Hi Dana,\n\nWe cut go-live time — fast.", writing_rules.EM_DASH),
        ("Hi Dana,\n\nWe leverage your data.", writing_rules.BANNED),
        ("Hi Dana,\n\nI hope this email finds you well. We cut go-live time.", writing_rules.STOCK_OPENER),
        ("Hi Dana,\n\nWe're not just faster, but also cheaper.", writing_rules.NOT_JUST),
        ("Hi Dana,\n\nWe save time, cut cost and reduce risk.", writing_rules.THREE_LIST),
    ],
)
def test_each_rule_is_found(text, rule):
    assert rule in rules_of(text)


def test_the_caps_are_per_kind_and_a_greeting_isnt_counted():
    twenty = " ".join(["word"] * 45)
    assert writing_rules.TOO_LONG in rules_of(twenty, "linkedin_connect")
    assert writing_rules.TOO_LONG not in rules_of(f"Hi Dana,\n\n{twenty}", "linkedin_message")
    assert writing_rules.TOO_LONG in rules_of(" ".join(["word"] * 120), "email")


def test_odd_stored_rules_fall_back_to_the_defaults():
    rules = writing_rules.rules_from({"phrases": "nope", "caps": {"email": -4, "bogus": 9}, "retry": "yes"})
    assert rules.phrases == writing_rules.DEFAULT_PHRASES and rules.caps == writing_rules.DEFAULT_CAPS and rules.retry is False


async def waiting_draft(db_session, rep):
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact)
    draft.needs_refresh = True
    await set_slot(db_session)
    return draft


async def run_of(db_session, draft):
    await drafter.plan(db_session, soon(), allowed=True)
    await db_session.refresh(draft)
    return await db_session.get(StudioRunRecord, draft.drafting_run_id)


async def answer(db_session, draft, body: str):
    run = await run_of(db_session, draft)
    await drafter.finish(db_session, run, status="succeeded", output={"drafts": [{"draft_id": str(draft.id), "subject": "Hi", "body": body}]}, error=None, now=soon())
    await db_session.flush()
    await db_session.refresh(draft)


async def test_a_broken_rule_is_logged_and_flagged_and_never_stops_the_send(db_session):
    rep = await rep_actor(db_session)
    draft = await waiting_draft(db_session, rep)
    await answer(db_session, draft, "Hi Dana,\n\nWe leverage your data — fast.\n\nBest,\nRep")
    assert draft.needs_refresh is False, "the retry is off unless an admin turns it on"
    flags = draft_check.writing_flags(draft)
    assert any("Buzzword" in flag for flag in flags) and any("dash" in flag for flag in flags)
    logged = (await db_session.execute(WritingCheckLogRecord.__table__.select())).all()
    assert {row.rule for row in logged} == {writing_rules.BANNED, writing_rules.EM_DASH} and {row.message_type for row in logged} == {"email"}
    view = await writing_store.view(db_session, rep, now())
    assert sum(row.count for row in view.counts) == 2
    # A flag is a heads-up: it can be approved as it is.
    await actions.approve(db_session, rep, draft.id, now())
    await db_session.refresh(draft)
    assert draft.status in {"approved", "scheduled"}


async def test_what_a_rep_edits_is_theirs_and_isnt_flagged(db_session):
    rep = await rep_actor(db_session)
    draft = await waiting_draft(db_session, rep)
    await answer(db_session, draft, "Hi Dana,\n\nWe leverage your data.\n\nBest,\nRep")
    assert draft_check.writing_flags(draft)
    await actions.edit(db_session, rep, draft.id, DraftEdit(subject="Hi", body="Hi Dana,\n\nWe leverage your data, and I like it.\n\nBest,\nRep"), now())
    await db_session.refresh(draft)
    assert draft_check.writing_flags(draft) == ()


async def test_only_an_admin_changes_the_rules(db_session):
    rep = await rep_actor(db_session)
    with pytest.raises(Forbidden):
        await writing_store.save(db_session, rep, WritingRulesChange(retry=True), now())
    admin = await admin_actor(db_session)
    view = await writing_store.save(db_session, admin, WritingRulesChange(phrases=["Synergy ", "synergy", "moreover"], caps={"email": 80}), now())
    assert view.phrases == ["synergy", "moreover"] and view.caps["email"] == 80 and view.caps["linkedin_message"] == 60 and view.retry is False


async def test_with_the_switch_on_it_rewrites_once_and_says_what_to_avoid(db_session):
    rep = await rep_actor(db_session)
    admin = await admin_actor(db_session)
    await writing_store.save(db_session, admin, WritingRulesChange(retry=True), now())
    draft = await waiting_draft(db_session, rep)
    await answer(db_session, draft, "Hi Dana,\n\nWe leverage your data.\n\nBest,\nRep")
    assert draft.needs_refresh is True and draft.inputs["avoid"] and draft.inputs[writing_store.RETRIED] is True

    run = await run_of(db_session, draft)
    data = json.loads((await drafter.build(db_session, run, soon()))["data"])
    assert data["items"][0]["avoid"] and "leverage" in data["items"][0]["writing_rules"]["banned_phrases"] and data["items"][0]["writing_rules"]["word_cap"] == 100

    await drafter.finish(db_session, run, status="succeeded", output={"drafts": [{"draft_id": str(draft.id), "subject": "Hi", "body": "Hi Dana,\n\nWe also leverage this.\n\nBest,\nRep"}]}, error=None, now=soon() + timedelta(minutes=1))
    await db_session.flush()
    await db_session.refresh(draft)
    assert draft.needs_refresh is False, "only one retry"
    assert draft_check.writing_flags(draft)
    assert any(row.retried for row in (await db_session.execute(WritingCheckLogRecord.__table__.select())).all())


# Partnerships: its own caps and tone


def test_partnerships_has_its_own_caps_and_the_shared_ones_stay_for_sales():
    rules = writing_rules.rules_from({"caps": {"email": 100}, "partner_caps": {"email": 150, "linkedin_message": 90}})
    text = " ".join(["word"] * 120)
    assert writing_rules.TOO_LONG in {p.rule for p in writing_rules.problems(text, "email", rules)}
    assert writing_rules.TOO_LONG not in {p.rule for p in writing_rules.problems(text, "email", rules, "partner")}
    assert writing_rules.caps_for(rules, "partner")["linkedin_message"] == 90 and writing_rules.caps_for(rules, "sales")["linkedin_message"] == 60


async def test_only_an_admin_sets_partnerships_caps_and_tone_and_the_agent_hears_them_for_partner_items(db_session):
    admin = await admin_actor(db_session)
    view = await writing_store.save(db_session, admin, WritingRulesChange(partner_caps={"email": 140}, partner_tone="  Be a peer.  "), now())
    assert view.partner_caps["email"] == 140 and view.caps["email"] == 100 and view.partner_tone == "Be a peer." and view.default_partner_tone
    rules = await writing_store.load(db_session)
    sales, partner = writing_store.for_agent(rules, "email", "sales"), writing_store.for_agent(rules, "email", "partner")
    assert sales["word_cap"] == 100 and "tone" not in sales and "Be a peer." not in sales["plain_rules"]
    assert partner["word_cap"] == 140 and partner["tone"] == "Be a peer." and "Be a peer." in partner["plain_rules"] and "em dashes" in partner["plain_rules"]
    reset = await writing_store.save(db_session, admin, WritingRulesChange(partner_tone=""), now())
    assert reset.partner_tone == "Be a peer.", "an empty tone is no change"
