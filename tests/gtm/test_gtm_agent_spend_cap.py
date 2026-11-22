"""The new-flow agent spend cap: no REAL Studio agent is called from a new-flow run unless an admin gave it a daily budget (default 0); one real run in flight per channel; the in-CRM stub is never counted or refused;
old runs (flow OFF) are untouched; the admin row on Channel types is admins only. No Studio call, no paid call, no network: runs are only queued and the Studio client is a fake that records calls."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from gtm.modules.content_sequences import agent, agent_spend
from gtm.modules.sourcing import runs
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.integrations.studio import StudioError
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_null_sequence_flow import CHANNEL, DAY, NOW, _queued, _slot, duck_seq  # noqa: F401  (duck_seq is a fixture, used below)
from tests.gtm.test_gtm_content_plan_research import switch_flow
from tests.gtm.test_gtm_marketing_control import _person

BASE = "/api/v2/marketing/workflows/spend-cap"
pytestmark = pytest.mark.usefixtures("duck_seq")


class FakeStudio:
    """Records every call that would have reached Studio. Nothing here is ever sent."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def run_agent(self, *args, **kwargs):
        self.calls.append("run_agent")

    async def trigger_workflow(self, *args, **kwargs):
        self.calls.append("trigger_workflow")


async def _cap(session, value, **more):
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), agent_spend.KEY: {"daily_usd": value, **more}}
    await session.flush()


def _earlier(run, *, cost=None, status="succeeded", started=None, slot="marketing.agent.real"):
    return StudioRunRecord(job_slot=slot, status=status, started_at=started or NOW - timedelta(hours=1), request={"content_run_id": str(run.id)}, usage={"cost_usd": cost} if cost is not None else None, counts={}, skipped=[])


async def test_with_the_default_cap_of_0_a_real_agent_never_calls_studio_and_the_step_needs_attention(api, db_session, monkeypatch):
    run, studio = await _queued(api, db_session, monkeypatch)
    fake = FakeStudio()
    await runs._start(db_session, studio, fake, NOW)
    assert fake.calls == []  # nothing reached Studio
    assert studio.status == "failed" and studio.started_at is None and studio.execution_id is None and agent_spend.REFUSED in (studio.error or "")
    assert run.agent_state == "needs_attention" and agent_spend.REFUSED in run.agent_message and "Nothing was retried or spent" in run.agent_message


async def test_the_default_is_0_and_a_refused_run_is_never_retried(api, db_session, monkeypatch):
    run, studio = await _queued(api, db_session, monkeypatch)
    assert await agent_spend.read(db_session) == (0.0, 0.5, False)
    with pytest.raises(StudioError):
        await agent.build(db_session, studio, NOW)
    assert studio.ingested_at is not None  # settled once: the tick will not hand it to Studio again
    assert await agent.start_due(db_session, DAY, NOW) == 0  # nothing queues a second real run for it


async def test_a_cap_above_what_is_counted_lets_the_real_agent_go(api, db_session, monkeypatch):
    from gtm.modules.content_sequences import v2_specs

    monkeypatch.setitem(v2_specs.SPECS, "real", v2_specs.Spec("real", None, (), legacy=True))  # this test's stand-in agent has a builder entry (an agent with none is refused: see test_gtm_v2_inputs)
    run, studio = await _queued(api, db_session, monkeypatch)
    await _cap(db_session, 5.0)
    payload = await agent.build(db_session, studio, NOW)  # not refused: the payload that would go to Studio
    assert payload["content_run_id"] == str(run.id) and studio.status == "queued" and run.agent_state == "queued"


async def test_when_the_day_is_spent_the_next_real_run_is_refused_and_yesterdays_spend_does_not_count(api, db_session, monkeypatch):
    run, studio = await _queued(api, db_session, monkeypatch)
    await _cap(db_session, 1.0)
    db_session.add(_earlier(run, cost=0.2, started=NOW - timedelta(days=2)))  # another day: not counted
    await db_session.flush()
    assert await agent_spend.refuse(db_session, studio, run, (await agent.run_template.of_run(db_session, run)).seq, NOW) is None  # 0 + 0.5 <= 1.0
    db_session.add(_earlier(run, cost=0.8))  # today: Studio's own dollar figure
    await db_session.flush()
    assert await agent_spend.spent_today(db_session, NOW) == 0.8
    with pytest.raises(StudioError, match="Daily agent spend cap reached"):
        await agent.build(db_session, studio, NOW)
    assert run.agent_state == "needs_attention" and "$1.00 a day" in run.agent_message


async def test_a_run_with_no_dollar_figure_is_counted_at_the_estimate(api, db_session, monkeypatch):
    run, studio = await _queued(api, db_session, monkeypatch)
    await _cap(db_session, 0.9, estimate_usd=0.4)
    db_session.add(_earlier(run))  # no usage: the estimate (0.4) stands in
    await db_session.flush()
    assert await agent_spend.spent_today(db_session, NOW) == 0.4
    with pytest.raises(StudioError):  # 0.4 + 0.4 = 0.8 <= 0.9 is fine, but a second earlier run makes it 1.2
        db_session.add(_earlier(run))
        await db_session.flush()
        await agent.build(db_session, studio, NOW)


async def test_the_in_crm_stub_is_always_allowed_and_never_counted(api, db_session, monkeypatch):
    run, _ = await _slot(api, db_session, monkeypatch, agent_name="stub (test)")  # cap stays 0
    assert await agent.start_due(db_session, DAY, NOW) == 1
    assert run.agent_state == "drafted" and run.piece_id is not None  # the stub answered inside the CRM
    stub = (await db_session.scalars(select(StudioRunRecord))).one()
    assert stub.job_slot == agent_spend.STUB_SLOT
    db_session.add(_earlier(run, cost=9.0, slot=agent_spend.STUB_SLOT))
    await db_session.flush()
    assert await agent_spend.spent_today(db_session, NOW) == 0.0  # a stub row is never counted
    assert await agent_spend.refuse(db_session, stub, run, (await agent.run_template.of_run(db_session, run)).seq, NOW) is None


async def test_a_second_real_run_on_the_same_channel_is_refused_while_one_is_running(api, db_session, monkeypatch):
    run, first = await _queued(api, db_session, monkeypatch)
    await _cap(db_session, 100.0)
    first.status = "running"
    first.started_at = NOW
    second = agent._queue(db_session, run, agent="pipeline", stage="draft", now=NOW, slot=await db_session.get(agent.StudioJobSlotRecord, "marketing.agent.real"))  # type: ignore[arg-type]
    await db_session.flush()
    with pytest.raises(StudioError, match="already in progress on this channel"):
        await agent.build(db_session, second, NOW)
    assert second.status == "failed" and first.status == "running"  # the running one is not touched
    first.status = "succeeded"
    third = agent._queue(db_session, run, agent="pipeline", stage="draft", now=NOW, slot=await db_session.get(agent.StudioJobSlotRecord, "marketing.agent.real"))  # type: ignore[arg-type]
    await db_session.flush()
    assert await agent.build(db_session, third, NOW)  # one finished: the next may go


async def test_an_old_run_whose_channel_flow_is_off_is_untouched_by_the_cap(api, db_session, monkeypatch):
    run, studio = await _queued(api, db_session, monkeypatch)
    await switch_flow(db_session, CHANNEL, False)
    assert await agent_spend.refuse(db_session, studio, run, (await agent.run_template.of_run(db_session, run)).seq, NOW) is None  # cap is 0 and nothing is refused
    assert studio.status == "queued" and run.agent_state == "queued"


async def test_the_admin_row_reads_saves_validates_and_resets(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    first = (await api.get(BASE, headers=ceo)).json()
    assert (first["cap_usd"], first["default_cap_usd"], first["overridden"], first["counted_today_usd"]) == (0, 0, False, 0)
    done = await api.put(BASE, json={"cap_usd": 2.5}, headers=ceo)
    assert done.status_code == 200 and (done.json()["cap_usd"], done.json()["overridden"]) == (2.5, True)
    assert (await load_settings(db_session)).event_sweeps[agent_spend.KEY] == {"daily_usd": 2.5}
    assert await agent_spend.read(db_session) == (2.5, 0.5, True)  # the enforcing reader sees exactly what the screen saved
    for bad, why in ((-1, "below 0"), (20_000, "above"), ("x", "")):
        response = await api.put(BASE, json={"cap_usd": bad}, headers=ceo)
        assert response.status_code == 422 and why in response.text, (bad, response.text)
    assert (await api.get(BASE, headers=ceo)).json()["cap_usd"] == 2.5  # a refused save changed nothing
    reset = await api.delete(BASE, headers=ceo)
    assert reset.status_code == 200 and (reset.json()["cap_usd"], reset.json()["overridden"]) == (0, False)
    assert agent_spend.KEY not in ((await load_settings(db_session)).event_sweeps or {})


async def test_everyone_who_is_not_a_marketing_admin_gets_a_403_on_every_spend_cap_route(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    _, harika = await _person(db_session, "marketing")
    _, plain_head = await _person(db_session, "marketing_head")
    roles = {}
    for role in ("ae", "sdr", "admin", "viewer", "partnerships"):
        roles[role] = {**bearer(token_for(await make_user(db_session, role=role), role)), "X-Workspace": "marketing"}
    partner_ceo = {**bearer(token_for(await make_user(db_session, role="ceo"), "ceo")), "X-Workspace": "partner"}
    for who in (harika, plain_head, partner_ceo, *roles.values()):
        assert (await api.get(BASE, headers=who)).status_code == 403
        assert (await api.put(BASE, json={"cap_usd": 5}, headers=who)).status_code == 403
        assert (await api.delete(BASE, headers=who)).status_code == 403
    assert (await api.get(BASE)).status_code in (401, 403)
    assert agent_spend.KEY not in ((await load_settings(db_session)).event_sweeps or {})
    assert await api.put(BASE, json={"cap_usd": 1}, headers=ceo)  # an admin still can


def test_the_cap_check_is_one_function_for_the_route_and_the_reader():
    assert agent_spend.cap_problem(0) is None and agent_spend.cap_problem(2.5) is None and agent_spend.cap_problem(10_000) is None
    assert all(agent_spend.cap_problem(v) for v in (-0.01, 10_001, True, "5", None, float("nan")))
    assert agent_spend.parse({"daily_usd": -3, "estimate_usd": 0}) == (0.0, 0.5, False)  # anything invalid keeps its default
    assert agent_spend.parse({"daily_usd": 3, "estimate_usd": 0.25}) == (3.0, 0.25, True)
    start, end = agent_spend.day_bounds(datetime(2026, 12, 7, 20, 0))  # 01:30 IST on the 8th
    assert (start, end) == (datetime(2026, 12, 7, 18, 30), datetime(2026, 12, 8, 18, 30))


async def test_only_the_ceo_can_raise_the_cap_above_0_a_named_admin_can_still_read_set_0_and_reset(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    _, raghav = await _person(db_session, "marketing_head", grant=True)  # a named marketing admin
    assert (await api.get(BASE, headers=raghav)).status_code == 200  # may read it
    refused = await api.put(BASE, json={"cap_usd": 5}, headers=raghav)
    assert refused.status_code == 403 and "Only the CEO can allow real agent spend." in refused.text
    assert agent_spend.KEY not in ((await load_settings(db_session)).event_sweeps or {})  # a refused call stored nothing
    assert (await api.put(BASE, json={"cap_usd": 0}, headers=raghav)).status_code == 200  # setting it to 0 is fine
    assert (await api.put(BASE, json={"cap_usd": 5}, headers=ceo)).status_code == 200  # the CEO may raise it
    assert (await agent_spend.read(db_session))[0] == 5.0
    assert (await api.put(BASE, json={"cap_usd": 7}, headers=raghav)).status_code == 403  # not even a smaller raise: above 0 is the CEO's
    assert (await agent_spend.read(db_session))[0] == 5.0
    assert (await api.delete(BASE, headers=raghav)).status_code == 200  # Reset is allowed
    assert (await agent_spend.read(db_session))[0] == 0.0
