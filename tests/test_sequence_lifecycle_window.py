"""The lifecycle drawer reconciles the CURRENT sequence against the newest
activity since it launched — not the oldest 200 rows of the contact's life."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.services import sequence_lifecycle


def _sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


class _Capture:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []

    async def execute(self, stmt):
        self.statements.append(stmt)
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: list(self.rows),
                                                               first=lambda: self.rows[0] if self.rows else None))


async def test_reads_newest_rows_since_launch_in_ascending_order():
    launched = datetime(2026, 10, 1, 9, 0)
    newest_first = [SimpleNamespace(created_at=launched + timedelta(days=d)) for d in (5, 3, 1)]
    session = _Capture(newest_first)

    rows = await sequence_lifecycle._load_activities(session, uuid4(), launched)

    sql = _sql(session.statements[0])
    assert "ORDER BY activities.created_at DESC" in sql and "LIMIT 200" in sql
    assert "activities.created_at >= '2026-09-30 21:00:00'" in sql  # launch minus the 12h early-fire slack
    assert [r.created_at for r in rows] == sorted(r.created_at for r in newest_first)


async def test_sdr_watermark_still_wins_when_later():
    launched = datetime(2026, 10, 1)
    handover = datetime(2026, 10, 4)
    session = _Capture([])
    await sequence_lifecycle._load_activities(session, uuid4(), launched, handover)
    assert "activities.created_at >= '2026-10-04 00:00:00'" in _sql(session.statements[0])


async def test_drawer_uses_the_newest_sequence_row(monkeypatch):
    contact = SimpleNamespace(id=uuid4(), enrichment_data=None, sdr_assigned_at=None)
    session = _Capture([])

    async def get(_model, _key):
        return contact

    session.get = get
    await sequence_lifecycle.build_sequence_lifecycle(session, contact.id)
    sql = _sql(session.statements[0])
    assert "FROM outreach_sequences" in sql
    assert "ORDER BY outreach_sequences.created_at DESC" in sql and "LIMIT 1" in sql
