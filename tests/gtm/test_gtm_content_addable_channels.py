"""Add an unplanned piece offers every new-flow channel that is set up, approved and Active, with or without a slot yet, and never a Project. REAL plan records (Newsletter, Prebuilt demo videos, ROI calculator,
Benchmark report); nothing is patched."""
from __future__ import annotations

from datetime import date, datetime

import pytest
from sqlalchemy import select

from gtm.modules.content_plan import slots
from gtm.modules.marketing_plan import seed
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import make_user

MON = date(2026, 12, 7)
NOW = datetime(2026, 12, 7, 9)


async def _set_up(session, like: str, owner, *, rhythm="weekly", approved=True, state="on_track"):
    row = await session.scalar(select(ChannelRecord).where(ChannelRecord.name.like(f"{like}%")))
    row.new_flow, row.state, row.target_count, row.target_per = True, state, 1, "week"
    template = {"owner_id": str(owner), "approver_ids": [str(owner)], "persona": "Heads of delivery", "motion": "M1 Enterprise", "piece_kind": "newsletter", "rhythm": rhythm, "steps": [{"kind": "theme_request"}, {"kind": "review"}]}
    if rhythm == "custom":
        template["interval_days"] = 14
    row.setup = {"sections": {"Output goal and schedule": {"units": "1", "period": "week", "starts_on": MON.isoformat(), "create_ahead": "2", "ends": "none", "skip_holidays": True}}, "template": template,
                 "template_approval": {"status": "approved" if approved else "not_approved", "by": str(owner), "at": "2026-12-01T09:00:00"}}
    return row


async def test_every_ready_new_flow_channel_is_offered_even_with_no_slot_and_a_project_never_is(db_session):
    await seed.apply(db_session, dry_run=False)
    owner = await make_user(db_session, role="marketing", name="Owner")
    await _set_up(db_session, "Newsletter", owner, rhythm="custom")  # a custom rhythm
    await _set_up(db_session, "Prebuilt demo videos", owner)
    await _set_up(db_session, "ROI calculator", owner)  # a Project: ready, but not a piece
    await _set_up(db_session, "Benchmark report", owner)
    await _set_up(db_session, "Blog articles", owner, approved=False)  # not approved: not offered
    await db_session.commit()
    listing = await slots.listing(db_session)
    assert listing.channels == []  # no slot exists anywhere: the old list (slots' channels) was empty, which is why the select lacked them
    assert listing.addable == ["Newsletter", "Prebuilt demo videos"], listing.addable


async def test_a_paused_or_parked_channel_is_not_offered_and_a_project_is_refused_with_a_plain_sentence(db_session):
    await seed.apply(db_session, dry_run=False)
    owner = await make_user(db_session, role="marketing", name="Owner")
    await _set_up(db_session, "Newsletter", owner, state="parked")
    await _set_up(db_session, "ROI calculator", owner)
    await db_session.commit()
    assert (await slots.listing(db_session)).addable == []
    with pytest.raises(Unprocessable, match="is a project"):
        await slots.add_one(db_session, "ROI calculator", date(2026, 12, 9), MON, NOW)


async def test_a_slot_is_added_for_the_real_newsletter_and_prebuilt_records(db_session):
    await seed.apply(db_session, dry_run=False)
    owner = await make_user(db_session, role="marketing", name="Owner")
    await _set_up(db_session, "Newsletter", owner)
    await _set_up(db_session, "Prebuilt demo videos", owner)
    await db_session.commit()
    for name, day in (("Newsletter", date(2026, 12, 9)), ("Prebuilt demo videos", date(2026, 12, 10))):
        item = await slots.add_one(db_session, name, day, MON, NOW)
        assert item.channel == name and item.slot_state == "to_plan"
