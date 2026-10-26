"""Cadence step advancement: claimed once, only for its own prospect, and it
stops at a terminal outcome instead of creating the next step."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.sql.dml import Update

from app.models.contact import Contact
from app.models.sequence import Enrollment, Sequence, SequenceStep
from app.models.task import Task
from app.services import sequences


class _Result:
    def __init__(self, rows=None, first=None, rowcount=0):
        self._rows = list(rows or [])
        self._first = first
        self.rowcount = rowcount

    def first(self):
        return self._first

    def scalars(self):
        rows = self._rows
        return SimpleNamespace(all=lambda: rows, first=lambda: rows[0] if rows else None)


def _entity(stmt):
    if isinstance(stmt, Update):
        return Update
    return stmt.column_descriptions[0]["entity"]


def _sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect()))


class _CadenceDB:
    """Just enough of a session for the sequence engine: the task claim is a
    real conditional UPDATE, so here only the first claim of a task wins."""

    def __init__(self, *, contact, enrollment, steps, task):
        self.contact, self.enrollment, self.steps, self.task = contact, enrollment, steps, task
        self.sequence = Sequence(id=enrollment.sequence_id, name="Enterprise", owner_id=uuid4())
        self.added: list = []
        self.statements: list = []
        self.commit = AsyncMock()
        self.flush = AsyncMock()
        self.refresh = AsyncMock()
        self.rollback = AsyncMock()

    def add(self, obj):
        self.added.append(obj)

    async def get(self, model, key):
        return {Contact: self.contact, Sequence: self.sequence, Enrollment: self.enrollment}.get(model)

    async def execute(self, stmt):
        self.statements.append(stmt)
        entity = _entity(stmt)
        if entity is Update:
            if self.task.status != "open":
                return _Result()
            self.task.status = "completed"
            return _Result(first=(self.task.enrollment_id, self.task.entity_id, self.task.assigned_to_id))
        if entity is Enrollment:
            return _Result([self.enrollment])
        if entity is SequenceStep:
            return _Result(self.steps)
        if entity is Task:
            return _Result([t for t in self.added if isinstance(t, Task) and t.status == "open"])
        raise AssertionError(f"unexpected query {stmt}")

    @property
    def new_tasks(self):
        return [t for t in self.added if isinstance(t, Task)]


def _db(*, contact_fields=None, assignee=None):
    contact = Contact(id=uuid4(), first_name="Pat", last_name="Prospect", **(contact_fields or {}))
    enroller = uuid4()
    enrollment = Enrollment(id=uuid4(), contact_id=contact.id, sequence_id=uuid4(), enrolled_by=enroller,
                            current_step=1, status="active")
    steps = [SequenceStep(id=uuid4(), sequence_id=enrollment.sequence_id, order=i, type=kind, delay_minutes=60)
             for i, kind in enumerate(["call", "email", "linkedin"])]
    task = Task(id=uuid4(), entity_type="contact", entity_id=contact.id, title="Enterprise — Step 1/3: Call",
                status="open", source="cadence", enrollment_id=enrollment.id, step_id=steps[0].id,
                assigned_to_id=assignee or enroller)
    return _CadenceDB(contact=contact, enrollment=enrollment, steps=steps, task=task)


async def test_claim_is_a_conditional_update_on_an_open_task():
    db = _db()
    await sequences.complete_cadence_step(db, task_id=db.task.id, contact_id=db.contact.id)
    claim = db.statements[0]
    assert isinstance(claim, Update)
    sql = _sql(claim)
    assert "tasks.status = " in sql and "RETURNING" in sql
    assert "tasks.entity_id = " in sql  # scoped to the prospect being saved
    params = claim.compile(dialect=postgresql.dialect()).params
    assert "open" in params.values() and "cadence" in params.values()


async def test_double_submit_creates_one_next_step():
    db = _db()
    first = await sequences.complete_cadence_step(db, task_id=db.task.id)
    second = await sequences.complete_cadence_step(db, task_id=db.task.id)
    assert first is db.enrollment and second is None
    assert len(db.new_tasks) == 1
    assert db.new_tasks[0].title == "Enterprise — Step 2/3: Email"
    assert db.enrollment.current_step == 2


async def test_task_of_another_prospect_is_not_advanced():
    db = _db()
    stmt_holder = {}

    async def execute(stmt):
        stmt_holder["claim"] = stmt
        return _Result()  # the WHERE entity_id = <other contact> matches nothing

    db.execute = execute
    assert await sequences.complete_cadence_step(db, task_id=db.task.id, contact_id=uuid4()) is None
    assert db.new_tasks == []
    db.commit.assert_not_awaited()


async def test_terminal_prospect_stops_instead_of_getting_next_step():
    db = _db(contact_fields={"call_disposition": "do_not_contact_dnc"})
    enrollment = await sequences.complete_cadence_step(db, task_id=db.task.id, contact_id=db.contact.id)
    assert enrollment.status == "stopped"
    assert enrollment.completed_at is not None
    assert db.new_tasks == []
    db.commit.assert_awaited()


async def test_next_step_follows_the_previous_steps_owner():
    """A prospect handed to a new rep keeps their sequence with that rep."""
    new_owner = uuid4()
    db = _db(assignee=new_owner)
    await sequences.complete_cadence_step(db, task_id=db.task.id)
    assert db.new_tasks[0].assigned_to_id == new_owner
    assert db.new_tasks[0].created_by_id == db.enrollment.enrolled_by


async def test_last_step_completes_the_enrollment():
    db = _db()
    db.enrollment.current_step = 3
    enrollment = await sequences.complete_cadence_step(db, task_id=db.task.id)
    assert enrollment.status == "completed"
    assert db.new_tasks == []


# ── enrollment ───────────────────────────────────────────────────────────────

def _enroll_session(contact, *, flush_error=None):
    steps = [SequenceStep(id=uuid4(), sequence_id=uuid4(), order=0, type="call", delay_minutes=0)]
    sequence = Sequence(id=uuid4(), name="Enterprise", owner_id=uuid4())

    async def execute(stmt):
        entity = _entity(stmt)
        if entity is Enrollment:
            return _Result([])
        if entity is SequenceStep:
            return _Result(steps)
        raise AssertionError(stmt)

    async def get(model, key):
        return {Contact: contact, Sequence: sequence}.get(model)

    return SimpleNamespace(
        execute=execute, get=get, add=Mock(), commit=AsyncMock(), refresh=AsyncMock(),
        rollback=AsyncMock(), flush=AsyncMock(side_effect=flush_error),
    )


async def test_concurrent_enroll_hitting_the_unique_index_is_a_conflict():
    contact = Contact(id=uuid4(), first_name="Pat", last_name="Prospect")
    orig = Exception('duplicate key value violates unique constraint "ix_enrollments_one_active_per_contact"')
    session = _enroll_session(contact, flush_error=IntegrityError("INSERT", {}, orig))
    with pytest.raises(sequences.AlreadyEnrolledError):
        await sequences.enroll_contact(session, contact_id=contact.id, sequence_id=uuid4(), enrolled_by=uuid4())
    session.rollback.assert_awaited_once()


async def test_terminal_prospect_cannot_be_enrolled():
    contact = Contact(id=uuid4(), first_name="Pat", last_name="Prospect", sequence_status="unsubscribed")
    session = _enroll_session(contact)
    with pytest.raises(ValueError, match="unsubscribed"):
        await sequences.enroll_contact(session, contact_id=contact.id, sequence_id=uuid4(), enrolled_by=uuid4())
    session.add.assert_not_called()


async def test_enroll_endpoint_maps_already_enrolled_to_409(monkeypatch):
    from app.api.v1.endpoints import sequences as endpoint
    from app.core.exceptions import ConflictError

    monkeypatch.setattr(endpoint, "get_actionable_contact", AsyncMock())
    monkeypatch.setattr(endpoint, "enroll_contact", AsyncMock(side_effect=sequences.AlreadyEnrolledError("busy")))
    with pytest.raises(ConflictError):
        await endpoint.enroll(endpoint.EnrollPayload(contact_id=uuid4(), sequence_id=uuid4()),
                              SimpleNamespace(), SimpleNamespace(id=uuid4()))


# ── ending / handing over ────────────────────────────────────────────────────

async def test_stop_contact_enrollments_dismisses_the_open_step():
    enrollment = Enrollment(id=uuid4(), contact_id=uuid4(), sequence_id=uuid4(), enrolled_by=uuid4(), status="active")
    open_task = Task(id=uuid4(), entity_type="contact", entity_id=enrollment.contact_id, title="Step 2/3",
                     status="open", source="cadence", enrollment_id=enrollment.id)
    results = iter([_Result([enrollment]), _Result([open_task])])
    session = SimpleNamespace(execute=AsyncMock(side_effect=lambda _s: next(results)), add=Mock())

    assert await sequences.stop_contact_enrollments(session, contact_id=enrollment.contact_id, reason="dnc") == 1
    assert enrollment.status == "stopped"
    assert open_task.status == "dismissed" and open_task.completed_at is not None


async def test_remove_enrollment_keeps_an_ended_enrollments_outcome():
    enrollment = Enrollment(id=uuid4(), contact_id=uuid4(), sequence_id=uuid4(), enrolled_by=uuid4(),
                            status="completed", completed_at=datetime(2026, 1, 1))
    session = SimpleNamespace(get=AsyncMock(return_value=enrollment), execute=AsyncMock(return_value=_Result([])),
                              add=Mock(), commit=AsyncMock())
    await sequences.remove_enrollment(session, enrollment_id=enrollment.id)
    assert enrollment.status == "completed"
    session.commit.assert_awaited_once()


async def test_reassign_moves_only_open_cadence_tasks_of_that_prospect():
    contact_id, owner = uuid4(), uuid4()
    session = SimpleNamespace(execute=AsyncMock(return_value=_Result(rowcount=2)))
    assert await sequences.reassign_open_cadence_tasks(session, contact_id=contact_id, assigned_to_id=owner) == 2
    stmt = session.execute.call_args.args[0]
    params = stmt.compile(dialect=postgresql.dialect()).params
    assert {"contact", "cadence", "open", contact_id, owner} <= set(params.values())
