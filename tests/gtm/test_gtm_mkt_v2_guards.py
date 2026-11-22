# ruff: noqa: F811
"""HAND C guards for the first real Studio run: what a fail-fast reply costs, a timeout never sends a second paid call, a late success keeps its draft, and a held channel says why.
No Studio call, no paid call, no network: the client is a fake or an httpx mock transport."""
from __future__ import annotations

import json
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from gtm.integrations.studio import StudioClient, StudioError, StudioMaybeSent
from gtm.modules.content.models import ContentPieceEventRecord, ContentPieceRecord
from gtm.modules.content_sequences import agent, agent_spend
from gtm.modules.sourcing import results, runs
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm import studio_answers as fx
from tests.gtm.sourcing_helpers import FakeStudio
from tests.gtm.sourcing_helpers import NOW as SRC_NOW
from tests.gtm.spend_cap_helpers import allow_real_agents
from tests.gtm.test_gtm_agent_spend_cap import _cap, _earlier
from tests.gtm.test_gtm_content_null_sequence_flow import NOW, _queued, duck_seq  # noqa: F401  (duck_seq is a fixture)

WEBHOOK = "https://external.beacon.li/api/v1/webhook/abcd1234/runWorkflow?apiKey=the-secret-key"


# 1. What a run counts at


def _row(**fields) -> StudioRunRecord:
    return StudioRunRecord(job_slot="marketing.agent.real", status="succeeded", started_at=NOW - timedelta(hours=1), request={"content_run_id": "x"}, counts={}, skipped=[], **fields)


def test_a_fail_fast_reply_with_no_agent_calls_counts_nothing():
    assert agent_spend.cost_of(_row(usage={"agent_calls": 0}), 0.5) == 0.0
    assert agent_spend.cost_of(_row(tokens_or_credits={"agent_calls": 0, "tokens": 0}), 0.5) == 0.0


def test_a_real_dollar_figure_wins_and_a_run_that_called_agents_without_one_counts_the_estimate():
    assert agent_spend.cost_of(_row(usage={"agent_calls": 3, "cost_usd": 0.31}), 0.5) == 0.31
    assert agent_spend.cost_of(_row(usage={"agent_calls": 3}), 0.5) == 0.5
    assert agent_spend.cost_of(_row(usage={"tokens": 10}), 0.5) == 0.5  # nothing said: the conservative estimate
    assert agent_spend.cost_of(_row(), 0.5) == 0.5  # still running: the estimate


def test_usage_at_the_top_of_the_envelope_is_read_even_when_the_stored_usage_is_empty():
    envelope = {"status": "failed", "usage": {"agent_calls": 0}, "errors": ["input too large 92093 > 60000"]}
    assert agent_spend.cost_of(_row(output={"crm_run_id": "x", "status": "failed", "output": json.dumps(envelope)}), 0.5) == 0.0  # double-encoded string output
    assert agent_spend.cost_of(_row(output={"crm_run_id": "x", "usage": {"agent_calls": 0}}), 0.5) == 0.0  # top level of the callback
    assert agent_spend.cost_of(_row(output={"crm_run_id": "x", "output": {"usage": {"cost_usd": 0.12, "agent_calls": 1}}}), 0.5) == 0.12


async def test_a_fail_fast_callback_leaves_the_day_at_zero_and_the_channel_free(api, db_session, monkeypatch, duck_seq):
    run, studio = await _queued(api, db_session, monkeypatch)
    await _cap(db_session, 1.0)
    studio.status, studio.started_at = "running", NOW
    envelope = {"contract_version": "1.0", "status": "failed", "usage": {"agent_calls": 0}, "errors": ["field: brief"]}
    await results.receive(db_session, {"crm_run_id": str(studio.id), "status": "failed", "output": json.dumps(envelope)}, NOW + timedelta(minutes=1))
    await db_session.refresh(studio)
    assert studio.status == "failed" and await agent_spend.spent_today(db_session, NOW + timedelta(minutes=2)) == 0.0
    await _cap(db_session, 1.0)
    db_session.add(_earlier(run))  # one more real run today: 0.5 counted, so the next (0.5) still fits a cap of 1.0
    await db_session.flush()
    assert await agent_spend.spent_today(db_session, NOW + timedelta(minutes=2)) == 0.5


# 2. A timeout never sends the same run twice


@pytest.mark.parametrize("failure, maybe", [(httpx.ReadTimeout("slow"), True), (httpx.RemoteProtocolError("dropped"), True), (httpx.ConnectError("refused"), False), (httpx.ConnectTimeout("no route"), False)])
async def test_the_client_says_whether_the_call_may_have_been_accepted(failure, maybe):
    def answer(request: httpx.Request) -> httpx.Response:
        raise failure

    with pytest.raises(StudioError) as caught:
        await StudioClient("https://external.beacon.li", httpx.MockTransport(answer)).trigger_workflow(WEBHOOK, {"data": "{}"})
    assert isinstance(caught.value, StudioMaybeSent) is maybe and "the-secret-key" not in str(caught.value)


@pytest.mark.parametrize("code, maybe", [(504, True), (408, True), (500, False), (404, False)])
async def test_a_gateway_timeout_status_may_have_been_accepted_other_errors_were_not(code, maybe):
    client = StudioClient("https://external.beacon.li", httpx.MockTransport(lambda request: httpx.Response(code)))
    with pytest.raises(StudioError) as caught:
        await client.trigger_workflow(WEBHOOK, {"data": "{}"})
    assert isinstance(caught.value, StudioMaybeSent) is maybe


async def test_after_a_timeout_the_run_waits_for_its_callback_and_is_never_sent_again(db_session):
    studio = FakeStudio()
    studio.fail_start = StudioMaybeSent("Studio couldn't be reached when starting a workflow (ReadTimeout)")
    run = await runs.queue_run(db_session, "M1")
    await runs.tick(db_session, studio, SRC_NOW)
    await db_session.refresh(run)
    assert run.status == "running" and run.started_at == SRC_NOW and run.next_attempt_at is None
    assert "not sent again" in run.error and "ReadTimeout" in run.error
    studio.fail_start = None  # Studio is reachable again: still nothing is re-sent
    for minutes in (1, 3, 15):
        await runs.tick(db_session, studio, SRC_NOW + timedelta(minutes=minutes))
    await db_session.refresh(run)
    assert studio.started == [] and studio.agent_calls == [] and run.status == "running" and run.start_attempts == 0


async def test_a_call_that_never_connected_is_still_retried_as_before(db_session):
    studio = FakeStudio()
    studio.fail_start = StudioError("Studio couldn't be reached when starting a workflow (ConnectError)")
    run = await runs.queue_run(db_session, "M1")
    await runs.tick(db_session, studio, SRC_NOW)
    await db_session.refresh(run)
    assert run.status == "queued" and run.start_attempts == 1 and run.next_attempt_at is not None


async def test_a_timed_out_start_that_never_calls_back_is_closed_by_the_sweeper_with_the_usual_reason(db_session):
    studio = FakeStudio()
    studio.fail_start = StudioMaybeSent("Studio couldn't be reached when starting a workflow (ReadTimeout)")
    run = await runs.queue_run(db_session, "M1")
    await runs.tick(db_session, studio, SRC_NOW)
    await runs.tick(db_session, studio, SRC_NOW + timedelta(hours=5))
    await db_session.refresh(run)
    assert run.status == "no_result" and "No result within" in run.error


# 3. A late success keeps its draft


async def _timed_out(api, db_session, monkeypatch):
    run, studio = await _queued(api, db_session, monkeypatch)
    await allow_real_agents(db_session)
    studio.status, studio.started_at = "running", NOW
    gave_up = NOW + timedelta(minutes=31)
    await runs._check_time(db_session, studio, gave_up)  # the sweeper: no result within 30 minutes
    assert studio.status == "no_result" and run.agent_state == "needs_attention"
    return run, studio, gave_up


async def test_a_good_answer_after_the_sweeper_keeps_the_draft_and_says_it_came_late(api, db_session, monkeypatch, duck_seq):
    run, studio, gave_up = await _timed_out(api, db_session, monkeypatch)
    body = {"crm_run_id": str(studio.id), "status": "succeeded", "output": fx.as_string(fx.GOOD_V10)}
    assert (await results.receive(db_session, body, gave_up + timedelta(minutes=5)))["ok"] is True
    await db_session.refresh(studio)
    assert studio.status == "succeeded" and run.agent_state == "drafted" and run.agent_message.startswith("Late draft: ")
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    assert piece.title == "Closing the handover gap" and piece.body.startswith("Implementation teams")  # the paid draft is kept
    said = [c.body for c in (await db_session.scalars(select(ContentPieceEventRecord).where(ContentPieceEventRecord.piece_id == piece.id))).all()]
    assert any(text.startswith("This draft arrived late: Studio answered at ") and "IST" in text for text in said)
    assert len((await db_session.scalars(select(StudioRunRecord))).all()) == 1  # nothing was retried or re-queued


async def test_the_same_late_answer_twice_changes_nothing_the_second_time(api, db_session, monkeypatch, duck_seq):
    run, studio, gave_up = await _timed_out(api, db_session, monkeypatch)
    body = {"crm_run_id": str(studio.id), "status": "succeeded", "output": fx.as_string(fx.GOOD_V10)}
    await results.receive(db_session, body, gave_up + timedelta(minutes=5))
    assert (await results.receive(db_session, body, gave_up + timedelta(minutes=6)))["duplicate"] is True
    events = (await db_session.scalars(select(ContentPieceEventRecord).where(ContentPieceEventRecord.piece_id == run.piece_id))).all()
    assert len([c for c in events if c.body.startswith("This draft arrived late")]) == 1


async def test_a_late_failure_or_an_unreadable_late_answer_is_not_dressed_up_as_a_draft(api, db_session, monkeypatch, duck_seq):
    run, studio, gave_up = await _timed_out(api, db_session, monkeypatch)
    await results.receive(db_session, {"crm_run_id": str(studio.id), "status": "failed", "error": "model error", "output": "{}"}, gave_up + timedelta(minutes=5))
    assert run.agent_state == "needs_attention" and not (run.agent_message or "").startswith("Late draft")


async def test_a_success_on_time_is_not_marked_late(api, db_session, monkeypatch, duck_seq):
    run, studio = await _queued(api, db_session, monkeypatch)
    studio.status, studio.started_at = "running", NOW
    await results.receive(db_session, {"crm_run_id": str(studio.id), "status": "succeeded", "output": fx.as_string(fx.GOOD_V10)}, NOW + timedelta(minutes=3))
    assert run.agent_state == "drafted" and not run.agent_message.startswith("Late draft")


# 4. A held channel says why


async def test_a_busy_channel_names_the_blocking_run_its_age_and_when_it_frees(api, db_session, monkeypatch, duck_seq):
    run, first = await _queued(api, db_session, monkeypatch)
    await _cap(db_session, 100.0)
    first.status, first.started_at = "running", NOW - timedelta(minutes=12)
    second = agent._queue(db_session, run, agent="pipeline", stage="draft", now=NOW, slot=await db_session.get(agent.StudioJobSlotRecord, "marketing.agent.real"))  # type: ignore[arg-type]
    await db_session.flush()
    with pytest.raises(StudioError) as caught:
        await agent.build(db_session, second, NOW)
    said = str(caught.value)
    assert agent_spend.BUSY in said and str(first.id)[:8] in said and "real" in said
    assert "started 12 min ago" in said and "14:48 IST" in said and "30 min after it started" in said  # 08:48 UTC + 30 min = 09:18 UTC = 14:48 IST
    assert "Nothing was sent to Studio" in run.agent_message and "14:48 IST" in run.agent_message  # shown on the step, not only in the log
