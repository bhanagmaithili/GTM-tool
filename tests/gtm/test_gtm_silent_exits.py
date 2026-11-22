"""The new flow's silent exits (NEWFLOW-REFUSAL-AUDIT-22NOV, backend items), on a REAL named-agent binding (slots marketing.agent.real / chk / pkg, a fake Studio): a run refused or never started, a failed re-check, a refused re-check before review, an approval with no run to package, and a fallback for a channel type with no written contract each say why on the piece's History."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select

from gtm.integrations.studio import StudioNotConnected
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences import agent, agent_silent, agent_spend, recheck, run_template
from gtm.modules.sourcing import runs
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm import studio_answers as fx
from tests.gtm.test_gtm_content_named_agent_routing import NOW, FakeStudio, _builders, _last, _ready, _tick  # noqa: F401  (_builders is the autouse fixture)


async def _history(session, piece_id) -> list[str]:
    return [e.body or "" for e in (await session.scalars(select(Event).where(Event.piece_id == piece_id))).all()]


async def _drafted(db_session, monkeypatch):
    run = await _ready(db_session, monkeypatch)
    assert await agent.start_due(db_session, date(2026, 12, 8), NOW) == 1
    studio = await _last(db_session)
    await _tick(db_session, FakeStudio(), studio)
    await runs.finish(db_session, studio, status="succeeded", output=fx.GOOD_ENVELOPE, error=None, now=NOW)
    await db_session.flush()
    await db_session.refresh(run)
    return run, await db_session.get(ContentPieceRecord, run.piece_id)


class NoWebhook(FakeStudio):
    async def trigger_workflow(self, url, body):
        raise StudioNotConnected("The marketing.agent.real job has no webhook. An admin can add it in Settings.")


async def test_a_real_run_that_never_starts_leaves_the_run_failed_with_the_reason_on_the_piece(db_session, monkeypatch):
    run = await _ready(db_session, monkeypatch)
    assert await agent.start_due(db_session, date(2026, 12, 8), NOW) == 1
    studio = await _last(db_session)
    await runs._start(db_session, studio, NoWebhook(), NOW)  # the call cannot be made: failed_to_start
    await db_session.flush()
    await db_session.refresh(run)
    assert studio.status == "failed_to_start" and run.agent_state in ("needs_attention", "failed") and "no webhook" in (run.agent_message or "")  # before: the run stayed 'queued' forever, the reason only on studio.error
    assert any("no webhook" in line for line in await _history(db_session, run.piece_id))


async def test_a_failed_recheck_says_the_real_reason_not_that_the_checker_is_not_ready(db_session, monkeypatch):
    run, piece = await _drafted(db_session, monkeypatch)
    started = await recheck.start(db_session, piece, run, why="after_edit", now=NOW)
    await recheck.finish_recheck(db_session, started, status="failed", output=None, error="Daily agent spend cap reached ($1,000.00 a day).", now=NOW)
    said = await _history(db_session, piece.id)
    assert any("spend cap reached" in line and "did not finish" in line for line in said) and not any(line == recheck.NOT_READY for line in said)


async def test_a_refused_recheck_before_review_is_said_on_the_piece(db_session, monkeypatch):
    run, piece = await _drafted(db_session, monkeypatch)
    piece.check_verdict, piece.check_raw = "pass", {"_crm": {"body_sha": "old-text"}}  # checked once, edited since: stale
    slot = await db_session.get(StudioJobSlotRecord, "marketing.agent.chk")
    slot.enabled = False  # the checker's slot is switched off: the re-check is refused
    await db_session.flush()
    await recheck.before_review(db_session, piece, NOW)
    await db_session.flush()
    assert any(line.startswith("Not re-checked before review:") for line in await _history(db_session, piece.id))  # before: nothing was written


async def test_approving_a_piece_whose_agent_run_is_in_needs_attention_says_it_was_not_packaged(db_session, monkeypatch):
    run, piece = await _drafted(db_session, monkeypatch)
    run.agent_state, run.agent_message = "needs_attention", "Needs attention: the draft had no title."
    piece.status = "approved"
    await agent.start_package(db_session, piece, NOW)
    await db_session.flush()
    assert any("Approved. Not packaged" in line and "needs_attention" in line for line in await _history(db_session, piece.id))  # before: returned in silence


async def test_a_channel_type_with_no_written_contract_writes_its_failure_on_the_piece(db_session, monkeypatch):
    run, piece = await _drafted(db_session, monkeypatch)
    tpl = await run_template.of_run(db_session, run)
    await agent_silent.fallback(db_session, tpl.seq, run, tpl.steps, "Daily agent spend cap reached ($1,000.00 a day). Nothing was sent to Studio.", NOW)
    await db_session.flush()
    assert run.agent_state == "failed" and any("Not drafted by the agent: Daily agent spend cap reached" in line for line in await _history(db_session, piece.id))  # before: run message and task note only


async def test_a_package_refused_before_studio_leaves_the_run_package_failed_with_the_reason_and_the_button(db_session, monkeypatch):
    run, piece = await _drafted(db_session, monkeypatch)
    piece.status = "approved"
    run.agent_state = "drafted"
    await agent.start_package(db_session, piece, NOW)  # the package run is queued on the package agent's slot
    studio = next(r for r in (await db_session.scalars(select(StudioRunRecord).order_by(StudioRunRecord.queued_at.desc(), StudioRunRecord.id.desc()))).all() if (r.request or {}).get("stage") == "package")  # by stage: the draft and package rows share the fixed time NOW, so "newest" was arbitrary (xdist flake)
    assert studio.request["stage"] == "package" and run.agent_state == "package_queued"
    studio.status, studio.error = "failed", "Not sent to Studio: set the call-to-action link for this channel first. Nothing was spent."  # refused at build time (the LinkedIn page case): the reason is only on the Studio row
    await agent_silent.settle_failed_start(db_session, studio, NOW)
    await db_session.flush()
    from gtm.modules.content_sequences import package_state

    assert run.agent_state == "package_failed" and package_state.not_packaged(run)  # before: left 'package_queued' for good
    assert any("call-to-action link" in line for line in await _history(db_session, piece.id))
    assert "call-to-action link" in (run.agent_message or "")


async def test_a_real_v2_draft_starts_the_template_check_by_itself_once(db_session, monkeypatch):
    from gtm.modules.content_sequences import recheck as rc

    run, piece = await _drafted(db_session, monkeypatch)
    checks = [r for r in (await db_session.scalars(select(StudioRunRecord))).all() if (r.request or {}).get("stage") == "recheck"]
    assert len(checks) == 1 and checks[0].job_slot == "marketing.agent.chk" and checks[0].request["why"] == "after_draft" and checks[0].request["piece_id"] == str(piece.id)  # before: nothing started, 'Checker: not run yet' until a person pressed Re-check
    assert rc.WHY["after_draft"] == "Checked after the draft"


async def test_the_package_of_an_approved_piece_waits_for_a_running_check_and_starts_when_it_is_done(db_session, monkeypatch):
    run, piece = await _drafted(db_session, monkeypatch)
    check = [r for r in (await db_session.scalars(select(StudioRunRecord))).all() if (r.request or {}).get("stage") == "recheck"][0]
    check.status, check.started_at = "running", NOW  # 'Re-checked before review' is still in flight when the approval lands
    piece.status = "approved"
    await agent.start_package(db_session, piece, NOW)
    await db_session.flush()
    package = next(r for r in (await db_session.scalars(select(StudioRunRecord).order_by(StudioRunRecord.queued_at.desc(), StudioRunRecord.id.desc()))).all() if (r.request or {}).get("stage") == "package")  # by stage: the check and package rows share the fixed time NOW, so newest-first was arbitrary (xdist flake, train 645)
    assert package.request["stage"] == "package" and run.agent_state == "package_queued"
    assert await agent_spend.refuse_named(db_session, package, NOW) is True  # not sent, not failed
    await agent_spend.refuse_named(db_session, package, NOW)  # the next tick: still waiting, still one line
    await db_session.flush()
    assert package.status == "queued" and run.agent_state == "package_queued" and run.agent_message == "Packaging waits for the check to finish."  # before: failed with 'Another agent run is already in progress'
    assert len([line for line in await _history(db_session, piece.id) if "Packaging waits for the check to finish" in line]) == 1
    check.status = "succeeded"  # the check lands
    await db_session.flush()
    assert await agent_spend.refuse_named(db_session, package, NOW) is False  # the package may start now (same gates and cap)


async def test_a_draft_that_could_never_be_checked_is_not_started_the_check_needs_proof_points(db_session, monkeypatch):
    from gtm.modules.content_sequences import run_template, v2_inputs
    from tests.gtm.test_gtm_content_named_agent_routing import STEPS

    steps = [{**s, "studio_agent": "checker-short-formats"} if s.get("agent_action") == "checker" else s for s in STEPS]
    run = await _ready(db_session, monkeypatch, steps=steps)
    run.brief = {"topic": "t", "reader": "VP", "angle": "How-to"}  # no proof point: the draft would run and the check would refuse
    seq = (await run_template.of_run(db_session, run)).seq
    gap = await v2_inputs.check_gap(db_session, seq, run)
    assert gap and "brief.proof_points" in gap and run.agent_state == "waiting" and "Nothing was spent" in run.agent_message
    run.brief, run.agent_state = {**run.brief, "proof_points": ["Case study"]}, None
    assert await v2_inputs.check_gap(db_session, seq, run) is None  # with one, the draft may start
