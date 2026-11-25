"""FAQs: what an admin approves, what an agent is given, suggestions found without credits and cleaned of anything naming a person, and errors that never stop a draft, a reply or the tick."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from app.models.activity import Activity
from gtm.modules.faq import service, suggest, words
from gtm.modules.faq.models import FaqRecord, FaqSuggestionRecord
from gtm.modules.faq.service import FaqAsk, FaqIn, FaqMerge
from gtm.modules.mailboxes.privacy import UnsyncedMailboxesRecord
from gtm.modules.outreach import drafter, tick
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.errors import Forbidden, Unprocessable
from tests.gtm.test_gtm_outreach import admin_actor, company_for, email_step, enrolled, now, person, rep_actor, sequence_with, set_slot, soon, written

ASK = "Does Beacon support single sign on for our team?"
ANSWER = "Yes, Beacon supports single sign on with the major identity providers, set up during onboarding with your admin."


def faq(question: str = ASK, answer: str = "Yes, it supports single sign on.", **fields) -> FaqIn:
    return FaqIn(question=question, answer=answer, **fields)


# ---- words ----
@pytest.mark.parametrize("bad", ["Write to dana@acme.com about it", "See https://acme.com/pricing please", "Call me on 415 555 0100", "It costs $5,000 a year", "We saved 40% last year", "They have 1200 seats"])
def test_anything_naming_a_person_or_a_figure_is_unclean(bad):
    assert not words.is_clean(bad, (), strict=False)


def test_the_identity_words_and_unsure_capitals_are_refused():
    identity = words.identity_words("Dana", "Lee", "Acme Corp", "Ada Rep")
    assert not words.is_clean("Does Acme need a security review?", identity, strict=True)
    assert not words.is_clean("Does Beacon work with Salesforce Hyperforce?", (), strict=True), "an unknown capitalised word might be a name: unsure means no"
    assert words.is_clean("Does Beacon support single sign on?", identity, strict=True)


def test_only_real_questions_are_found_and_replies_lose_greetings():
    assert words.questions_in("Hi there,\n\nThanks for this. Does Beacon support single sign on? We start Monday.\n\n> Does the old thread count?") == ["Does Beacon support single sign on?"]
    assert words.answer_of("Hi Dana,\n\nYes, it does support single sign on.\n\nBest,\nAda") == "Yes, it does support single sign on."


def test_money_legal_security_and_promises_need_a_second_look():
    assert words.review_reasons("Pricing is per seat and we guarantee uptime, and we are SOC 2 certified.") == ["price", "security", "commitment"]
    assert words.review_reasons("It supports single sign on.") == []


def test_matches_share_words_and_ids_go_with_them():
    picked = words.pick([("1", ASK, "Yes.", "security"), ("2", "How long does onboarding take?", "Six weeks.", None)], "Quick question: does Beacon support single sign on?")
    assert [item["id"] for item in picked] == ["1"] and words.pick([("1", ASK, "Yes.", None)], "How are you?") == []


# ---- service ----
async def test_only_an_admin_edits_and_a_risky_answer_needs_the_tick(db_session):
    rep, admin = await rep_actor(db_session), await admin_actor(db_session)
    with pytest.raises(Forbidden):
        await service.add(db_session, rep, faq(), now())
    with pytest.raises(Unprocessable):
        await service.add(db_session, admin, faq(answer="We guarantee a discount on the price."), now())
    page = await service.add(db_session, admin, faq(answer="We guarantee a discount on the price.", reviewed=True, product_area="pricing", motion="expansion", persona="cfo", workspace="both"), now())
    assert page.faqs[0].persona == "cfo" and page.faqs[0].workspace == "both" and page.faqs[0].approved_by == "Ada Rep" and page.faqs[0].use_count == 0


async def test_a_partnerships_draft_draws_only_on_partner_or_both(db_session):
    admin = await admin_actor(db_session)
    for where in ("sales", "partner", "both"):
        await service.add(db_session, admin, faq(question=f"Does Beacon support single sign on {where}?", workspace=where), now())
    sales = {item["question"] for item in await service.for_generation(db_session, "sales", ASK)}
    partner = {item["question"] for item in await service.for_generation(db_session, "partner", ASK)}
    assert {q.split()[-1] for q in sales} == {"sales?", "both?"} and {q.split()[-1] for q in partner} == {"partner?", "both?"}


async def test_the_agent_reporting_what_it_used_is_counted_and_a_gap_is_kept(db_session):
    admin = await admin_actor(db_session)
    page = await service.add(db_session, admin, faq(), now())
    notes = await service.notes_from(db_session, {"faq_used": [str(page.faqs[0].id), str(uuid.uuid4())], "faq_gap": ["Does it work offline?", "", 5]})
    assert notes["faq_used"][0]["question"] == ASK and len(notes["faq_used"]) == 1 and notes["faq_gap"] == ["Does it work offline?"]
    assert (await service.page(db_session, admin)).faqs[0].use_count == 1
    assert await service.notes_from(db_session, {"faq_used": ["not-an-id"]}) == {}, "an odd answer from the agent is ignored, never an error"


async def seed_suggestion(db_session, **fields):
    row = FaqSuggestionRecord(id=uuid.uuid4(), question=ASK, rep_answer=ANSWER, answers=[ANSWER], review_for=[], question_key=words.key_of(ASK), asked_count=2, status="pending", workspace="sales", **{"created_at": now(), **fields})
    db_session.add(row)
    await db_session.flush()
    return row


async def test_accept_merge_and_reject_never_again(db_session):
    admin = await admin_actor(db_session)
    row = await seed_suggestion(db_session)
    accepted = await service.accept(db_session, admin, row.id, faq(answer=ANSWER), now())
    assert accepted.faqs and not accepted.suggestions and await db_session.get(FaqSuggestionRecord, row.id) is None

    other = await seed_suggestion(db_session)
    merged = await service.merge(db_session, admin, other.id, FaqMerge(faq_id=accepted.faqs[0].id, answer="Yes, and setup is part of onboarding."), now())
    assert merged.faqs[0].answer.endswith("onboarding.") and not merged.suggestions

    third = await seed_suggestion(db_session)
    await service.dismiss(db_session, admin, third.id, now())
    kept = await db_session.get(FaqSuggestionRecord, third.id)
    assert kept.status == "dismissed" and kept.rep_answer == ANSWER and kept.question == ASK and kept.question_key  # ignored, not wiped: it stays on the Ignored tab (25 Nov 2026)


async def test_a_risky_suggestion_cant_be_accepted_without_the_tick(db_session):
    admin = await admin_actor(db_session)
    row = await seed_suggestion(db_session, )
    row.review_for = ["price"]
    with pytest.raises(Unprocessable):
        await service.accept(db_session, admin, row.id, faq(answer="Pricing is per seat."), now())
    assert (await service.accept(db_session, admin, row.id, faq(answer="Pricing is per seat.", reviewed=True), now())).faqs


async def test_a_rep_can_send_a_clean_question_to_suggestions_once(db_session):
    rep = await rep_actor(db_session)
    await service.ask(db_session, rep, FaqAsk(question="Does Beacon work offline?"), now())
    await service.ask(db_session, rep, FaqAsk(question="Does Beacon work offline?"), now())
    assert len((await db_session.scalars(select(FaqSuggestionRecord))).all()) == 1
    with pytest.raises(Unprocessable):
        await service.ask(db_session, rep, FaqAsk(question="Does Acme Corp pay $5,000?"), now())


# ---- suggestions found without credits ----
async def reply_thread(db_session, rep, *, question: str, answer: str, thread: str, first: str):
    company = await company_for(db_session, rep, "Globex")
    contact = await person(db_session, rep, company, first)
    meta = {"synced_by_user_id": str(rep.user_id), "gmail_thread_id": thread}
    asked = now() - timedelta(days=2)
    db_session.add(Activity(id=uuid.uuid4(), type="email", medium="email", contact_id=contact, content=f"Hi,\n\n{question}", created_by_id=None, created_at=asked, event_metadata={**meta, "event_type": "reply_received"}))
    db_session.add(Activity(id=uuid.uuid4(), type="email", medium="email", contact_id=contact, content=f"Hi {first},\n\n{answer}\n\nBest,\nAda", created_by_id=rep.user_id, created_at=asked + timedelta(hours=2), event_metadata=meta))
    await db_session.flush()


async def two_threads(db_session, rep, answer: str = ANSWER):
    await reply_thread(db_session, rep, question=ASK, answer=answer, thread="t1", first="Dana")
    await reply_thread(db_session, rep, question="Does Beacon support single sign on for our people?", answer=answer + " It takes a day.", thread="t2", first="Omar")


async def test_a_question_asked_twice_and_answered_becomes_one_suggestion_with_both_answers(db_session):
    rep = await rep_actor(db_session)
    await two_threads(db_session, rep)
    assert await suggest.run(db_session, now()) == 1
    row = (await db_session.scalars(select(FaqSuggestionRecord))).one()
    assert row.asked_count == 2 and len(row.answers) == 2 and row.status == "pending" and row.source_activity_id is not None
    assert await suggest.run(db_session, now()) == 0, "once a day"


async def test_an_unsynced_mailbox_is_never_read(db_session):
    rep = await rep_actor(db_session)
    await two_threads(db_session, rep)
    row = await db_session.get(UnsyncedMailboxesRecord, 1)
    if row is None:
        db_session.add(UnsyncedMailboxesRecord(id=1, user_ids=[str(rep.user_id)]))
    else:
        row.user_ids = [str(rep.user_id)]
    await db_session.flush()
    assert await suggest.run(db_session, now()) == 0 and (await db_session.scalars(select(FaqSuggestionRecord))).all() == []


@pytest.mark.parametrize("answer", ["Yes, ask Dana at dana@globex.com and she will confirm.", "Yes, Globex can have it for $5,000 a year.", "Yes, and Omar can confirm with Globex tomorrow."])
async def test_an_answer_that_names_a_person_or_a_figure_is_dropped(db_session, answer):
    rep = await rep_actor(db_session)
    await two_threads(db_session, rep, answer=answer)
    assert await suggest.run(db_session, now()) == 0 and (await db_session.scalars(select(FaqSuggestionRecord))).all() == []


async def test_a_question_already_in_the_approved_list_is_not_suggested_again(db_session):
    rep, admin = await rep_actor(db_session), await admin_actor(db_session)
    await service.add(db_session, admin, faq(), now())
    await two_threads(db_session, rep)
    assert await suggest.run(db_session, now()) == 0


# ---- errors never stop anything ----
async def test_an_error_in_the_daily_step_leaves_the_rest_of_the_tick_alone(db_session, monkeypatch):
    async def boom(*_args):
        raise RuntimeError("faq broke")

    monkeypatch.setattr(suggest, "_suggest", boom)
    result = await tick.run(db_session, now(), allowed=True)
    assert result["faq_suggestions"] == 0 and {"campaigns_released", "draft_runs_planned", "linkedin_returned", "rep_rules_proposed"} <= set(result)


async def waiting_run(db_session, rep):
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step(ai_instructions="Ask whether they need Beacon single sign on support for the team")])
    await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact)
    draft.needs_refresh = True
    await set_slot(db_session)
    await drafter.plan(db_session, soon(), allowed=True)
    await db_session.refresh(draft)
    return draft, await db_session.get(StudioRunRecord, draft.drafting_run_id)


async def test_a_work_item_carries_matching_faqs_and_a_faq_error_never_stops_the_draft(db_session, monkeypatch):
    rep, admin = await rep_actor(db_session), await admin_actor(db_session)
    await service.add(db_session, admin, faq(), now())
    draft, run = await waiting_run(db_session, rep)
    data = json.loads((await drafter.build(db_session, run, soon()))["data"])
    item = data["items"][0]
    assert [f["question"] for f in item["faqs"]] == [ASK] and "faq_gap" in item["faq_rule"]

    def boom(*_args, **_kw):
        raise RuntimeError("faq broke")

    monkeypatch.setattr(words, "pick", boom)
    again = json.loads((await drafter.build(db_session, run, soon()))["data"])
    assert again["items"][0]["faqs"] == []


async def test_what_the_agent_used_is_kept_on_the_draft_for_the_card(db_session):
    rep, admin = await rep_actor(db_session), await admin_actor(db_session)
    page = await service.add(db_session, admin, faq(), now())
    draft, run = await waiting_run(db_session, rep)
    await drafter.finish(db_session, run, status="succeeded", output={"drafts": [{"draft_id": str(draft.id), "subject": "Hi", "body": "Hi Dana,\n\nYes, we support single sign on.\n\nBest,\nAda", "faq_used": [str(page.faqs[0].id)], "faq_gap": ["Does it work offline?"]}]}, error=None, now=soon())
    await db_session.flush()
    await db_session.refresh(draft)
    assert draft.inputs["faq_used"][0]["question"] == ASK and draft.inputs["faq_gap"] == ["Does it work offline?"]


async def test_a_suggestion_goes_with_the_reply_it_came_from(db_session):
    rep = await rep_actor(db_session)
    await two_threads(db_session, rep)
    await suggest.run(db_session, now())
    row = (await db_session.scalars(select(FaqSuggestionRecord))).one()
    await db_session.execute(text("DELETE FROM activities WHERE id = :id"), {"id": row.source_activity_id})
    assert (await db_session.scalars(select(FaqSuggestionRecord))).all() == []
    assert (await db_session.scalars(select(FaqRecord))).all() == []
