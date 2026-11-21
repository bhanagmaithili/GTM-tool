"""S2 joins, groups B and D: every site that joined a run to its sequence now tolerates a run with NO sequence (sequence_id NULL, a new-flow channel's run). One guard test per site: the sequence-less run is
not silently dropped, and an OLD run reads exactly as before. M4's resolver is stood in for by patching run_context._from_resolver (the one place its answer is mapped)."""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from types import SimpleNamespace

from sqlalchemy import select, text

from gtm.modules.content import piece_extras, queues
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep
from gtm.modules.marketing_backlog import fill_waiting, ordering, run_context, seam
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.tasks.repo import tasks
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_backlog import agent_item
from tests.gtm.test_gtm_marketing_backlog_fill_waiting import _switch, _waiting_run
from tests.gtm.test_gtm_marketing_backlog_seam import CHANNEL, PROGRAM

STEP = SimpleNamespace(id=uuid.uuid4(), kind="theme_request", agent=None)


async def _nullable(db_session):
    await db_session.execute(text("ALTER TABLE content_sequence_runs ALTER COLUMN sequence_id DROP NOT NULL"))  # M4's migration does this; rolled back with the test


async def _bare_run(db_session, when=date(2026, 11, 25), **over) -> Run:
    run = Run(sequence_id=None, period_start=when, **over)
    db_session.add(run)
    await db_session.flush()
    return run


def _resolver(monkeypatch, steps=(STEP,)):
    async def found(session, run):
        if run.sequence_id is not None:
            return None
        return run_context.RunContext(id=None, name="Employee share kit", channel=CHANNEL, program=PROGRAM, status="approved", steps=list(steps))

    monkeypatch.setattr(run_context, "_from_resolver", found)


async def _idea_for(db_session, channel, title):
    idea = await agent_item(db_session, channel, title=title)
    idea.status, idea.accepted_at = "accepted", utc_now_naive() + timedelta(seconds=len(title))  # distinct, so the order is the titles' lengths
    await db_session.commit()
    return idea


async def test_fill_waiting_reads_a_run_without_a_sequence_and_leaves_an_old_run_as_before(api, db_session, monkeypatch):
    _, _, _, channel = await _waiting_run(api, db_session, switch=True)
    await _nullable(db_session)
    bare = await _bare_run(db_session)
    await _idea_for(db_session, channel, "First")
    await _idea_for(db_session, channel, "Second idea")
    old = (await db_session.scalars(select(Run).where(Run.sequence_id.is_not(None)))).one()
    # the resolver cannot say yet (stub): the bare run is skipped, nothing raises, the old run is filled exactly as before
    assert await fill_waiting.fill(db_session, date(2026, 11, 19)) == 1
    await db_session.refresh(old)
    assert old.theme == "First" and bare.theme is None
    # the resolver answers: the bare run is no longer dropped, it takes the next idea
    _resolver(monkeypatch)
    assert await fill_waiting.fill(db_session, date(2026, 11, 19)) == 1
    await db_session.refresh(bare)
    assert bare.theme == "Second idea"
    item = await db_session.scalar(select(Item).where(Item.run_id == bare.id))
    assert item.status == "scheduled" and item.sequence_id is None


async def test_fill_agent_runs_also_tolerates_a_run_without_a_sequence(api, db_session, monkeypatch):
    _, _, _, channel = await _waiting_run(api, db_session, switch=False)
    await _nullable(db_session)
    bare = await _bare_run(db_session, agent_state="waiting")
    await _idea_for(db_session, channel, "Agent idea")
    assert await fill_waiting.fill_agent_runs(db_session, date(2026, 11, 19) and __import__("datetime").datetime(2026, 11, 19)) in (0, 1)  # an old run of that sequence may or may not be agent-waiting; it must not raise
    await db_session.refresh(bare)
    assert bare.theme is None  # the stub resolver cannot say: skipped, not guessed
    _resolver(monkeypatch)
    import gtm.modules.content_sequences.agent as agent

    monkeypatch.setattr(agent, "needs_theme", lambda steps: True)
    done = await fill_waiting.fill_agent_runs(db_session, __import__("datetime").datetime(2026, 11, 19))
    await db_session.refresh(bare)
    assert done >= 1 and bare.theme


async def test_mark_used_takes_the_idea_for_a_run_without_a_sequence(api, db_session):
    _, _, _, channel = await _waiting_run(api, db_session, switch=False)
    await _nullable(db_session)
    bare = await _bare_run(db_session)
    idea = await _idea_for(db_session, channel, "Seam idea")
    await seam.mark_used(db_session, idea, bare)
    await db_session.flush()
    await db_session.refresh(idea)
    assert idea.status == "scheduled" and idea.run_id == bare.id and idea.sequence_id is None


async def test_piece_extras_name_and_theme_task_for_a_run_without_a_sequence_and_unchanged_for_an_old_one(api, db_session, monkeypatch):
    sid, _, _, _ = await _waiting_run(api, db_session, switch=False)
    await _nullable(db_session)
    old_run = (await db_session.scalars(select(Run).where(Run.sequence_id == uuid.UUID(sid)))).one()
    old_piece = Piece(id=uuid.uuid4(), kind="post", title="Old piece", body="b")
    bare_piece = Piece(id=uuid.uuid4(), kind="post", title="New piece", body="b")
    db_session.add_all([old_piece, bare_piece])
    await db_session.flush()
    old_run.piece_id = old_piece.id
    bare = await _bare_run(db_session, piece_id=bare_piece.id)
    names = await piece_extras.system_names(db_session, [old_piece.id, bare_piece.id])
    assert names[old_piece.id].startswith("The ") and names[old_piece.id].endswith(" sequence") and names[bare_piece.id] == "The CRM"
    assert await piece_extras.theme_task_id(db_session, bare_piece) is None  # the stub resolver has no steps: no task, no error
    _resolver(monkeypatch)
    key = f"content_run:{bare.id}:{STEP.id}"
    await db_session.execute(tasks.insert().values(id=uuid.uuid4(), entity_type="marketing", entity_id=bare.id, task_type="manual", title="Give the theme", status="open", priority="medium", source="manual", system_key=key, workspace="marketing", created_at=utc_now_naive(), updated_at=utc_now_naive()))
    assert await piece_extras.theme_task_id(db_session, bare_piece) is not None


async def test_publisher_of_a_run_without_a_sequence_is_its_own_publish_step_and_an_old_run_is_unchanged(api, db_session):
    sid, owner, _, _ = await _waiting_run(api, db_session, switch=False)
    await _nullable(db_session)
    old_run = (await db_session.scalars(select(Run).where(Run.sequence_id == uuid.UUID(sid)))).one()
    person = (await db_session.execute(text("SELECT id FROM users WHERE id <> :o LIMIT 1"), {"o": owner})).scalar()
    old_piece = Piece(id=uuid.uuid4(), kind="post", title="Old", body="b", owner_id=owner, status="approved")
    bare_piece = Piece(id=uuid.uuid4(), kind="post", title="New", body="b", owner_id=owner, status="approved")
    nostep = Piece(id=uuid.uuid4(), kind="post", title="Neither", body="b", owner_id=owner, status="approved")
    db_session.add_all([old_piece, bare_piece, nostep])
    await db_session.flush()
    old_run.piece_id = old_piece.id
    bare = await _bare_run(db_session, piece_id=bare_piece.id)
    other = await _bare_run(db_session, when=date(2026, 12, 2), piece_id=nostep.id)
    assert other.id
    db_session.add(RunStep(id=uuid.uuid4(), run_id=bare.id, position=0, enabled=True, kind="publish", user_id=person or owner))
    await db_session.flush()
    assert await queues.publisher_of(db_session, bare_piece) == (person or owner)  # the run's own publish step
    assert await queues.publisher_of(db_session, nostep) == owner  # a run with no sequence and no publish step: the piece's owner, as for any piece without one
    assert await queues.publisher_of(db_session, old_piece) == owner  # the old run: its sequence has no publish step here, so the owner, unchanged


async def test_the_backlog_page_names_the_next_run_of_a_channel_whose_run_has_no_sequence(api, db_session, monkeypatch):
    _, owner, _, channel = await _waiting_run(api, db_session, switch=False)
    await _nullable(db_session)
    await db_session.execute(text("UPDATE content_sequences SET status = 'draft'"))  # no approved sequence for the channel: the new-flow case
    await _bare_run(db_session, when=date(2026, 11, 25))
    assert await ordering._next_run(db_session, channel, None) is None  # the stub resolver cannot say: as before, no next run
    _resolver(monkeypatch)
    nxt = await ordering._next_run(db_session, channel, None)
    assert nxt.sequence_name == "Employee share kit" and nxt.needs_theme_by == date(2026, 11, 25)
