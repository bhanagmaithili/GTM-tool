"""A waiting deal cycle draft goes from whoever sends it now (3 Nov 2026): Leadoo's intro was written for Dyuthith, the SDR then,
and still offered to go from his mailbox after Sandeep became the deal's SDR as well as its AE."""
from __future__ import annotations

import uuid

import pytest

from gtm.modules.dealcycle import drafts, repoint, views
from gtm.modules.dealcycle.models import DealDraftRecord
from gtm.modules.dealcycle.vocabulary import APPROVED, DRAFT
from gtm.modules.deals import owners
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import add_activity
from tests.gtm.test_gtm_deal_cycle import NOW, person, scene


async def _intro(session, deal, sender, *, edited=False, thread="old-thread") -> DealDraftRecord:
    row = DealDraftRecord(
        id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.intro_email", channel="email", sender_id=sender, to_emails=["dana@acme.example"], cc_emails=[], subject="Tuesday",
        body="Hi Dana,\n\nSee you Tuesday.\n\nBest,\nSam", status=DRAFT, attachments=[], ae_checklist=[], flags=[], edited=edited, thread_id=thread, in_reply_to="<old@mail>", created_at=NOW, updated_at=NOW,
    )  # fmt: skip
    session.add(row)
    await session.commit()
    return row


def _card(page, row):
    return next(card for card in page.cards if card.id == row.id)


async def test_when_the_sdr_changes_the_draft_shows_and_goes_from_the_new_one(db_session):
    ae, sam, _, deal = await scene(db_session)
    row = await _intro(db_session, deal, sam.user_id)
    yan = await person(db_session, "sdr", "Yan")
    deal.sdr_id = yan.user_id
    await db_session.commit()
    card = _card(await views.page(db_session, yan, rep_id=None, now=NOW), row)
    assert card.sender.name == "Yan" and "The sender changed from Sam to Yan after this draft was written. Click Regenerate to rewrite it in Yan's voice." in card.flags
    assert card.body.endswith("Best,\nYan")  # The sign-off follows the sender.
    await db_session.refresh(row)
    assert row.sender_id == sam.user_id  # Looking writes nothing.
    await drafts.approve(db_session, yan, row.id, NOW)
    await db_session.refresh(row)
    assert row.status == APPROVED and row.sender_id == yan.user_id and row.thread_id is None and row.in_reply_to is None  # Sam's Gmail thread isn't Yan's.
    assert any("The sender changed from Sam to Yan" in flag for flag in row.flags)


async def test_the_new_senders_own_thread_is_used(db_session):
    _, sam, _, deal = await scene(db_session)
    yan = await person(db_session, "sdr", "Yan")
    await add_activity(db_session, deal_id=deal.id, type="email", content="Hi", metadata={"synced_by_email": yan.email, "gmail_thread_id": "yan-thread", "rfc_message_id": "<yan@mail>"})
    row = await _intro(db_session, deal, sam.user_id)
    deal.sdr_id = yan.user_id
    assert await repoint.repoint(db_session, row, deal, NOW)
    assert row.thread_id == "yan-thread" and row.in_reply_to == "<yan@mail>"


async def test_when_the_ae_is_also_the_sdr_its_a_normal_card_from_them(db_session):
    ae, sam, _, deal = await scene(db_session)
    row = await _intro(db_session, deal, sam.user_id)
    deal.sdr_id = ae.user_id
    await db_session.commit()
    card = _card(await views.page(db_session, ae, rep_id=None, now=NOW), row)
    assert card.sender.id == ae.user_id and card.can_act and not card.acknowledge_only


async def test_an_edited_draft_keeps_its_words_and_says_the_sender_changed(db_session):
    _, sam, _, deal = await scene(db_session)
    row = await _intro(db_session, deal, sam.user_id, edited=True)
    yan = await person(db_session, "sdr", "Yan")
    deal.sdr_id = yan.user_id
    await db_session.commit()
    card = _card(await views.page(db_session, yan, rep_id=None, now=NOW), row)
    assert card.body.endswith("Best,\nSam") and "Signed as Sam but sent from Yan" in card.message_check.flags
    assert "The sender changed from Sam to Yan after this draft was written. Click Regenerate to rewrite it in Yan's voice." in card.flags


async def test_changing_the_deals_people_repoints_its_waiting_drafts_at_once(db_session):
    _, sam, _, deal = await scene(db_session)
    row = await _intro(db_session, deal, sam.user_id)
    yan = await person(db_session, "sdr", "Yan")
    await owners.apply(db_session, [owners.Change(deal.id, {"sdr_id": yan.user_id})], NOW)
    await db_session.commit()
    await db_session.refresh(row)
    assert row.sender_id == yan.user_id and row.thread_id is None


async def test_with_nobody_in_the_seat_nothing_goes(db_session):
    ae, sam, _, deal = await scene(db_session)
    row = await _intro(db_session, deal, sam.user_id)
    admin = await person(db_session, "admin", "Rakesh")
    deal.sdr_id = deal.assigned_to_id = None
    await db_session.commit()
    with pytest.raises(Unprocessable, match="nobody to send it from"):
        await drafts.approve(db_session, admin, row.id, NOW)
