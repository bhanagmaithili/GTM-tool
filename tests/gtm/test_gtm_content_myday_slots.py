"""Track G2: My day's Plan and Research lines come from the real slots (content_plan), only the slot work that is on the viewer now, only for new-flow channels, read only."""
from __future__ import annotations

import uuid

from sqlalchemy import select, text

from gtm.modules.content_plan.models import ContentResearchSetRecord as ResearchSet
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from tests.gtm.test_gtm_content_plan_research import CHANNEL, _name, _slot, _team, switch_flow

URL = "/api/v2/content-myday/items"
FULL = {"topic": "PSA billing", "keyword_source": "approved_set", "reader": "CFO", "angle": "How-to", "cta": "Book a demo", "hand_keywords": [], "proof_points": []}


async def _world(api, db_session, **slot_args):
    raghav, ceo, vinay, harika, other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    run = await _slot(db_session, **slot_args)
    seq = await db_session.get(Sequence, run.sequence_id)
    seq.owner_id = harika[0]  # the slot's owner plans it
    await db_session.commit()
    return run, {"raghav": raghav, "ceo": ceo, "vinay": vinay, "harika": harika, "other": other}


async def _lines(api, who):
    body = (await api.get(URL, headers=who[1])).json()
    return {line["key"]: line for line in body["lines"]}


async def test_an_empty_slot_is_the_owners_plan_step_and_nobody_elses(api, db_session):
    run, w = await _world(api, db_session, slot_state="to_plan")
    mine = await _lines(api, w["harika"])
    assert list(mine) == [f"slot:{run.id}:plan"]
    line = mine[f"slot:{run.id}:plan"]
    assert (line["kind"], line["screen"], line["target_id"], line["step"], line["channel"]) == ("slot", "plan", str(run.id), "Topic and brief", CHANNEL)
    assert line["sentence"].startswith("To fill in: A topic")
    for who in ("vinay", "raghav", "ceo", "other"):
        assert await _lines(api, w[who]) == {}


async def test_when_only_the_keyword_set_is_missing_it_is_the_researchers_step_not_the_owners(api, db_session):
    run, w = await _world(api, db_session, slot_state="to_plan")
    run.brief = dict(FULL)
    await db_session.commit()
    assert await _lines(api, w["harika"]) == {}
    theirs = await _lines(api, w["vinay"])
    assert list(theirs) == [f"slot:{run.id}:research"] and theirs[f"slot:{run.id}:research"]["screen"] == "research" and theirs[f"slot:{run.id}:research"]["step"] == "Research"
    run.brief = {**FULL, "reader": None}  # the brief is incomplete as well: both have a step on the same slot, in different hands
    await db_session.commit()
    assert list(await _lines(api, w["harika"])) == [f"slot:{run.id}:plan"] and list(await _lines(api, w["vinay"])) == [f"slot:{run.id}:research"]
    db_session.add(ResearchSet(id=uuid.uuid4(), run_id=run.id, keywords=[], state="approved"))
    await db_session.commit()
    assert await _lines(api, w["vinay"]) == {}  # approved: the researcher is done


async def test_a_channel_researcher_in_the_people_setup_replaces_the_named_researchers(api, db_session):
    run, w = await _world(api, db_session, slot_state="to_plan")
    run.brief = dict(FULL)
    channel = await switch_flow(db_session, CHANNEL)
    channel.setup = {"sections": {"People": {"researcher": str(w["other"][0])}}}
    await db_session.commit()
    assert await _lines(api, w["vinay"]) == {}
    assert len([k for k in await _lines(api, w["other"]) if k.endswith(":research")]) == 1  # the channel names them: the research step is theirs, no named list needed


async def test_in_queue_and_triggered_slots_and_off_channels_give_no_line(api, db_session):
    run, w = await _world(api, db_session, slot_state="to_plan")
    for state in ("in_queue", "triggered"):
        run.slot_state = state
        await db_session.commit()
        assert await _lines(api, w["harika"]) == {}
    run.slot_state = "to_plan"
    await db_session.commit()
    assert len(await _lines(api, w["harika"])) == 1
    await switch_flow(db_session, CHANNEL, False)
    await db_session.commit()
    assert await _lines(api, w["harika"]) == {}


async def test_an_owner_who_may_not_open_plan_sees_no_line_and_the_read_changes_nothing(api, db_session):
    run, w = await _world(api, db_session, slot_state="to_plan")
    seq = await db_session.get(Sequence, run.sequence_id)
    seq.owner_id = w["other"][0]  # not a named planner: Plan would answer 403
    await db_session.commit()
    before = {t: (await db_session.execute(text(f"SELECT count(*) FROM {t}"))).scalar() for t in ("tasks", "notifications", "content_pieces", "content_sequence_runs", "content_research_sets")}
    seq.owner_id = w["other"][0]  # the step's person sees the slot with no named list at all: the workflow decides
    await db_session.commit()
    assert len(await _lines(api, w["other"])) == 1
    seq.owner_id = w["harika"][0]
    await db_session.commit()
    assert len(await _lines(api, w["harika"])) == 1
    assert {t: (await db_session.execute(text(f"SELECT count(*) FROM {t}"))).scalar() for t in before} == before
    assert (await db_session.scalar(select(Run.slot_state).where(Run.id == run.id))) == "to_plan"


async def _sequenceless(db_session, w, **kw):
    """A new-flow slot: no sequence, the channel is the run's own key; the owner is the channel's owner."""
    from datetime import date

    from gtm.modules.content_plan import flag

    channel = await switch_flow(db_session, CHANNEL)
    channel.owner_user_id = w["harika"][0]
    run = Run(id=uuid.uuid4(), sequence_id=None, channel_key=flag.norm(CHANNEL), period_start=date(2026, 12, 7), publish_on=date(2026, 12, 7), slot_state="to_plan", **kw)
    db_session.add(run)
    await db_session.commit()
    return run


async def test_a_new_flow_slot_with_no_sequence_is_a_plan_line_for_the_channel_owner_and_a_research_line_for_the_researcher(api, db_session):
    _old, w = await _world(api, db_session, slot_state="in_queue")  # the old-style slot is out of the way (in queue)
    run = await _sequenceless(db_session, w)
    mine = await _lines(api, w["harika"])
    assert list(mine) == [f"slot:{run.id}:plan"] and mine[f"slot:{run.id}:plan"]["channel"] == CHANNEL and mine[f"slot:{run.id}:plan"]["screen"] == "plan"
    assert await _lines(api, w["raghav"]) == {}
    run.brief = dict(FULL)
    await db_session.commit()
    assert await _lines(api, w["harika"]) == {}
    theirs = await _lines(api, w["vinay"])
    assert list(theirs) == [f"slot:{run.id}:research"] and theirs[f"slot:{run.id}:research"]["screen"] == "research"


async def test_an_old_slot_with_a_sequence_is_unchanged_by_the_outer_join(api, db_session):
    run, w = await _world(api, db_session, slot_state="to_plan")
    other = await _sequenceless(db_session, w)
    mine = await _lines(api, w["harika"])
    assert mine[f"slot:{run.id}:plan"]["step"] == "Topic and brief" and mine[f"slot:{run.id}:plan"]["sentence"].startswith("To fill in: A topic")
    assert set(mine) == {f"slot:{run.id}:plan", f"slot:{other.id}:plan"}
