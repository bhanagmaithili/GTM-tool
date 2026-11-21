"""Slice 2 (b): every join between a content run and its sequence in content_plan, is an outer join, so a run with NO sequence (made later from its channel's
setup) is read, not silently dropped; and an old run reads exactly as before. A channel slot (sequence_id NULL, channel_key set, from migration 911) shows in Plan and Research, takes a brief and moves its date; two channels never clash."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from gtm.modules.content_plan import flag, research, slots
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from tests.gtm.test_gtm_content_plan_research import CHANNEL, _slot, switch_flow

DAY = date(2026, 12, 7)


async def _null_run(session, *, channel=CHANNEL, slot_state="in_queue", **over) -> Run:
    await switch_flow(session, channel, True)
    run = Run(id=uuid.uuid4(), sequence_id=None, channel_key=flag.norm(channel), **{"period_start": DAY, "publish_on": DAY, "slot_state": slot_state, **over})
    session.add(run)
    await session.flush()
    return run


async def test_research_and_plan_listings_keep_a_run_with_no_sequence_and_an_old_run_unchanged(db_session):
    old = await _slot(db_session, publish_on=date(2026, 12, 8))
    null = await _null_run(db_session)
    seen = [i.run_id for i in (await research.items(db_session))[0]]
    assert null.id in seen and old.id in seen
    listed = await slots.listing(db_session)
    ids = [i.run_id for i in listed.to_plan + listed.in_queue]
    assert null.id in ids and old.id in ids
    item = next(i for i in listed.in_queue if i.run_id == old.id)
    assert item.sequence_name == f"{CHANNEL} sequence" and item.channel == CHANNEL  # an old run reads exactly what it did


async def test_a_run_with_no_sequence_on_an_off_channel_is_not_listed(db_session):
    null = await _null_run(db_session)
    await switch_flow(db_session, CHANNEL, False)
    assert null.id not in [i.run_id for i in (await research.items(db_session))[0]]


async def test_the_trigger_reads_a_run_with_no_sequence_without_error_and_starts_nothing_paid(db_session):
    null = await _null_run(db_session)
    started = await slots.trigger_due(db_session, DAY, datetime(2026, 12, 7, 9, 0))
    assert started in (0, 1) and null.agent_state is None  # no brief, so it goes back to the owner; never an agent run


async def test_a_channel_slot_shows_by_its_channel_name_takes_a_brief_and_moves_its_date(db_session):
    from gtm.modules.content_plan.schemas import SlotBrief

    null = await _null_run(db_session, slot_state="to_plan")
    listed = await slots.listing(db_session)
    item = next(i for i in listed.to_plan if i.run_id == null.id)
    assert item.channel == CHANNEL and item.sequence_name == ""  # the channel's name, not its key; no sequence to name
    moved = await slots.move_date(db_session, null.id, date(2026, 12, 8))
    assert moved.publish_on == date(2026, 12, 8) and null.publish_on == date(2026, 12, 8)
    saved = await slots.save_brief(db_session, null.id, SlotBrief(topic="T", keyword_source="hand", hand_keywords=["a"], reader="CFO", angle="How-to"))
    assert saved.slot_state in ("to_plan", "in_queue", "triggered") and null.brief["topic"] == "T"


async def test_two_channels_slots_on_the_same_day_do_not_clash_when_there_is_no_sequence(db_session):
    a = await _null_run(db_session, slot_state="to_plan")
    other = await _null_run(db_session, channel="Webinars", slot_state="to_plan", publish_on=date(2026, 12, 9), period_start=date(2026, 12, 2))
    await slots.move_date(db_session, a.id, date(2026, 12, 9))  # same day as the other channel's slot: fine
    assert a.publish_on == other.publish_on


async def test_the_resolver_gives_a_channel_slot_its_channels_settings_and_an_old_run_none(db_session, monkeypatch):
    from gtm.modules.content_plan import channel_flow
    from gtm.modules.content_sequences import run_template

    owner = uuid.uuid4()
    seen = []

    async def fake(session, key):
        seen.append(key)
        return run_template.ChannelSettings(owner_id=owner, persona="CFOs", piece_kind="article", rhythm="weekly")

    monkeypatch.setattr(channel_flow, "settings_of", fake)
    old = await _slot(db_session, publish_on=date(2026, 12, 8))
    null = await _null_run(db_session)
    got = await run_template.of_run(db_session, null)
    assert got.seq is None and got.settings.owner_id == owner and got.settings.persona == "CFOs" and seen == [flag.norm(CHANNEL)]
    assert (await run_template.of_run(db_session, old)).settings is None and seen == [flag.norm(CHANNEL)]  # an old run never reads a channel template
