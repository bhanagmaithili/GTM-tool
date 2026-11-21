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
    assert out[0]["created"] == 0 and "no template" in out[0]["note"]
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
