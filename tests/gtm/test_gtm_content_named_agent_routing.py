"""S3: a NAMED agent's slot (marketing.agent.<name>) reaches the content agent's build and finish through the Studio tick, for every stage of a new-flow run: draft, redraft, recheck, package. A FAKE Studio runner records what
would be sent: no network, no real agent, nothing paid. A stage with no agent named on the template is refused (never today's pipeline slot). The spend-cap hook sits on runs._start, which every run here goes through."""
from __future__ import annotations

import json
from datetime import date, datetime

import pytest
from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences import agent, agent_binding, agent_spend, package_again, recheck, redraft
from gtm.modules.content_sequences import run_template
from gtm.modules.marketing_plan import channel_template
from gtm.modules.sourcing import runs, runs_marketing
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.secrets import seal
from tests.gtm import studio_answers as fx
from tests.gtm.test_gtm_content_channel_slot_e2e import _channel_slot
from tests.gtm.test_gtm_content_sequence_agent import _slots

NOW = datetime(2026, 12, 8, 9)
AGENTS = (("real", "draft"), ("chk", "checker"), ("pkg", "package"))

@pytest.fixture(autouse=True)
def _builders(monkeypatch):
    from gtm.modules.content_sequences import v2_specs

    for name in ("real", "chk", "pkg"):  # the tests' stand-in agents have a builder entry (an agent with none is refused: test_gtm_v2_inputs)
        monkeypatch.setitem(v2_specs.SPECS, name, v2_specs.Spec(name, None, (), legacy=True))


STEPS = [{"kind": "theme_request"}, {"kind": "agent", "studio_agent": "real", "agent_action": "draft"}, {"kind": "agent", "studio_agent": "chk", "agent_action": "checker"}, {"kind": "agent", "studio_agent": "pkg", "agent_action": "package"}, {"kind": "review"}]


class FakeStudio:
    """Records the calls the tick would make; answers nothing (the answers are fed to runs.finish by hand)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def trigger_workflow(self, url: str, body: dict) -> None:
        self.calls.append((url, json.loads(body["data"])))

    async def run_agent(self, *args, **kwargs) -> None:  # pragma: no cover - the named slots here are workflow slots
        raise AssertionError("no agent call expected")


async def _ready(session, monkeypatch, steps=STEPS):
    monkeypatch.setattr(channel_template, "STUDIO_AGENTS", tuple((n, n) for n, _ in AGENTS))
    for name, _ in AGENTS:
        session.add(StudioJobSlotRecord(key=f"{agent_binding.SLOT_PREFIX}{name}", kind="workflow", enabled=True, webhook_sealed=seal(f"https://studio.test/{name}"), schedule=""))
    owner, approver, row, run = await _channel_slot(session)
    row.setup = {**row.setup, "template": {**row.setup["template"], "steps": steps}, "sections": {"Content template": {"voice": "founder", "checker": "long"}}}
    await _slots(session)
    settings = await agent.load_settings(session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), agent.SWITCH_KEY: True, agent_spend.KEY: {"daily_usd": 1000, "estimate_usd": 0.5}}  # the spend cap is above 0, or a named agent's run is refused before anything is sent
    await session.flush()
    return run


async def _tick(session, fake: FakeStudio, studio: StudioRunRecord):
    for row in (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.status == "running", StudioRunRecord.id != studio.id))).all():
        row.status = "succeeded"  # one real run in flight per channel: the earlier stage has finished
    await session.flush()
    await runs._start(session, studio, fake, NOW)  # the tick's own start: builds through the routed builder, then calls the (fake) Studio


async def _last(session) -> StudioRunRecord:
    return (await session.scalars(select(StudioRunRecord).order_by(StudioRunRecord.queued_at.desc()).limit(1))).one()


async def test_every_stage_runs_on_the_agent_its_template_names_and_is_built_and_finished_by_the_content_agent(db_session, monkeypatch):
    run = await _ready(db_session, monkeypatch)
    fake = FakeStudio()
    # DRAFT: queued on the draft agent's slot, built with the S0 envelope version, the voice and the stage
    assert await agent.start_due(db_session, date(2026, 12, 8), NOW) == 1
    studio = await _last(db_session)
    assert studio.job_slot == "marketing.agent.real" and studio.request["stage"] == "draft"
    await _tick(db_session, fake, studio)
    url, sent = fake.calls[-1]
    assert url == "https://studio.test/real" and studio.status == "running"
    assert (sent["run_type"], sent["stage"], sent["content_run_id"], sent["nothing_is_sent"]) == ("content_sequence", "draft", str(run.id), True)
    assert sent["contract_version"] == "1.0" and sent["studio_agent"] == "real" and sent.get("voice_style") == "founder" and sent.get("checker") == "long"
    await runs.finish(db_session, studio, status="succeeded", output=fx.GOOD_ENVELOPE, error=None, now=NOW)  # finished by content_agent.finish, through the S0 contract
    await db_session.flush()
    await db_session.refresh(run)
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    assert run.agent_state == "drafted" and piece.body.strip(), run.agent_message
    # RECHECK: the checker agent's slot, the recheck stage
    started = await recheck.start(db_session, piece, run, why="after_edit", now=NOW)
    assert started.job_slot == "marketing.agent.chk" and started.request["stage"] == "recheck" and started.request["studio_agent"] == "chk"
    await _tick(db_session, fake, started)
    assert fake.calls[-1][0] == "https://studio.test/chk" and fake.calls[-1][1]["stage"] == "recheck"
    # REDRAFT: back on the draft agent
    run.agent_state = "drafted"
    why = await redraft.start(db_session, (await run_template.of_run(db_session, run)).seq, run, (await run_template.of_run(db_session, run)).steps, NOW)
    assert why is None
    redone = await _last(db_session)
    assert redone.job_slot == "marketing.agent.real" and redone.request.get("redraft") is True
    await _tick(db_session, fake, redone)
    assert fake.calls[-1][0] == "https://studio.test/real"
    # PACKAGE: approved piece, the package agent's slot (first run and again)
    run.agent_state, piece.status = "drafted", "approved"
    await agent.start_package(db_session, piece, NOW)
    packaged = await _last(db_session)
    assert packaged.job_slot == "marketing.agent.pkg" and packaged.request["stage"] == "package"
    await _tick(db_session, fake, packaged)
    assert fake.calls[-1][0] == "https://studio.test/pkg" and fake.calls[-1][1]["stage"] == "package"
    await runs.finish(db_session, packaged, status="succeeded", output={"status": "succeeded", "package": {"text": "framer payload"}}, error=None, now=NOW)
    await db_session.flush()
    await db_session.refresh(run)
    assert run.agent_state == "packaged"
    run.agent_state = "package_failed"
    assert await package_again.start(db_session, (await run_template.of_run(db_session, run)).seq, run, (await run_template.of_run(db_session, run)).steps, NOW) is None
    assert (await _last(db_session)).job_slot == "marketing.agent.pkg"
    # CLEAN FLOW: across all of those stages not one run touched today's paid pipeline slots
    assert {r.job_slot for r in (await db_session.scalars(select(StudioRunRecord))).all()}.isdisjoint(set(agent.SLOTS.values()))


@pytest.mark.parametrize("answer, reason", [(fx.TRUNCATED, "output was cut off"), (fx.EMPTY_BODY, "no draft text"), (fx.MALFORMED, "could not be read")])
async def test_a_bad_answer_through_the_routed_finish_is_needs_attention(db_session, monkeypatch, answer, reason):
    run = await _ready(db_session, monkeypatch)
    assert await agent.start_due(db_session, date(2026, 12, 8), NOW) == 1
    studio = await _last(db_session)
    await _tick(db_session, FakeStudio(), studio)
    await runs.finish(db_session, studio, status="succeeded", output=fx.as_string(answer) if isinstance(answer, dict) else answer, error=None, now=NOW)
    await db_session.flush()
    await db_session.refresh(run)
    assert run.agent_state == "needs_attention" and reason in (run.agent_message or "")


async def test_a_stage_with_no_agent_named_is_refused_and_never_uses_todays_pipeline_slot(db_session, monkeypatch):
    run = await _ready(db_session, monkeypatch, steps=[{"kind": "theme_request"}, {"kind": "agent", "studio_agent": "real", "agent_action": "draft"}, {"kind": "review"}])  # no checker, no package agent
    assert await agent.start_due(db_session, date(2026, 12, 8), NOW) == 1
    studio = await _last(db_session)
    await runs.finish(db_session, studio, status="succeeded", output=fx.GOOD_ENVELOPE, error=None, now=NOW)
    await db_session.flush()
    await db_session.refresh(run)
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    before = len((await db_session.scalars(select(StudioRunRecord))).all())
    assert await recheck.why_not(db_session, piece, run, NOW) is not None  # refused: the check cannot start
    run.agent_state, piece.status = "drafted", "approved"
    await agent.start_package(db_session, piece, NOW)
    assert len((await db_session.scalars(select(StudioRunRecord))).all()) == before  # nothing queued, on any slot
    assert "Pick the agent for this step first" in (run.agent_message or "") or "Not packaged" in (run.agent_message or "")


def test_any_marketing_agent_slot_is_routed_generically_with_no_name_in_code():
    assert runs_marketing.is_named("marketing.agent.anything-configured-in-the-crm") and not runs_marketing.is_named("marketing.content_pipeline") and not runs_marketing.is_named(agent_binding.STUB_SLOT)
    key = "marketing.agent.some-new-agent"
    assert runs_marketing.builders_for(key)[key] is agent and runs_marketing.finishers_for(key)[key] is agent.finish
    assert key not in runs_marketing.BUILDERS and key not in runs_marketing.FINISH  # nothing per name is registered
    assert runs_marketing.builders_for("marketing.content_pipeline") is runs_marketing.BUILDERS  # any other slot: exactly what it was
