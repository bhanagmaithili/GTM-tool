"""Sales Library > My templates (Rakesh, 12 Nov): Default and Personalized. A rep's own wording for a kind of message is followed by the
writer only while they have Personalized on for it; otherwise the team's default goes alone, exactly as before."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from gtm.modules.dealcycle import payload
from gtm.modules.outreach import drafter
from gtm.modules.prompts.deal_catalog import DEAL_PROMPTS
from gtm.modules.prompts.vocabulary import EMAIL_REPLY
from gtm.modules.sales_library import my_templates
from gtm.modules.sales_library.models import RepTemplateRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from tests.gtm.test_gtm_deal_cycle import NOW, fake_run, scene
from tests.gtm.test_gtm_outreach import rep_actor, soon
from tests.gtm.test_gtm_writing_rules import run_of, waiting_draft

MINE = "Hi {first name},\nThanks for the time today. Three things I heard, then one next step. Keep it under 90 words."


async def test_the_page_lists_each_kind_with_the_default_and_nothing_personalized_to_start_with(db_session):
    ae, _, _, _ = await scene(db_session)
    page = await my_templates.page(db_session, ae)
    kinds = {row.kind: row for row in page.templates}
    assert {"deal.intro_email", "deal.mom", "deal.no_show", "deal.reply", EMAIL_REPLY} <= set(kinds)
    assert "deal.brief" not in kinds and "deal.roi_model" not in kinds  # documents and internal notes aren't a person's emails
    # The reply to their email has no written default of its own: the assistant answers from the conversation.
    assert all((row.default_text or row.kind == "deal.reply") and not row.text and not row.personalized for row in page.templates)
    assert kinds[EMAIL_REPLY].title == "Reply in a campaign (email or LinkedIn)" and kinds["deal.reply"].title == "Reply to their email"


async def test_every_deal_kind_a_person_sends_is_listed_under_its_stage_in_the_order_of_a_deal(db_session):
    ae, _, _, _ = await scene(db_session)
    page = await my_templates.page(db_session, ae)
    by_group: dict[str, list[str]] = {}
    for row in page.templates:
        by_group.setdefault(row.group, []).append(row.kind)
    assert list(by_group) == list(my_templates.GROUPS)
    assert by_group[my_templates.AFTER] == ["deal.mom", "deal.reminder_prospect"] and "MOM" in next(row.title for row in page.templates if row.kind == "deal.mom")
    assert by_group[my_templates.DOCUMENTS] == ["deal.custom_onepager", "deal.tech_answers", "deal.roi_prefill", "deal.before_after", "deal.pilot_proposal"]
    assert by_group[my_templates.REPLIES] == ["deal.reply"] and by_group[my_templates.CAMPAIGN] == [EMAIL_REPLY]
    # Nothing a person emails is left off: a new email prompt in the catalog has to be given its place here.
    assert {key for key, info in DEAL_PROMPTS.items() if info.channel == "email" and key.startswith("deal.")} <= set(my_templates.kinds())
    # And nothing is listed that no writer is behind.
    assert all(kind in DEAL_PROMPTS or kind in ("deal.reply", EMAIL_REPLY) for kind in my_templates.kinds())


async def test_a_document_the_ae_sends_follows_their_wording_too(db_session):
    ae, _, _, deal = await scene(db_session, stage="demo_done")
    run = await fake_run(db_session, deal, needed=["deal.pilot_proposal"])
    await my_templates.save(db_session, ae, "deal.pilot_proposal", my_templates.TemplateChange(text="Scope, success measures, timeline, price. One page.", personalized=True), NOW)
    text = json.loads((await payload.build(db_session, run, NOW))["data"])["prompts"]["deal.pilot_proposal"]["text"]
    assert text.endswith(f"{my_templates.LEAD}\nScope, success measures, timeline, price. One page.")


async def test_a_rep_saves_their_own_wording_and_only_their_own(db_session):
    ae, sdr, _, _ = await scene(db_session)
    with pytest.raises(Unprocessable, match="Write your own wording first"):
        await my_templates.save(db_session, ae, "deal.mom", my_templates.TemplateChange(text="  ", personalized=True), NOW)
    with pytest.raises(NotFound):
        await my_templates.save(db_session, ae, "deal.brief", my_templates.TemplateChange(text=MINE, personalized=True), NOW)
    viewing = Actor(user_id=ae.user_id, email=ae.email, name=ae.name, role=ae.role, impersonated_by=sdr.user_id)
    with pytest.raises(Conflict):
        await my_templates.save(db_session, viewing, "deal.mom", my_templates.TemplateChange(text=MINE, personalized=True), NOW)
    page = await my_templates.save(db_session, ae, "deal.mom", my_templates.TemplateChange(text=MINE, personalized=True), NOW)
    mom = next(row for row in page.templates if row.kind == "deal.mom")
    assert mom.text == MINE and mom.personalized
    assert not any(row.text for row in (await my_templates.page(db_session, sdr)).templates)
    # Switched off, the wording is kept and one row is all there is.
    await my_templates.save(db_session, ae, "deal.mom", my_templates.TemplateChange(text=MINE, personalized=False), NOW)
    rows = (await db_session.scalars(select(RepTemplateRecord).where(RepTemplateRecord.user_id == ae.user_id))).all()
    assert [(row.kind, row.text, row.personalized) for row in rows] == [("deal.mom", MINE, False)]


async def test_a_deal_run_adds_the_senders_wording_only_while_personalized_is_on(db_session):
    ae, sdr, _, deal = await scene(db_session, stage="demo_done")
    run = await fake_run(db_session, deal, needed=["deal.mom", "deal.intro_email"])
    before = json.loads((await payload.build(db_session, run, NOW))["data"])["prompts"]
    assert my_templates.LEAD not in before["deal.mom"]["text"]

    await my_templates.save(db_session, ae, "deal.mom", my_templates.TemplateChange(text=MINE, personalized=True), NOW)
    await my_templates.save(db_session, ae, "deal.intro_email", my_templates.TemplateChange(text="My intro, never used: the SDR sends this one.", personalized=True), NOW)
    after = json.loads((await payload.build(db_session, run, NOW))["data"])["prompts"]
    # The AE sends the minutes: the default, then their wording. The SDR sends the intro, so the AE's wording for it is not theirs to use.
    assert after["deal.mom"]["text"] == f"{before['deal.mom']['text']}\n\n{my_templates.LEAD}\n{MINE}" and after["deal.mom"]["sender"]["id"] == str(ae.user_id)
    assert after["deal.intro_email"] == before["deal.intro_email"] and after["deal.intro_email"]["sender"]["id"] == str(sdr.user_id)

    await my_templates.save(db_session, ae, "deal.mom", my_templates.TemplateChange(text=MINE, personalized=False), NOW)
    assert json.loads((await payload.build(db_session, run, NOW))["data"])["prompts"] == before


def test_with_no_wording_the_default_goes_alone():
    assert my_templates.with_own("The default.", None) == "The default." and my_templates.with_own("The default.", "") == "The default."


async def test_a_campaign_reply_rewrite_follows_the_reps_wording_and_a_campaign_email_never_does(db_session):
    rep = await rep_actor(db_session)
    await my_templates.save(db_session, rep, EMAIL_REPLY, my_templates.TemplateChange(text=MINE, personalized=True), NOW)
    draft = await waiting_draft(db_session, rep)
    run = await run_of(db_session, draft)
    email = json.loads((await drafter.build(db_session, run, soon()))["data"])["items"][0]
    assert email["channel"] == "email" and my_templates.LEAD not in email["team_prompt"]  # a campaign step is written from the campaign, which the rep can own
    draft.channel = "reply_email"
    await db_session.flush()
    reply = json.loads((await drafter.build(db_session, run, soon()))["data"])["items"][0]
    assert reply["prompt_key"] == EMAIL_REPLY and reply["team_prompt"].endswith(f"{my_templates.LEAD}\n{MINE}")
