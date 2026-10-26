"""Open sequence-step tasks follow a prospect to its new owner — but only the
steps the outgoing owner of that slot held (an AE change must not pull the
SDR's steps over).

Pure-logic tests: a stub session records the UPDATE that would run.
"""
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.services.sequences import follow_owner_change, reassign_open_cadence_tasks


def _session(rowcount=1):
    session = MagicMock()
    session.execute = AsyncMock(return_value=MagicMock(rowcount=rowcount))
    return session


def _sql(session) -> str:
    statement = session.execute.await_args.args[0]
    return str(statement.compile(dialect=postgresql.dialect()))


async def test_moves_only_the_previous_owners_tasks():
    session = _session()
    old, new = uuid4(), uuid4()

    moved = await follow_owner_change(session, contact_id=uuid4(), previous_owner_id=old, new_owner_id=new)

    assert moved == 1
    sql = _sql(session)
    assert "tasks.source" in sql and "tasks.status" in sql
    # Restricted to rows the outgoing owner held.
    assert sql.count("tasks.assigned_to_id = ") == 1


async def test_no_move_without_a_real_handoff():
    session = _session()
    same = uuid4()
    for previous, new in ((None, uuid4()), (uuid4(), None), (same, same), (None, None)):
        assert await follow_owner_change(session, contact_id=uuid4(), previous_owner_id=previous, new_owner_id=new) == 0
    session.execute.assert_not_awaited()


async def test_reassign_without_from_user_moves_every_open_step():
    session = _session(rowcount=3)
    assert await reassign_open_cadence_tasks(session, contact_id=uuid4(), assigned_to_id=uuid4()) == 3
    assert "tasks.assigned_to_id = " not in _sql(session).split("WHERE", 1)[1]
