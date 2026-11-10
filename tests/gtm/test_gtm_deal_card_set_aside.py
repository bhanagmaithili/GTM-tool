"""Ignore or snooze a Deal cycle card (Rakesh, 10 Nov 2026): Ignore asks why and takes it off for good; Snooze takes it off to a day, with an optional remark."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from gtm.modules.dealcycle import set_aside, views
from gtm.modules.dealcycle.models import DealDraftRecord
from gtm.modules.dealcycle.vocabulary import DRAFT, SKIPPED
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_deal_cycle import NOW, scene


async def _draft(session, deal, sender) -> DealDraftRecord:
    row = DealDraftRecord(
        id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.mom", channel="email", sender_id=sender, to_emails=["dana@acme.example"], cc_emails=[], subject="Thanks", body="Hi Dana,\n\nThanks.\n\nBest,\nAda",
        status=DRAFT, attachments=[], ae_checklist=[], flags=[], created_at=NOW, updated_at=NOW,
    )  # fmt: skip
    session.add(row)
    await session.commit()
    return row


async def _ids(session, actor, now) -> set[uuid.UUID]:
    return {card.id for card in (await views.page(session, actor, rep_id=None, now=now)).cards}


async def test_ignore_needs_a_reason_and_takes_the_card_off_for_good(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _draft(db_session, deal, ae.user_id)
    with pytest.raises(Unprocessable, match="why"):
        await set_aside.ignore_draft(db_session, ae, row.id, set_aside.IgnoreBody(reason="   "), NOW)
    await set_aside.ignore_draft(db_session, ae, row.id, set_aside.IgnoreBody(reason=" Deal is dead "), NOW)
    await db_session.refresh(row)
    assert (row.status, row.ignore_reason, row.ignored_by_id) == (SKIPPED, "Deal is dead", ae.user_id)
    assert row.id not in await _ids(db_session, ae, NOW + timedelta(days=30))
    assert await views.count_for(db_session, ae, NOW) == (0, 0)


async def test_snooze_hides_the_card_until_the_day_then_it_is_back(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _draft(db_session, deal, ae.user_id)
    assert await views.count_for(db_session, ae, NOW) == (1, 0)
    until = NOW + timedelta(days=3)
    await set_aside.snooze_draft(db_session, ae, row.id, set_aside.SnoozeBody(until=until, note=" after their board "), NOW)
    await db_session.refresh(row)
    assert (row.status, row.snoozed_until, row.snooze_note) == (DRAFT, until, "after their board")
    assert row.id not in await _ids(db_session, ae, NOW + timedelta(days=1))
    assert await views.count_for(db_session, ae, NOW + timedelta(days=1)) == (0, 0)
    assert row.id in await _ids(db_session, ae, until + timedelta(minutes=1))
    assert await views.count_for(db_session, ae, until + timedelta(minutes=1)) == (1, 0)


async def test_snooze_needs_a_day_in_the_future_and_the_remark_is_optional(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _draft(db_session, deal, ae.user_id)
    with pytest.raises(Unprocessable, match="future"):
        await set_aside.snooze_draft(db_session, ae, row.id, set_aside.SnoozeBody(until=NOW - timedelta(days=1)), NOW)
    await set_aside.snooze_draft(db_session, ae, row.id, set_aside.SnoozeBody(until=NOW + timedelta(days=1)), NOW)
    await db_session.refresh(row)
    assert row.snooze_note is None
