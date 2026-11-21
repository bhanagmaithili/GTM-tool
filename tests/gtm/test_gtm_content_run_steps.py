"""Flexible steps, slice 1 (Marketing Phase 1, track H): a run made on a new-flow channel has its own copy of the steps (order, on/off, label). The join is a no-op for every other run, a
switched-off step is skipped everywhere and never starts an agent run, nothing is sent, and nobody outside Marketing can read or change it."""
from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import date
from types import SimpleNamespace

from sqlalchemy import select, text

from gtm.modules.content_sequences import agent, run_steps, runner
from gtm.modules.content_sequences import next_action as na
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

BASE = "/api/v2/content-sequences"
MARKETING = {workspace.HEADER: "marketing"}
HARIKA, RAGHAV, VINAY = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
NAMES = {HARIKA: "Harika", RAGHAV: "Raghav", VINAY: "Vinay"}
TODAY = date(2026, 11, 20)


def _seq():
    return Sequence(id=uuid.uuid4(), name="Blog articles", piece_kind="blog_article", owner_id=HARIKA, status="approved", rhythm="weekly", start_date=date(2026, 11, 16))


def _template(seq):
    kinds = [("theme_request", None, None, 0), ("agent", "pipeline", None, 1), ("approve", None, RAGHAV, 2), ("publish", None, VINAY, 3)]
    return [Step(id=uuid.uuid4(), sequence_id=seq.id, position=i, kind=k, agent=a, user_id=u, offset_days=d) for i, (k, a, u, d) in enumerate(kinds)]


def _rows(template, per=None):
    per = per or {}
    return [SimpleNamespace(id=uuid.uuid4(), step_id=t.id, position=i, enabled=per.get(i, {}).get("enabled", True), kind=t.kind, label=per.get(i, {}).get("label", t.label), user_id=t.user_id, offset_days=t.offset_days, channel=None, approver_id=None, agent=t.agent) for i, t in enumerate(template)]


def _facts(seq, steps, run, piece=None, tasks_=None):
    return na.Facts(seq=seq, steps=steps, run=run, piece=piece, tasks=tasks_ or {}, names=NAMES, today=TODAY)


def _run(seq, **over):
    return Run(**{"id": uuid.uuid4(), "sequence_id": seq.id, "period_start": date(2026, 11, 18), "agent_state": None, **over})


def test_with_no_rows_the_join_is_a_no_op_and_an_old_run_resolves_exactly_as_before():
    seq = _seq()
    template = _template(seq)
    assert run_steps.effective(template, None) is template and run_steps.effective(template, []) is template  # the very same list: nothing about an old run can change
    task = {template[0].id: na.OpenTask(uuid.uuid4(), date(2026, 11, 17), HARIKA)}
    for state in (None, "waiting", "drafted"):
        run = _run(seq, theme="x", agent_state=state)
        piece = SimpleNamespace(id=uuid.uuid4(), status="in_review", owner_id=RAGHAV, approver_id=RAGHAV, author_id=HARIKA, publish_state="none", check_verdict=None, check_issues=None) if state == "drafted" else None
        before = asdict(na.resolve(_facts(seq, template, run, piece, task)))
        assert asdict(na.resolve(_facts(seq, run_steps.effective(template, None), run, piece, task))) == before


def test_reorder_switch_off_and_a_custom_label_change_what_every_screen_reads():
    seq = _seq()
    template = _template(seq)
    off = run_steps.effective(template, _rows(template, {1: {"enabled": False}}))
    assert [s.kind for s in off] == ["theme_request", "approve", "publish"] and [s.position for s in off] == [0, 1, 2]  # the agent step is skipped and the rest renumbered
    res = na.resolve(_facts(seq, off, _run(seq, theme="x", agent_state=None), None, {}))
    assert len(res.states) == 3  # the progress strip has three steps, not four
    rows = _rows(template)
    rows[2].position, rows[3].position = 3, 2  # publish before approve
    assert [s.kind for s in run_steps.effective(template, rows)] == ["theme_request", "agent", "publish", "approve"]
    named = run_steps.effective(template, _rows(template, {2: {"label": "Raghav signs off"}}))
    assert na.plain_step(named[2]) == "Raghav signs off" and na.plain_step(template[2]) == "Approve"
    assert [s.id for s in off] == [template[0].id, template[2].id, template[3].id]  # tasks stay keyed on the template step id


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


STEPS = [{"kind": "theme_request", "label": "Give the theme", "offset_days": 0}, {"kind": "agent", "label": "Draft the post", "offset_days": 1, "agent": "pipeline"}, {"kind": "review", "offset_days": 2}, {"kind": "publish", "offset_days": 3}]


async def _approved(api, db_session):
    owner, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    made = await api.post(BASE, headers=mine, json={"name": "Weekly post", "channel": "LinkedIn company page", "start_date": "2026-11-16", "approver_id": str(approver), "persona": "Head of Implementation", "motion": "M2 - mid-market, Tier 1"})
    sid = made.json()["id"]
    await api.put(f"{BASE}/{sid}/steps", headers=mine, json=[{**s, "user_id": str(owner)} for s in STEPS])
    await api.post(f"{BASE}/{sid}/submit", headers=mine)
    await api.post(f"{BASE}/{sid}/approve", headers=theirs)
    admin = await make_user(db_session, role="admin")
    await api.put(f"{BASE}/settings", headers={**bearer(token_for(admin, "admin")), **MARKETING}, json={"runner_on": True})
    return sid, mine


async def _open_keys(session, run_id):
    return {k for (k,) in (await session.execute(select(tasks.c.system_key).where(tasks.c.status == "open", tasks.c.system_key.like(f"content_run:{run_id}:%")))).all()}


async def test_an_old_channel_run_gets_no_copy_and_the_endpoint_says_so(api, db_session):
    sid, mine = await _approved(api, db_session)
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    run = (await db_session.scalars(select(Run))).first()
    assert (await db_session.scalars(select(RunStep).where(RunStep.run_id == run.id))).first() is None
    got = (await api.get(f"{BASE}/runs/{run.id}/steps", headers=mine)).json()
    assert got["editable"] is False and got["steps"] == []
    assert (await api.put(f"{BASE}/runs/{run.id}/steps", headers=mine, json={"steps": []})).status_code == 409


async def test_a_new_flow_run_copies_the_template_and_off_closes_the_task_on_brings_it_back_and_an_off_agent_never_starts(api, db_session, monkeypatch):
    async def on(session, seq):
        return True

    monkeypatch.setattr(run_steps, "new_flow_on", on)
    sid, mine = await _approved(api, db_session)
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    run = (await db_session.scalars(select(Run))).first()
    got = (await api.get(f"{BASE}/runs/{run.id}/steps", headers=mine)).json()
    assert got["editable"] is True and [s["kind"] for s in got["steps"]] == ["theme_request", "agent", "review", "publish"] and all(s["enabled"] for s in got["steps"])
    keys_before = await _open_keys(db_session, run.id)
    assert len(keys_before) >= 1
    ids = {s["kind"]: s["id"] for s in got["steps"]}
    change = {"steps": [{"id": ids[k], "enabled": k != "agent", **({"label": "Check the page"} if k == "review" else {})} for k in ("theme_request", "agent", "review", "publish")]}
    put = (await api.put(f"{BASE}/runs/{run.id}/steps", headers=mine, json=change)).json()
    assert [s["enabled"] for s in put["steps"]] == [True, False, True, True] and put["steps"][2]["plain_label"] == "Check the page"
    assert len(await _open_keys(db_session, run.id)) < len(keys_before)  # the switched-off step's task is closed
    steps_now = await run_steps.steps_for(db_session, run.sequence_id, run)
    assert agent.agent_step(steps_now) is None
    assert await agent.start_draft(db_session, await db_session.get(Sequence, run.sequence_id), run, steps_now, __import__("datetime").datetime(2026, 11, 20)) == "This sequence has no agent Draft step."
    assert run.agent_state in (None, "waiting")  # nothing was queued: an off step never starts a paid run
    again = {"steps": [{"id": ids[k], "enabled": True} for k in ("theme_request", "agent", "review", "publish")]}
    assert [s["enabled"] for s in (await api.put(f"{BASE}/runs/{run.id}/steps", headers=mine, json=again)).json()["steps"]] == [True] * 4
    assert await _open_keys(db_session, run.id) == keys_before  # switching it back on brought its task back
    assert (await api.put(f"{BASE}/runs/{run.id}/steps", headers=mine, json={"steps": again["steps"][:2]})).status_code == 409  # every step must be listed once


async def test_nobody_outside_marketing_can_read_or_change_a_runs_steps_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    run_id = uuid.uuid4()
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [await api.get(f"{BASE}/runs/{run_id}/steps", headers=headers), await api.put(f"{BASE}/runs/{run_id}/steps", headers=headers, json={"steps": []})]
            assert [c.status_code for c in calls] == [403, 403], (role, headers.get(workspace.HEADER))
    assert (await api.get(f"{BASE}/runs/{run_id}/steps", headers=mine)).status_code == 404


async def test_a_slot_run_made_ahead_on_a_new_flow_channel_gets_its_step_rows_and_an_old_channel_gets_none(db_session):
    from gtm.modules.content_plan import slots
    from gtm.platform.types import utc_now_naive
    from tests.gtm.test_gtm_content_plan_slots import MON, _channel, _runs

    seq = await _channel(db_session, steps=True)  # the channel is ON for the new flow and has one agent step
    assert await slots.create_ahead(db_session, MON, utc_now_naive())
    made = await _runs(db_session, seq)
    assert len(made) == 4
    for run in made:
        rows = (await db_session.scalars(select(RunStep).where(RunStep.run_id == run.id))).all()
        assert [(r.kind, r.agent, r.enabled, r.position) for r in rows] == [("agent", "pipeline", True, 0)]
    again = await slots.create_ahead(db_session, MON, utc_now_naive())
    assert all(line["created"] == 0 for line in again)  # a second pass makes no second slot and no second copy
    assert len((await db_session.scalars(select(RunStep))).all()) == 4
    steps = await run_steps.steps_for(db_session, seq.id, made[0])
    assert [s.kind for s in steps] == ["agent"] and agent.agent_step(steps) is not None  # a copy on, nothing switched off: the agent step is still the agent step


async def test_a_slot_run_on_an_old_channel_gets_no_copy(db_session):
    from gtm.modules.content_plan import slots
    from gtm.platform.types import utc_now_naive
    from tests.gtm.test_gtm_content_plan_slots import MON, _channel, _runs

    seq = await _channel(db_session, steps=True, on=False)
    assert await slots.create_ahead(db_session, MON, utc_now_naive()) == [] and await _runs(db_session, seq) == []
    assert (await db_session.scalars(select(RunStep))).first() is None
    template = await run_steps.steps_for(db_session, seq.id, None)
    assert run_steps.effective(template, None) is template  # the join is still a no-op
