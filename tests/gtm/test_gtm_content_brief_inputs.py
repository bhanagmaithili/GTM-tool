"""Content sequences: the Brief agent needs a motion (M1 to M5) and a persona, and the CRM never guesses them. A run that can't derive them waits with a plain reason and makes no Studio call; a tier nobody set goes as null; the
sequence agent's call carries the same request block and the live pages as the pipeline's. Studio is never called: runs are only queued and built by hand."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime

from sqlalchemy import select, text

from gtm.modules.content_sequences import agent, brief_inputs, runner
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.test_gtm_content_sequence_agent import BASE, STEPS, _on, _setup, _slots, _the_run


async def _started(api, db_session, steps=STEPS, **kw):
    sid, _, mine, _, admin = await _setup(api, db_session, steps, **kw)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "Encore recap"})
    return sid, mine, run


async def test_a_motion_in_the_sequence_text_and_a_persona_start_the_run_and_the_call_carries_them_with_a_null_tier(api, db_session):
    sid, mine, run = await _started(api, db_session, motion="M3 - SI partner leads", persona="SI alliance lead")
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    payload = await agent.build(db_session, studio, datetime(2026, 11, 18))
    for block in (payload["request"], payload):
        assert (block["motion"], block["persona"], block["tier"]) == ("M3", "SI alliance lead", None)  # no tier anywhere: null, never invented


async def test_a_tier_written_in_the_sequence_text_is_used(api, db_session):
    sid, mine, run = await _started(api, db_session, motion="M2 - mid-market, Tier 1")
    await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)
    payload = await agent.build(db_session, (await db_session.scalars(select(StudioRunRecord))).one(), datetime(2026, 11, 18))
    assert (payload["request"]["motion"], payload["request"]["tier"]) == ("M2", "tier_1")


async def test_with_no_motion_the_run_waits_with_the_reason_and_no_studio_call_is_made(api, db_session):
    sid, mine, run = await _started(api, db_session, motion="B - SI partner leads")  # a marketing letter is not a sales motion
    got = await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)
    after = await _the_run(api, mine, sid)
    assert after["agent_state"] == "waiting" and "Set a motion" in after["agent_message"] and "Set a persona" not in after["agent_message"], (got.status_code, after)
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []  # nothing queued
    await api.patch(f"{BASE}/{sid}", headers=mine, json={"motion": "M1 - enterprise"})  # fixed: the next sweep (or Draft now) starts it, with no approval step for the run itself
    again = await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)
    assert again.status_code in (200, 409), again.text


async def test_with_no_persona_the_run_waits_and_says_set_a_persona(api, db_session):
    sid, mine, run = await _started(api, db_session, persona=None)
    await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)
    after = await _the_run(api, mine, sid)
    assert after["agent_state"] == "waiting" and "Set a persona" in after["agent_message"] and (await db_session.scalars(select(StudioRunRecord))).all() == []


async def test_a_run_queued_before_the_rule_never_reaches_studio_blind(api, db_session):
    sid, mine, run = await _started(api, db_session)
    await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    await db_session.execute(text("UPDATE content_sequences SET persona = NULL"))
    try:
        await agent.build(db_session, studio, datetime(2026, 11, 18))
        raise AssertionError("build must refuse")
    except Exception as why:  # noqa: BLE001
        assert "Set a persona" in str(why)


async def test_sales_motion_of_reads_only_an_m_number(db_session):
    class Seq:
        motion, persona = None, None

    for said, want in (("M4 - outcome priced", "M4"), ("m5", "M5"), ("B - SI partner leads", None), ("M6", None), ("AM3x", None), (None, None)):
        Seq.motion = said
        assert await brief_inputs.sales_motion_of(db_session, Seq, None) == want, said


async def test_the_sequence_agent_gets_a_request_block_and_the_live_pages(api, db_session):
    asset_id = uuid.uuid4()
    db_session.add(AssetRecord(id=asset_id, asset_key=f"k-{asset_id.hex[:10]}", kind="page", title="Encore case study", url="https://beacon.li/encore", channel="LinkedIn company page", posted_at=datetime(2026, 11, 1), created_at=datetime(2026, 11, 1)))
    await db_session.flush()
    steps = [{"kind": "agent", "offset_days": 0, "agent": "sequence_run"}]
    sid, _, mine, _, admin = await _setup(api, db_session, steps, motion="M2 - mid-market")
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    payload = await agent.build(db_session, studio, datetime(2026, 11, 18))
    assert payload["max_drafts"] == 5 and payload["sequence"]["name"] == "Weekly post"  # what it had before is unchanged
    assert payload["request"]["motion"] == "M2" and payload["request"]["persona"] == "Head of Implementation" and "tier" in payload["request"] and payload["request"]["request_id"] == str(studio.id)
    assert payload["internal_links"] == payload["request"]["internal_links"] == payload["site_map"] == [{"title": "Encore case study", "url": "https://beacon.li/encore", "asset_id": str(asset_id)}]


async def test_a_sequence_agent_run_with_no_motion_waits_too(api, db_session):
    sid, _, mine, _, admin = await _setup(api, db_session, [{"kind": "agent", "offset_days": 0, "agent": "sequence_run"}], motion=None)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    assert run["agent_state"] == "waiting" and "Set a motion" in run["agent_message"] and (await db_session.scalars(select(StudioRunRecord))).all() == []


async def test_every_approved_fact_sent_has_an_id_and_a_source_the_library_lists(api, db_session):
    sid, mine, run = await _started(api, db_session)
    await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)
    payload = await agent.build(db_session, (await db_session.scalars(select(StudioRunRecord))).one(), datetime(2026, 11, 18))
    listed = {entry["source_id"] for entry in payload["source_library"]}
    for fact in payload["approved_facts"]:
        assert fact["fact_id"] and fact["text"] and fact["source_id"] in listed, fact
    json.dumps(payload)  # all of it is plain data
