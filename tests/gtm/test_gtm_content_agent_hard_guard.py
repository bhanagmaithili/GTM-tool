"""HARD GUARD: a run of a new-flow channel's slot (no Sequence) whose template names no usable agent on its draft step never falls back to today's paid draft agent: it is refused in plain words, left waiting with
that reason, and no Studio run is queued. A named agent that is not set up is refused the same way; the in-CRM stub starts. A run that has a Sequence is unchanged."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select

from gtm.modules.content_sequences import agent, agent_binding
from gtm.modules.marketing_plan import channel_template
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.test_gtm_content_agent_stub_slot_e2e import _ready
from tests.gtm.test_gtm_content_sequence_agent import _slots  # noqa: F401 - the shared slot setup the e2e helper uses

NOW = datetime(2026, 12, 8, 9)


async def _name_agent(session, run, name):
    from gtm.modules.content_plan import flag
    from gtm.modules.marketing_plan.models import ChannelRecord

    row = await session.scalar(select(ChannelRecord).where(ChannelRecord.id == (await agent_binding.run_template.of_run(session, run)).seq.id))
    steps = [{"kind": "theme_request"}, {"kind": "agent", **({"studio_agent": name} if name else {})}, {"kind": "review"}]
    row.setup = {**row.setup, "template": {**row.setup["template"], "steps": steps}}
    await session.flush()
    assert flag.norm(row.name)


async def test_no_agent_named_is_refused_and_nothing_is_queued(db_session):
    _, _, run = await _ready(db_session, None)
    await _name_agent(db_session, run, None)
    assert await agent.start_due(db_session, date(2026, 12, 8), NOW) == 0
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []  # not even the paid default agent
    await db_session.refresh(run)
    assert (run.agent_state, run.agent_message) == ("waiting", "Pick the agent for this step first.")
    assert run.piece_id is None


async def test_an_unknown_value_in_the_template_is_also_no_usable_agent(db_session):
    _, _, run = await _ready(db_session, None)
    await _name_agent(db_session, run, "not-on-the-list")  # fails the template's own check, so the whole template reads as none
    assert await agent.start_due(db_session, date(2026, 12, 8), NOW) == 0
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []
    await db_session.refresh(run)
    assert run.agent_state == "waiting" and run.piece_id is None  # the resolver gives no record for a template that fails its own check, so the sweep leaves the run alone: still nothing started


async def test_a_named_agent_that_is_not_set_up_is_refused_the_same_way(db_session, monkeypatch):
    monkeypatch.setattr(channel_template, "STUDIO_AGENTS", ((agent_binding.STUB, "Stub"), ("real", "Real")))
    _, _, run = await _ready(db_session, None)
    await _name_agent(db_session, run, "real")  # no slot for it
    assert await agent.start_due(db_session, date(2026, 12, 8), NOW) == 0
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []
    await db_session.refresh(run)
    assert run.agent_state == "waiting" and "'real'" in run.agent_message and "isn't set up yet" in run.agent_message
    db_session.add(StudioJobSlotRecord(key=f"{agent_binding.SLOT_PREFIX}real", kind="agent", schedule="", enabled=False, studio_id="id-real"))  # a slot that is switched off is not ready either
    await db_session.flush()
    assert await agent.start_due(db_session, date(2026, 12, 9), NOW) == 0 and (await db_session.scalars(select(StudioRunRecord))).all() == []


async def test_the_stub_starts_in_the_crm(db_session):
    _, _, run = await _ready(db_session, None)
    assert await agent.start_due(db_session, date(2026, 12, 8), NOW) == 1
    await db_session.flush()
    await db_session.refresh(run)
    assert run.agent_state == "drafted"
