"""Zippy adds FAQ suggestions: cleaned of anything naming a person, joined with what is there, previewed in bulk, audited, and never approved."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.services import zippy_tools
from gtm.modules.faq import service, zippy
from gtm.modules.faq.models import FaqRecord, FaqSuggestionRecord
from gtm.platform import workspace
from gtm.platform.errors import Forbidden
from tests.gtm.test_gtm_faq import ANSWER, faq
from tests.gtm.test_gtm_outreach import admin_actor, now, rep_actor

Q = "Does Beacon support single sign on for our team?"


def item(question: str = Q, answer: str | None = ANSWER, **fields) -> dict:
    return {"question": question, "answer": answer, "topic": "security", **fields}


async def rows(session) -> list[FaqSuggestionRecord]:
    return list((await session.scalars(select(FaqSuggestionRecord))).all())


# ---- cleaning ----
def test_named_people_and_companies_are_taken_out_and_the_rest_is_kept():
    cleaned, why = zippy.clean(item("Does Dana Lee's team get single sign on with Beacon?", "Yes, Acme gets single sign on with Beacon, set up during onboarding.", names_to_remove=["Dana Lee", "Acme"]))
    assert why is None and "Dana" not in cleaned["question"] and "Acme" not in cleaned["answer"]


@pytest.mark.parametrize("bad", ["Write to dana@acme.com about single sign on", "See https://acme.com/sso for single sign on", "It costs $5,000 a year for single sign on", "They saved 40% using single sign on", "Call 415 555 0100 about single sign on"])
def test_an_address_link_phone_or_figure_leaves_the_item_out_whole(bad):
    assert zippy.clean(item(answer=bad))[0] is None
    assert zippy.clean(item(question=bad + "?"))[0] is None


def test_an_unsure_capital_in_a_question_leaves_it_out_and_says_why():
    cleaned, why = zippy.clean(item("Does Beacon work with Salesforce Hyperforce?"))
    assert cleaned is None and "reword" in why


def test_no_answer_becomes_needs_answer_not_an_invented_one():
    assert zippy.clean(item(answer=None))[0]["answer"] is None
    assert zippy.clean(item(answer="TBD"))[0]["answer"] is None
    assert zippy.clean(item("Not a question about single sign on"))[0] is None


# ---- writing ----
async def test_it_adds_only_suggestions_with_who_asked_and_never_an_approved_faq(db_session):
    rep = await rep_actor(db_session)
    result = await zippy.add(db_session, rep.user_id, [item(), item("Can Beacon read our shared drive files?", None)], now(), confirmed=False)
    assert len(result["added"]) == 2 and result["needs_answer"] == 1
    saved = await rows(db_session)
    assert {r.added_by for r in saved} == {rep.user_id} and {r.added_via for r in saved} == {"zippy"} and all(r.status == "pending" for r in saved)
    assert not (await db_session.scalars(select(FaqRecord))).all()
    assert "NEEDS ANSWER" in zippy.report(result)


async def test_near_duplicates_join_and_an_approved_or_rejected_question_is_not_added_again(db_session):
    rep, admin = await rep_actor(db_session), await admin_actor(db_session)
    await zippy.add(db_session, rep.user_id, [item()], now(), confirmed=False)
    again = await zippy.add(db_session, rep.user_id, [item("Does Beacon support single sign on for the team?", "Yes, with the main identity providers, set up during onboarding.")], now(), confirmed=False)
    waiting = await rows(db_session)
    assert not again["added"] and again["merged"] and len(waiting) == 1 and waiting[0].asked_count == 2 and len(waiting[0].answers) == 2
    await service.accept(db_session, admin, waiting[0].id, faq(answer=ANSWER), now())
    approved = await zippy.add(db_session, rep.user_id, [item()], now(), confirmed=False)
    assert approved["skipped"][0]["why"] == "already an approved FAQ"
    other = await zippy.add(db_session, rep.user_id, [item("Can Beacon read our shared drive files?")], now(), confirmed=False)
    await service.dismiss(db_session, admin, (await rows(db_session))[-1].id, now())
    assert other["added"] and (await zippy.add(db_session, rep.user_id, [item("Can Beacon read our shared drive files?")], now(), confirmed=False))["skipped"][0]["why"] == "an admin rejected this before"


async def test_two_the_same_in_one_batch_are_one_row(db_session):
    rep = await rep_actor(db_session)
    result = await zippy.add(db_session, rep.user_id, [item(), item("Does Beacon support single sign on for the team?")], now(), confirmed=False)
    assert len(result["added"]) == 1 and len(await rows(db_session)) == 1


async def test_more_than_ten_are_only_previewed_until_confirmed(db_session):
    rep = await rep_actor(db_session)
    many = [item(q) for q in (
        "How long does onboarding usually take for a new team?", "Can admins export every record as a spreadsheet?", "Which calendars can reps connect to the CRM?",
        "What happens to open tasks when a rep leaves?", "Does the mobile view show the review queue?", "Who can change the writing rules for emails?",
        "How are duplicate accounts found and merged?", "Where do call recordings get stored after upload?", "Can campaigns pause themselves over a holiday?",
        "Which languages can the drafts be written in?", "How do reps see what changed in a release?")]
    preview = await zippy.add(db_session, rep.user_id, many, now(), confirmed=False)
    assert preview["previewed"] and len(preview["would_add"]) == 11 and not await rows(db_session)
    assert "PREVIEW ONLY" in zippy.report(preview)
    done = await zippy.add(db_session, rep.user_id, many, now(), confirmed=True)
    assert len(done["added"]) == 11 and len(await rows(db_session)) == 11


async def test_ten_or_fewer_are_added_straight_away(db_session):
    rep = await rep_actor(db_session)
    assert (await zippy.add(db_session, rep.user_id, [item()], now(), confirmed=False))["added"]


async def test_the_suggestion_follows_the_workspace_it_was_asked_in(db_session):
    rep = await rep_actor(db_session)
    workspace.scope(db_session, "partner")
    await zippy.add(db_session, rep.user_id, [item()], now(), confirmed=False)
    assert (await rows(db_session))[0].workspace == "partner"


# ---- the admin's view, and no way to approve ----
async def test_an_admin_sees_who_asked_and_needs_answer_and_a_rep_cannot_approve(db_session):
    rep, admin = await rep_actor(db_session), await admin_actor(db_session)
    await zippy.add(db_session, rep.user_id, [item("Can Beacon read our shared drive files?", None)], now(), confirmed=False)
    suggestion = (await service.page(db_session, admin)).suggestions[0]
    assert suggestion.added_via == "zippy" and suggestion.added_by and suggestion.needs_answer
    with pytest.raises(Forbidden):
        await service.accept(db_session, rep, suggestion.id, faq(question="Can Beacon read our shared drive files?", answer=ANSWER), now())


def test_the_tool_has_no_approve_path():
    assert "add_faq_suggestions" in {tool["name"] for tool in zippy_tools.TOOL_DEFINITIONS}
    assert not [tool["name"] for tool in zippy_tools.TOOL_DEFINITIONS if "faq" in tool["name"] and tool["name"] != "add_faq_suggestions"]
    source = open(zippy.__file__).read()
    assert "FaqRecord(" not in source and "status=\"approved\"" not in source


async def test_the_zippy_tool_writes_and_reports(db_session):
    rep = await rep_actor(db_session)
    outcome = await zippy_tools.execute_tool("add_faq_suggestions", {"items": [item()]}, session=db_session, user_id=rep.user_id)
    assert not outcome.is_error and "Added 1" in outcome.result_text and len(await rows(db_session)) == 1
    nobody = await zippy_tools.execute_tool("add_faq_suggestions", {"items": [item()]}, session=db_session, user_id=None)
    assert nobody.is_error
    empty = await zippy_tools.execute_tool("add_faq_suggestions", {"items": []}, session=db_session, user_id=rep.user_id)
    assert empty.is_error and uuid.uuid4()
