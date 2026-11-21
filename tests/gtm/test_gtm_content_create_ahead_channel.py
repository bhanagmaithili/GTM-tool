"""Marketing S2: slots from a new-flow channel's own template (sequence_id NULL, channel_key set), and migration 911. Nothing sent, posted or paid."""

from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import select, text

from gtm.modules.content_plan import channel_flow, flag, slots
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_content_plan_research import CHANNEL, switch_flow
from tests.gtm.test_gtm_content_plan_slots import GOAL, MON, _channel, _runs

KEY = flag.norm(CHANNEL)


def _steps():
    return [
        Step(id=uuid.uuid4(), sequence_id=None, position=i, kind=k, offset_days=0)
        for i, k in enumerate(("theme", "agent"))
    ]


async def _set_up_channel(db_session):
    row = await switch_flow(db_session, CHANNEL, True)
    row.state, row.setup = "on_track", {"sections": {"Output goal and schedule": GOAL}}
    await db_session.commit()


async def _channel_slots(db_session):
    return list(
        (
            await db_session.scalars(
                select(Run).where(Run.sequence_id.is_(None), Run.channel_key == KEY).order_by(Run.publish_on)
            )
        ).all()
    )


def _patch(monkeypatch, *, template, ready):
    async def tpl(session, channel):
        return template

    async def rdy(session, channel):
        return (ready, "" if ready else "Setup is incomplete.")

    monkeypatch.setattr(channel_flow, "template_steps", tpl)
    monkeypatch.setattr(channel_flow, "is_ready", rdy)


async def test_a_channel_with_a_template_gets_channel_slots_once_with_its_steps_snapshotted(db_session, monkeypatch):
    await _set_up_channel(db_session)
    _patch(monkeypatch, template=_steps(), ready=True)
    first = await slots.create_ahead(db_session, MON, utc_now_naive())
    await db_session.commit()
    assert first[0]["created"] == 4
    made = await _channel_slots(db_session)
    assert [r.publish_on for r in made][:2] == sorted(r.publish_on for r in made)[:2] and all(
        r.slot_state == "to_plan" and r.agent_state is None and r.piece_id is None for r in made
    )
    steps = (
        await db_session.scalars(select(RunStep).where(RunStep.run_id == made[0].id).order_by(RunStep.position))
    ).all()
    assert [s.kind for s in steps] == ["theme", "agent"]
    again = await slots.create_ahead(db_session, MON, utc_now_naive())
    assert again[0]["created"] == 0 and len(await _channel_slots(db_session)) == 4


async def test_a_template_channel_that_is_not_ready_makes_nothing_and_does_not_fall_back_to_a_sequence(
    db_session, monkeypatch
):
    seq = await _channel(db_session)  # an approved sequence exists too
    _patch(monkeypatch, template=_steps(), ready=False)
    out = await slots.create_ahead(db_session, MON, utc_now_naive())
    assert out[0]["created"] == 0 and "not set up" in out[0]["note"] and "Setup is incomplete." in out[0]["note"]
    assert await _channel_slots(db_session) == [] and await _runs(db_session, seq) == []


async def test_a_new_flow_channel_with_no_template_gets_a_note_no_slots_and_never_reads_a_sequence(
    db_session, monkeypatch
):
    seq = await _channel(db_session)  # an approved sequence exists too: it must be ignored
    reads = []
    from sqlalchemy import event

    event.listen(
        db_session.sync_session.get_bind(),
        "before_cursor_execute",
        lambda c, cur, stmt, *a: reads.append(stmt)
        if "content_sequences" in stmt and "content_sequence_runs" not in stmt
        else None,
    )
    out = await slots.create_ahead(db_session, MON, utc_now_naive())
    await db_session.commit()
    assert out[0]["created"] == 0 and "set up and approve" in out[0]["note"]
    assert await _channel_slots(db_session) == [] and await _runs(db_session, seq) == []
    assert reads == []


async def test_a_channel_off_the_new_flow_makes_nothing(db_session, monkeypatch):
    await _set_up_channel(db_session)
    await switch_flow(db_session, CHANNEL, False)
    await db_session.commit()
    _patch(monkeypatch, template=_steps(), ready=True)
    assert await slots.create_ahead(db_session, MON, utc_now_naive()) == [] and await _channel_slots(db_session) == []


async def test_the_unique_index_refuses_a_second_channel_slot_on_the_same_day(db_session):
    from sqlalchemy.exc import IntegrityError

    for _ in range(2):
        try:
            async with db_session.begin_nested():
                db_session.add(
                    Run(
                        id=uuid.uuid4(),
                        sequence_id=None,
                        channel_key="x",
                        period_start=MON,
                        publish_on=MON,
                        slot_state="to_plan",
                    )
                )
                await db_session.flush()
            ok = True
        except IntegrityError:
            ok = False
    assert ok is False


def test_the_migration_chains_after_910():
    path = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "911_content_run_channel_key.py"
    spec = importlib.util.spec_from_file_location("m911", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert (mod.revision, mod.down_revision) == ("911", "910")


async def test_migration_911_goes_up_down_up_and_down_drops_channel_runs(db_session):
    path = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "911_content_run_channel_key.py"
    spec = importlib.util.spec_from_file_location("m911b", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    db_session.add(
        Run(id=uuid.uuid4(), sequence_id=None, channel_key="x", period_start=MON, publish_on=MON, slot_state="to_plan")
    )
    await db_session.flush()

    def cycle(sync_session):
        conn = sync_session.connection()
        with Operations.context(MigrationContext.configure(conn)):
            mod.downgrade()
            mod.upgrade()
            mod.downgrade()
            mod.upgrade()
        cols = {
            r[0]
            for r in conn.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name='content_sequence_runs'")
            )
        }
        return cols

    cols = await db_session.run_sync(cycle)
    assert "channel_key" in cols
    assert (
        await db_session.execute(text("SELECT count(*) FROM content_sequence_runs WHERE sequence_id IS NULL"))
    ).scalar() == 0


async def test_template_steps_reads_cp1s_saved_template_in_order_with_owner_and_approver_defaults(db_session):
    owner, approver, studio = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    row = await switch_flow(db_session, CHANNEL, True)
    row.setup = {
        "template": {
            "owner_id": str(owner),
            "approver_ids": [str(approver)],
            "steps": [
                {"kind": "theme_request", "label": "Theme", "offset_days": 0},
                {"kind": "agent"},
                {"kind": "approve", "offset_days": 3},
                {"kind": "review", "person_id": str(studio), "offset_days": 4},
            ],
        }
    }
    await db_session.commit()
    got = await channel_flow.template_steps(db_session, CHANNEL)
    assert [(s.position, s.kind, s.user_id, s.approver_id, s.offset_days) for s in got] == [
        (0, "theme_request", owner, None, 0),
        (1, "agent", owner, None, 0),
        (2, "approve", owner, approver, 3),
        (3, "review", studio, None, 4),
    ]
    row.setup = {}
    await db_session.commit()
    assert await channel_flow.template_steps(db_session, CHANNEL) is None


async def test_notes_name_the_channel_as_its_owner_wrote_it_not_the_matching_key(db_session):
    row = await switch_flow(db_session, "LinkedIn company page", True)
    row.setup = {}
    await db_session.commit()
    line = next(
        x
        for x in await slots.create_ahead(db_session, MON, utc_now_naive())
        if flag.norm(x["channel"]) == flag.norm("LinkedIn company page")
    )
    assert line["channel"] == "LinkedIn company page" and line["note"].startswith("LinkedIn company page:")
    listing = await slots.listing(db_session)
    assert any(n.startswith("LinkedIn company page:") for n in listing.notes) and not any(
        n.startswith("linkedin company page") for n in listing.notes
    )


# ---- "Add an unplanned piece" (G8): POST /content-plan/slots ----


async def _hand(api, headers, channel, day):
    return await api.post(
        "/content-plan/slots", headers=headers, json={"channel": channel, "publish_on": day.isoformat()}
    )


async def test_a_planner_adds_one_slot_by_hand_with_the_templates_steps_and_nothing_starts(
    api, db_session, monkeypatch
):
    from datetime import datetime, time

    from tests.gtm.test_gtm_content_plan_research import BASE, _name, _team

    monkeypatch.setattr("gtm.modules.content_plan.api.utc_now_naive", lambda: datetime.combine(MON, time(9)))
    raghav, ceo, vinay, harika, other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    await _set_up_channel(db_session)
    _patch(monkeypatch, template=_steps(), ready=True)
    before = [
        (await db_session.execute(text(f"SELECT count(*) FROM {t}"))).scalar()
        for t in ("studio_run_log", "content_pieces", "tasks")
    ]
    day = MON.replace(day=9)
    got = await api.post(f"{BASE}/slots", headers=raghav[1], json={"channel": CHANNEL, "publish_on": day.isoformat()})
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["channel"] == CHANNEL and body["publish_on"] == day.isoformat() and body["slot_state"] == "to_plan"
    run = (await _channel_slots(db_session))[0]
    assert run.sequence_id is None and run.channel_key == KEY and run.agent_state is None and run.piece_id is None
    assert [
        s.kind
        for s in (
            await db_session.scalars(select(RunStep).where(RunStep.run_id == run.id).order_by(RunStep.position))
        ).all()
    ] == ["theme", "agent"]
    assert [
        (await db_session.execute(text(f"SELECT count(*) FROM {t}"))).scalar()
        for t in ("studio_run_log", "content_pieces", "tasks")
    ] == before
    assert (
        await api.post(f"{BASE}/slots", headers=raghav[1], json={"channel": CHANNEL, "publish_on": day.isoformat()})
    ).status_code == 422  # one slot a day
    assert (
        await api.post(
            f"{BASE}/slots", headers=harika[1], json={"channel": CHANNEL, "publish_on": MON.replace(day=10).isoformat()}
        )
    ).status_code == 200  # the named planner
    assert (
        await api.post(
            f"{BASE}/slots", headers=other[1], json={"channel": CHANNEL, "publish_on": MON.replace(day=11).isoformat()}
        )
    ).status_code == 403
    assert (
        await api.post(
            f"{BASE}/slots", headers=vinay[1], json={"channel": CHANNEL, "publish_on": MON.replace(day=11).isoformat()}
        )
    ).status_code == 403


async def test_adding_by_hand_refuses_a_weekend_a_past_day_no_template_not_ready_and_an_off_channel(
    api, db_session, monkeypatch
):
    from datetime import datetime, time

    from tests.gtm.test_gtm_content_plan_research import BASE, _team

    monkeypatch.setattr("gtm.modules.content_plan.api.utc_now_naive", lambda: datetime.combine(MON, time(9)))
    raghav, *_ = await _team(db_session)
    await _set_up_channel(db_session)

    async def post(day, channel=CHANNEL):
        return await api.post(
            f"{BASE}/slots", headers=raghav[1], json={"channel": channel, "publish_on": day.isoformat()}
        )

    _patch(monkeypatch, template=_steps(), ready=True)
    assert (await post(MON.replace(day=12))).status_code == 422  # a Saturday
    assert (await post(MON.replace(day=4))).status_code == 422  # before today
    _patch(monkeypatch, template=_steps(), ready=False)
    not_ready = await post(MON.replace(day=9))
    assert not_ready.status_code == 422 and "Setup is incomplete." in not_ready.text
    _patch(monkeypatch, template=None, ready=True)
    assert (await post(MON.replace(day=9))).status_code == 422
    _patch(monkeypatch, template=_steps(), ready=True)
    assert (await post(MON.replace(day=9), channel="Some other channel")).status_code == 422
    assert await _channel_slots(db_session) == []


async def test_a_hand_made_slot_keeps_its_topic_and_carries_the_channels_owner_and_no_note_says_sequence(
    api, db_session, monkeypatch
):
    from datetime import datetime, time

    from tests.gtm.factories import make_user
    from tests.gtm.test_gtm_content_plan_research import BASE, _team

    monkeypatch.setattr("gtm.modules.content_plan.api.utc_now_naive", lambda: datetime.combine(MON, time(9)))
    raghav, *_ = await _team(db_session)
    owner = await make_user(db_session, role="marketing", name="Channel Owner")
    row = await switch_flow(db_session, CHANNEL, True)
    row.state, row.setup = (
        "on_track",
        {
            "sections": {"Output goal and schedule": GOAL},
            "template": {"owner_id": str(owner), "steps": [{"kind": "theme_request"}]},
        },
    )
    await db_session.commit()
    _patch(monkeypatch, template=_steps(), ready=True)
    got = await api.post(
        f"{BASE}/slots",
        headers=raghav[1],
        json={"channel": CHANNEL, "publish_on": MON.replace(day=9).isoformat(), "topic": "  PSA   billing "},
    )
    assert (
        got.status_code == 200
        and got.json()["brief"]["topic"] == "PSA billing"
        and got.json()["owner"] == {"id": str(owner), "name": "Channel Owner"}
    )
    _patch(monkeypatch, template=None, ready=False)
    notes = (await slots.listing(db_session)).notes + [
        x["note"] for x in await slots.create_ahead(db_session, MON, utc_now_naive())
    ]
    assert (
        notes
        and all("sequence" not in n.lower() for n in notes)
        and any("set up and approve this channel" in n for n in notes)
    )


async def test_a_step_switched_off_in_the_template_is_not_copied_and_the_rest_keep_their_order(db_session):
    row = await switch_flow(db_session, CHANNEL, True)
    row.setup = {
        "template": {"steps": [{"kind": "theme_request"}, {"kind": "agent", "enabled": False}, {"kind": "review"}]}
    }
    await db_session.commit()
    got = await channel_flow.template_steps(db_session, CHANNEL)
    assert [(s.position, s.kind) for s in got] == [(0, "theme_request"), (1, "review")]
    row.setup = {"template": {"steps": [{"kind": "agent", "enabled": False}]}}
    await db_session.commit()
    assert await channel_flow.template_steps(db_session, CHANNEL) is None


# ---- one-off project channels ("once") and a start date in the past ----


def test_a_once_goal_is_one_slot_on_the_start_date_then_no_more():
    from datetime import date

    from gtm.modules.content_plan import output_goal, schedule

    once = output_goal.OutputGoal(units=1, period="once", starts_on=date(2026, 12, 9), ahead_weeks=2)
    assert schedule.slot_dates(once, date(2026, 12, 7)) == [date(2026, 12, 9)]
    assert schedule.slot_dates(once, date(2026, 12, 7), frozenset({date(2026, 12, 9)})) == [
        date(2026, 12, 10)
    ]  # a holiday moves it
    assert schedule.slot_dates(
        output_goal.OutputGoal(units=1, period="once", starts_on=date(2026, 12, 12)), date(2026, 12, 7)
    ) == [date(2026, 12, 14)]  # a Saturday moves to Monday
    assert (
        schedule.slot_dates(
            output_goal.OutputGoal(units=1, period="once", starts_on=date(2027, 3, 1)), date(2026, 12, 7)
        )
        == []
    )  # beyond the create-ahead window: not yet
    assert schedule.slot_dates(
        output_goal.OutputGoal(units=1, period="once", starts_on=date(2026, 11, 2)), date(2026, 12, 7)
    ) == [date(2026, 12, 7)]  # start already passed and no slot yet: one, today
    assert (
        schedule.slot_dates(
            output_goal.OutputGoal(units=1, period="once", starts_on=date(2026, 11, 2), ends_on=date(2026, 12, 1)),
            date(2026, 12, 7),
        )
        == []
    )


def test_a_start_date_in_the_past_never_gives_a_slot_before_today():
    from datetime import date

    from gtm.modules.content_plan import output_goal, schedule

    weekly = output_goal.OutputGoal(
        units=2, period="week", publish_days=(1, 3), starts_on=date(2026, 11, 24), ahead_weeks=2
    )
    days = schedule.slot_dates(weekly, date(2026, 12, 7))
    assert days and min(days) >= date(2026, 12, 7)


async def test_a_once_channel_makes_exactly_one_slot_across_repeated_sweeps_and_a_hand_made_one_counts(
    db_session, monkeypatch
):
    row = await switch_flow(db_session, "ROI calculator", True)
    row.state, row.target_count, row.target_per = "on_track", None, "once"
    row.setup = {"sections": {"Output goal and schedule": {"starts_on": MON.isoformat(), "create_ahead": "2"}}}
    await db_session.commit()
    _patch(monkeypatch, template=_steps(), ready=True)
    first = await slots.create_ahead(db_session, MON, utc_now_naive())
    assert first[0]["created"] == 1
    for later in (MON.replace(day=8), MON.replace(day=15), MON.replace(day=29)):
        assert (await slots.create_ahead(db_session, later, utc_now_naive()))[0]["created"] == 0
    assert len(await _channel_slots_for(db_session, "roi calculator")) == 1


async def _channel_slots_for(db_session, key):
    return list(
        (
            await db_session.scalars(select(Run).where(Run.sequence_id.is_(None), Run.channel_key == flag.norm(key)))
        ).all()
    )


# ---- G1: the template's own step timing is written on the slot (brief["timing"]) ----


async def test_a_slot_carries_the_templates_step_timing_in_position_order_and_keeps_its_other_brief_keys(
    api, db_session, monkeypatch
):
    from datetime import datetime, time

    from tests.gtm.test_gtm_content_plan_research import BASE, _team

    monkeypatch.setattr("gtm.modules.content_plan.api.utc_now_naive", lambda: datetime.combine(MON, time(9)))
    raghav, *_ = await _team(db_session)
    row = await switch_flow(db_session, CHANNEL, True)
    row.state = "on_track"
    row.setup = {
        "sections": {"Output goal and schedule": GOAL},
        "template": {
            "steps": [
                {"kind": "theme_request", "starts": "slot", "due": "10"},
                {"kind": "agent", "enabled": False},
                {"kind": "review", "starts": "previous", "due": "3"},
                {"kind": "approve", "starts": "fixed", "due": "0"},
            ]
        },
    }
    await db_session.commit()
    monkeypatch.setattr(channel_flow, "is_ready", lambda session, channel: _ok())
    want = [
        {"kind": "theme_request", "starts": "slot", "due": "10", "start_days": None},
        {"kind": "review", "starts": "previous", "due": "3", "start_days": None},
        {"kind": "approve", "starts": "fixed", "due": "0", "start_days": None},
    ]
    assert (await slots.create_ahead(db_session, MON, utc_now_naive()))[0]["created"] == 4
    run = (await _channel_slots(db_session))[0]
    assert run.brief["timing"] == want and run.brief["planned_on"] == run.publish_on.isoformat()
    steps = (await db_session.scalars(select(RunStep).where(RunStep.run_id == run.id).order_by(RunStep.position))).all()
    assert [s.kind for s in steps] == [t["kind"] for t in run.brief["timing"]]  # same order as the run's step rows
    by_hand = await api.post(
        f"{BASE}/slots", headers=raghav[1], json={"channel": CHANNEL, "publish_on": MON.replace(day=18).isoformat()}
    )
    assert by_hand.status_code == 200
    hand = [r for r in await _channel_slots(db_session) if r.brief.get("by_hand")][0]
    assert hand.brief["timing"] == want
    saved = await api.put(
        f"{BASE}/slots/{run.id}/brief",
        headers=raghav[1],
        json={
            "topic": "T",
            "keyword_source": "hand",
            "hand_keywords": ["k"],
            "reader": "CFO",
            "angle": "How-to",
            "cta": "Book a demo",
            "proof_points": [],
        },
    )
    assert saved.status_code == 200
    await db_session.refresh(run)
    assert run.brief["timing"] == want and run.brief["topic"] == "T"  # saving the brief keeps the timing


async def _ok():
    return True, ""
