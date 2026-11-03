"""The deal's AE acknowledges the SDR's drafts instead of approving them (spec 52, 3 Nov 2026: Sandeep was offered approve, edit,
skip and regenerate on Dyuthith's intros). The SDR's own view and every AE-sent draft are unchanged, and admins keep every action."""
from __future__ import annotations

import uuid

import pytest

from gtm.modules.dealcycle import acknowledge, drafts, views
from gtm.modules.dealcycle.models import DealDraftRecord
from gtm.modules.dealcycle.drafts import CycleDraftEdit, CycleRegenerate
from gtm.modules.dealcycle.vocabulary import DRAFT, SENT
from gtm.platform.errors import Conflict, Forbidden
from tests.gtm.test_gtm_deal_cycle import NOW, person, scene


async def _draft(session, deal, sender, key="deal.intro_email", status=DRAFT) -> DealDraftRecord:
    row = DealDraftRecord(
        id=uuid.uuid4(), deal_id=deal.id, prompt_key=key, channel="email", sender_id=sender, to_emails=["dana@acme.example"], cc_emails=[], subject="Tuesday", body="Hi Dana,\n\nSee you Tuesday.\n\nBest,\nSam",
        status=status, attachments=[], ae_checklist=[], flags=[], created_at=NOW, updated_at=NOW,
    )  # fmt: skip
    session.add(row)
    await session.commit()
    return row


def _card(page, row):
    return next(card for card in page.cards if card.id == row.id)


async def test_the_ae_reads_the_sdrs_intro_and_only_acknowledges_it(db_session):
    ae, sdr, _, deal = await scene(db_session)
    row = await _draft(db_session, deal, sdr.user_id)
    card = _card(await views.page(db_session, ae, rep_id=None, now=NOW), row)
    assert card.acknowledge_only and not card.can_act and card.copied_note == "Sam sends this; you're copied"
    assert card.to == ["dana@acme.example"] and card.body
    for action in (
        lambda: drafts.approve(db_session, ae, row.id, NOW), lambda: drafts.skip(db_session, ae, row.id, NOW),
        lambda: drafts.edit(db_session, ae, row.id, CycleDraftEdit(body="Mine now"), NOW), lambda: drafts.regenerate(db_session, ae, row.id, CycleRegenerate(), NOW),
    ):  # fmt: skip
        with pytest.raises(Forbidden, match="Acknowledge it instead"):
            await action()
    assert await views.count_for(db_session, ae) == (0, 1)
    await acknowledge.acknowledge(db_session, ae, row.id, NOW)
    await db_session.refresh(row)
    assert row.acknowledged_by_id == ae.user_id and row.acknowledged_at == NOW and row.status == DRAFT  # Still the SDR's to send.
    assert all(card.id != row.id for card in (await views.page(db_session, ae, rep_id=None, now=NOW)).cards)
    assert await views.count_for(db_session, ae) == (0, 0)


async def test_the_sdrs_card_is_unchanged_and_says_the_ae_saw_it(db_session):
    ae, sdr, _, deal = await scene(db_session)
    row = await _draft(db_session, deal, sdr.user_id)
    await acknowledge.acknowledge(db_session, ae, row.id, NOW)
    card = _card(await views.page(db_session, sdr, rep_id=None, now=NOW), row)
    assert card.can_act and not card.acknowledge_only and card.acknowledged_by == "Ada"
    assert await views.count_for(db_session, sdr) == (1, 0)
    await drafts.approve(db_session, sdr, row.id, NOW)  # The SDR sends it, as before.


async def test_an_admin_keeps_every_action(db_session):
    _, sdr, _, deal = await scene(db_session)
    admin = await person(db_session, "admin", "Rakesh")
    row = await _draft(db_session, deal, sdr.user_id)
    card = _card(await views.page(db_session, admin, rep_id=deal.assigned_to_id, now=NOW), row)
    assert card.can_act and not card.acknowledge_only
    await drafts.skip(db_session, admin, row.id, NOW)
    with pytest.raises(Conflict, match="Only the deal's AE"):
        await acknowledge.acknowledge(db_session, admin, row.id, NOW)


async def test_with_no_sdr_or_when_the_ae_is_the_sdr_the_card_is_a_normal_one(db_session):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    row = await _draft(db_session, deal, ae.user_id)
    assert _card(await views.page(db_session, ae, rep_id=None, now=NOW), row).can_act
    both, _, _, same = await scene(db_session)
    same.sdr_id = both.user_id
    await db_session.commit()
    mine = await _draft(db_session, same, both.user_id)
    card = _card(await views.page(db_session, both, rep_id=None, now=NOW), mine)
    assert card.can_act and not card.acknowledge_only
    await drafts.skip(db_session, both, mine.id, NOW)


async def test_the_aes_own_drafts_are_unchanged(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _draft(db_session, deal, ae.user_id, key="deal.reply")
    card = _card(await views.page(db_session, ae, rep_id=None, now=NOW), row)
    assert card.can_act and not card.acknowledge_only
    assert await views.count_for(db_session, ae) == (1, 0)


async def test_one_the_sdr_sends_or_skips_first_leaves_the_aes_queue_and_stays_in_history(db_session):
    ae, sdr, _, deal = await scene(db_session)
    sent = await _draft(db_session, deal, sdr.user_id, status=SENT)
    skipped = await _draft(db_session, deal, sdr.user_id)
    await drafts.skip(db_session, sdr, skipped.id, NOW)
    page = await views.page(db_session, ae, rep_id=None, now=NOW)
    assert all(card.id not in (sent.id, skipped.id) for card in page.cards)
    assert any(card.id == sent.id for card in page.sent)  # History keeps it.
    assert await views.count_for(db_session, ae) == (0, 0)
