"""Content sequences: the audience (persona) and the marketing motion a sequence names go to the Brief agent instead of its defaults; empty keeps the defaults; editing them on an approved
sequence asks for approval again; the people who may not use Marketing get 403. Studio is never called: runs are only queued and built."""
from __future__ import annotations

import json
from datetime import date, datetime

from sqlalchemy import select

from gtm.modules.content_sequences import agent, pipeline, runner
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequence_agent import BASE, _on, _setup, _slots, _the_run


async def _built(api, db_session, mine, admin, sid):
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "Pillar 1"})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    return await agent.build(db_session, studio, datetime(2026, 11, 18))


async def test_the_audience_and_motion_on_a_sequence_reach_the_brief_agent_and_an_edit_asks_for_approval_again(api, db_session):
    sid, _, mine, _, admin = await _setup(api, db_session)
    changed = (await api.patch(f"{BASE}/{sid}", headers=mine, json={"persona": " Head of Implementation ", "motion": "M2 - mid-market"})).json()
    assert (changed["persona"], changed["motion"], changed["status"]) == ("Head of Implementation", "M2 - mid-market", "awaiting_approval")  # trimmed, and approval asked again
    await api.post(f"{BASE}/{sid}/approve", headers=(await _head(api, db_session, sid)))
    got = await _built(api, db_session, mine, admin, sid)
    assert (got["persona"], got["motion"]) == ("Head of Implementation", "M2") and got["request"]["persona"] == "Head of Implementation"  # the sales motion is the M-number written in the sequence's Motion


async def test_with_nothing_written_the_run_waits_and_no_default_is_sent(api, db_session):
    sid, _, mine, _, admin = await _setup(api, db_session, persona=None, motion=None)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "Pillar 1"})
    await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)
    after = await _the_run(api, mine, sid)
    assert after["agent_state"] == "waiting" and "Set a motion" in after["agent_message"] and "Set a persona" in after["agent_message"]
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []  # the Brief agent rejects "unknown": nothing is sent blind
    cleared = (await api.patch(f"{BASE}/{sid}", headers=mine, json={"persona": "", "motion": ""})).json()
    assert (cleared["persona"], cleared["motion"]) == (None, None)


async def test_the_known_sales_motion_wins_over_the_typed_one_and_the_partner_default_stays(db_session):
    got = await pipeline.payload(db_session, None, asset_type="page", channel=None, program=None, theme=None, sales_motion="m3", motion_text="B - SI partner leads")
    assert (got["motion"], got["persona"]) == ("M3", pipeline.PARTNER_PERSONA) and "Marketing motion" not in got["notes"]
    only_text = await pipeline.payload(db_session, None, asset_type="page", channel=None, program=None, theme=None, motion_text="B - SI partner leads")
    assert only_text["motion"] == "B - SI partner leads" and json.dumps(only_text["notes"]).count("Marketing motion: B - SI partner leads.") == 1


async def test_nobody_outside_marketing_can_set_them(api, db_session):
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            made = await api.post(BASE, headers=headers, json={"name": "x", "start_date": "2026-11-16", "persona": "p", "motion": "A"})
            assert made.status_code == 403, (role, headers.get(workspace.HEADER))
            assert (await api.patch(f"{BASE}/00000000-0000-0000-0000-000000000001", headers=headers, json={"persona": "p"})).status_code == 403


async def _head(api, db_session, sid):
    """The sequence's approver, as headers (the approver of the setup's sequence is a marketing head)."""
    from sqlalchemy import text

    row = (await db_session.execute(text("SELECT approver_id FROM content_sequences WHERE id = :id"), {"id": sid})).scalar_one()
    return {**bearer(token_for(row, "marketing_head")), workspace.HEADER: "marketing"}
