"""How a deal cycle draft reads and where it goes from: tidied as it's written and read, a rep's own words only ever offered the fix, and always the deal person's own mailbox."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from gtm.modules.dealcycle import drafts, intake, views
from gtm.modules.dealcycle.vocabulary import DRAFT
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import insert_row, make_prospect
from tests.gtm.test_gtm_deal_cycle import NOW, scene

BLOCK = "We spoke about how the team runs implementations and where the delay sits, since most of it comes from configuration work that repeats on every project. Beacon takes that repeatable work off the consultants so they can spend their time with the customer instead. Teams usually see the difference in the first few projects they run this way. Would it be worth a short call next week?"


def item(body: str = BLOCK) -> dict:
    return {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Thanks for today", "body": body}


async def own_gmail(session, actor, address: str, *, connected_at: datetime = NOW) -> None:
    await insert_row(session, "user_email_connections", user_id=actor.user_id, email_address=address, token_data='{"token": "t"}', is_active=True, connected_at=connected_at, updated_at=connected_at)
    await session.flush()


async def card_of(session, actor):
    return (await views.page(session, actor, rep_id=None, now=NOW)).cards[0]


async def test_a_draft_in_one_block_is_written_with_paragraphs_and_a_greeting(db_session):
    ae, _, company, deal = await scene(db_session, with_sdr=False)
    await make_prospect(db_session, company, first_name="Dana", email="dana@acme.example")
    draft = await intake.save_draft(db_session, None, deal, item(), NOW)
    assert draft.status == DRAFT and draft.body.startswith("Hi Dana,\n\nWe spoke about") and draft.body.endswith("Best,\nAda")
    assert "\n\nWould it be worth a short call next week?\n\n" in draft.body


async def test_a_card_says_it_goes_from_their_own_gmail_and_says_so_when_there_isnt_one(db_session):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    await intake.save_draft(db_session, None, deal, item("Hi Dana,\n\nThanks for today.\n\nBest,\nAda"), NOW)
    card = await card_of(db_session, ae)
    assert card.sending_from.kind == "own" and card.sending_from.email is None and "isn't connected" in card.sending_from.note
    await own_gmail(db_session, ae, "second@beacon.li", connected_at=NOW)
    await own_gmail(db_session, ae, "main@beacon.li", connected_at=NOW - timedelta(days=30))
    card = await card_of(db_session, ae)
    assert card.sending_from.kind == "own" and card.sending_from.email == "main@beacon.li" and card.sending_from.note is None


async def test_a_stored_draft_reads_tidied_and_takes_that_at_approve_without_a_write_before(db_session):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    draft = await intake.save_draft(db_session, None, deal, item("Hi Dana,\n\nThanks for today.\n\nBest,\nAda"), NOW)
    draft.body = draft.generated_body = BLOCK
    await db_session.flush()
    card = await card_of(db_session, ae)
    assert "\n\n" in card.body and draft.body == BLOCK and card.message_check.stops == [] and card.message_check.fixed_text is None
    await drafts.approve(db_session, ae, draft.id, NOW)
    assert draft.body.startswith("We spoke about") and "\n\n" in draft.body


async def test_saving_what_the_card_showed_isnt_a_rep_changing_it(db_session):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    draft = await intake.save_draft(db_session, None, deal, item("Hi Dana,\n\nThanks for today.\n\nBest,\nAda"), NOW)
    draft.body = BLOCK
    await db_session.flush()
    shown = (await card_of(db_session, ae)).body
    await drafts.edit(db_session, ae, draft.id, drafts.CycleDraftEdit(body=shown), NOW)
    assert draft.edited is False


@pytest.mark.parametrize(("typed", "says"), [(BLOCK, "one long block"), ("Hi Dana,\n\nSee you on {{date}}.\n\nBest,\nAda", "placeholder")])
async def test_a_reps_own_words_stop_at_approve_and_arent_changed_for_them(db_session, typed, says):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    draft = await intake.save_draft(db_session, None, deal, item("Hi Dana,\n\nThanks for today.\n\nBest,\nAda"), NOW)
    await drafts.edit(db_session, ae, draft.id, drafts.CycleDraftEdit(body=typed), NOW)
    assert draft.edited is True
    with pytest.raises(Unprocessable, match=says):
        await drafts.approve(db_session, ae, draft.id, NOW)
    assert draft.body == typed and draft.status == DRAFT
    card = await card_of(db_session, ae)
    assert card.body == typed and says in card.message_check.stops[0]


async def test_bold_and_links_in_a_deal_draft_arent_stray_markup_because_they_go_as_formatting(db_session):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    await intake.save_draft(db_session, None, deal, item("Hi Dana,\n\nThe **pilot** outline is [here](https://beacon.li/pilot).\n\nBest,\nAda"), NOW)
    card = await card_of(db_session, ae)
    assert not any("markdown" in flag for flag in card.message_check.flags)


async def test_a_waiting_intro_email_reads_in_its_shape_and_takes_it_at_approve_with_nothing_written_before(db_session):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    stored = "Hi Dana,\n\n1) Length: a) under 2 months b) 2-4\n2) Phase: a) testing b) data\n\nBest,\nAda"
    draft = await intake.save_draft(db_session, None, deal, {**item("Hi Dana,\n\nThanks.\n\nBest,\nAda"), "prompt_key": "deal.intro_email"}, NOW)
    draft.body = draft.generated_body = stored
    await db_session.flush()
    card = await card_of(db_session, ae)
    assert "**1)** Length\n**a)** under 2 months **b)** 2-4\n\n**2)** Phase" in card.body and draft.body == stored
    await drafts.approve(db_session, ae, draft.id, NOW)
    assert "**1)** Length" in draft.body


async def test_a_new_intro_email_is_written_with_its_bold_but_another_draft_isnt_touched(db_session):
    _, _, _, deal = await scene(db_session, with_sdr=False)
    numbered = "Hi Dana,\n\n1) Length: a) under 2 months b) 2-4\n\nBest,\nAda"
    intro = await intake.save_draft(db_session, None, deal, {**item(numbered), "prompt_key": "deal.intro_email"}, NOW)
    assert "**1)** Length" in intro.body
    other = await intake.save_draft(db_session, None, deal, item(numbered), NOW)
    assert "**" not in other.body

