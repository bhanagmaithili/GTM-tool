"""A plan channel whose own name differs from the name people see (the registry's): "LinkedIn founder and leader posts" is shown as "Founder and leader posts". Create slots now, adding a slot by hand and the Plan
notes must find it by EITHER name, and say it once. Real lookups: nothing here is patched."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select

from gtm.modules.content_plan import flag, slots
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.marketing_plan import seed
from gtm.modules.marketing_plan.models import ChannelRecord
from tests.gtm.factories import make_user

PLAN_NAME, SHOWN = "LinkedIn founder and leader posts", "Founder and leader posts"
MON = date(2026, 12, 7)
NOW = datetime(2026, 12, 7, 9)


async def _ready_channel(session):
    await seed.apply(session, dry_run=False)
    owner = await make_user(session, role="marketing", name="Owner")
    row = await session.scalar(select(ChannelRecord).where(ChannelRecord.name == PLAN_NAME))
    row.new_flow, row.state, row.target_count, row.target_per = True, "on_track", 1, "week"
    row.setup = {"sections": {"Output goal and schedule": {"units": "1", "period": "week", "starts_on": MON.isoformat(), "create_ahead": "2", "ends": "none", "skip_holidays": True}},
                 "template": {"owner_id": str(owner), "approver_ids": [str(owner)], "persona": "Founders", "motion": "M1 Enterprise", "piece_kind": "founder_post", "rhythm": "weekly", "steps": [{"kind": "theme_request"}, {"kind": "review"}]},
                 "template_approval": {"status": "approved", "by": str(owner), "at": "2026-12-01T09:00:00"}}
    await session.commit()
    return row


async def test_the_channel_is_found_by_its_plan_name_and_by_the_name_people_see(db_session):
    row = await _ready_channel(db_session)
    assert (await flag.channel_of(db_session, PLAN_NAME)).id == row.id and (await flag.channel_of(db_session, SHOWN)).id == row.id
    on = await flag.channels_on(db_session)
    assert flag.norm(PLAN_NAME) in on and flag.norm(SHOWN) in on and await flag.is_on(db_session, SHOWN)


async def test_create_slots_now_makes_the_slots_for_a_channel_whose_plan_name_differs_and_lists_it_once(db_session):
    row = await _ready_channel(db_session)
    lines = [x for x in await slots.create_ahead(db_session, MON, NOW, first=True) if x["channel"] == SHOWN]
    assert len(lines) == 1, lines  # one line, not one per name
    assert lines[0]["created"] >= 1 and "set up and approve" not in (lines[0]["note"] or ""), lines[0]
    runs = (await db_session.scalars(select(Run).where(Run.sequence_id.is_(None)))).all()
    assert runs and all(r.slot_state == "to_plan" for r in runs)
    assert (await flag.channel_of(db_session, SHOWN)).id == row.id


async def test_a_slot_is_added_by_hand_under_the_displayed_name_and_the_plan_note_is_said_once(db_session):
    row = await _ready_channel(db_session)
    day = date(2026, 12, 9)  # a Wednesday
    item = await slots.add_one(db_session, SHOWN, day, MON, NOW)
    assert item.channel == SHOWN and item.slot_state == "to_plan"
    row.setup = {k: v for k, v in row.setup.items() if k != "template"}  # no template now: the Plan says so, once
    await db_session.commit()
    listing = await slots.listing(db_session)
    assert listing.notes.count(f"{SHOWN}: set up and approve this channel to start slots.") == 1, listing.notes
