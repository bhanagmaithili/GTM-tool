"""Plan and Research show a channel by its registry (spec) name, never the plan's own extra words such as "(6 sequences)"; the channel filter takes that same name."""
from __future__ import annotations

from datetime import date

from gtm.modules.content_plan import flag, research, slots
from tests.gtm.test_gtm_content_plan_research import _slot

RAW = "Pre-event outreach (6 sequences)"


async def test_the_registry_name_is_shown_and_used_by_the_channel_filter(db_session):
    run = await _slot(db_session, channel=RAW, slot_state="to_plan", publish_on=date(2026, 12, 8))
    listed = await slots.listing(db_session)
    assert [i.channel for i in listed.to_plan if i.run_id == run.id] == ["Pre-event outreach"] and "Pre-event outreach" in listed.channels
    assert not any("sequences" in (c or "") for c in listed.channels)
    assert [i.run_id for i in (await slots.listing(db_session, channel="Pre-event outreach")).to_plan] == [run.id]
    items, channels = await research.items(db_session, channel="Pre-event outreach")
    assert [i.channel for i in items] == ["Pre-event outreach"] and channels == ["Pre-event outreach"]


def test_a_name_the_registry_does_not_know_is_shown_as_it_is():
    assert flag.display("Some new channel") == "Some new channel" and flag.display(None) is None
