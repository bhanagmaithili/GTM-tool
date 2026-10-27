"""Wipe paths: FK-safe order, one transaction, deal history kept (D7).

enrollments.contact_id and deal_documents.deal_id are NO ACTION foreign keys:
the old wipes deleted the parent first and 500'd as soon as anyone had been
enrolled in a cadence or a deal had a document. reset_account_sourcing_data
committed once per company, so a failure left a half-wiped workspace, and
deleting all prospects also deleted deal history that merely named one.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.services import data_reset, record_purge


class _RecordingSession:
    def __init__(self, select_results=None):
        self.sql: list[str] = []
        self.commit = AsyncMock()
        self._select_results = list(select_results or [])

    async def execute(self, stmt):
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        self.sql.append(sql)
        rows = self._select_results.pop(0) if sql.lstrip().startswith("SELECT") and self._select_results else []
        return SimpleNamespace(rowcount=1, scalars=lambda: SimpleNamespace(all=lambda: rows))

    def index(self, prefix: str) -> int:
        for i, sql in enumerate(self.sql):
            if sql.startswith(prefix):
                return i
        raise AssertionError(f"no statement starting with {prefix!r} in {self.sql}")


async def test_contact_purge_clears_no_action_dependents_first():
    session = _RecordingSession()
    await record_purge.purge_contacts(session, [uuid4()], keep_activity_history=True)

    contacts_delete = session.index("DELETE FROM contacts")
    for dependent in ("DELETE FROM enrollments", "DELETE FROM reminders", "DELETE FROM outreach_sequences", "DELETE FROM tasks"):
        assert session.index(dependent) < contacts_delete
    assert session.index("DELETE FROM task_comments") < session.index("DELETE FROM tasks")
    assert not any(sql.startswith("DELETE FROM activities") for sql in session.sql)
    session.commit.assert_not_awaited()


async def test_wiping_all_prospects_keeps_deal_history():
    session = _RecordingSession()
    await record_purge.purge_contacts(session, None, keep_activity_history=False)

    detach = next(sql for sql in session.sql if sql.startswith("UPDATE activities SET contact_id"))
    assert "activities.deal_id IS NOT NULL" in detach
    # Deal history is detached BEFORE the prospects' own activity is deleted,
    # and a milestone pointing at a doomed activity is unlinked first.
    assert session.sql.index(detach) < session.index("DELETE FROM activities")
    assert session.index("UPDATE company_stage_milestones SET source_activity_id") < session.index("DELETE FROM activities")


async def test_deal_purge_removes_documents_and_milestones_before_deals():
    session = _RecordingSession()
    await record_purge.purge_deals(session, [uuid4()])

    deals_delete = session.index("DELETE FROM deals")
    assert session.index("DELETE FROM deal_documents") < deals_delete
    assert session.index("DELETE FROM company_stage_milestones") < deals_delete
    # Calls on the deal that name a contact stay as that contact's history.
    detach = next(sql for sql in session.sql if sql.startswith("UPDATE activities SET deal_id"))
    assert "activities.contact_id IS NOT NULL" in detach


async def test_account_sourcing_reset_is_one_transaction(monkeypatch):
    company_ids = [uuid4(), uuid4()]
    session = MagicMock()
    session.execute = AsyncMock(side_effect=[
        SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: company_ids)),  # companies
        SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [])),           # deals
        SimpleNamespace(rowcount=0), SimpleNamespace(rowcount=0), SimpleNamespace(rowcount=0),
        SimpleNamespace(rowcount=2),                                                # batches
    ])
    session.commit = AsyncMock()
    purge = AsyncMock()
    monkeypatch.setattr(data_reset.CompanyRepository, "delete_with_cascade", purge)

    summary = await data_reset.reset_account_sourcing_data(session)

    assert summary["companies_deleted"] == 2
    assert [call.kwargs for call in purge.await_args_list] == [{"commit": False}, {"commit": False}]
    session.commit.assert_awaited_once()


async def test_bulk_prospect_delete_commits_once_and_counts(monkeypatch):
    from app.repositories.contact import ContactRepository

    session = MagicMock()
    session.commit = AsyncMock()
    # The activity-log lookup of the prospects being deleted.
    session.execute = AsyncMock(return_value=MagicMock(all=lambda: []))
    purge = AsyncMock(return_value={"contacts_deleted": 3})
    monkeypatch.setattr(record_purge, "purge_contacts", purge)

    deleted = await ContactRepository(session).delete_many([uuid4(), uuid4(), uuid4()])

    assert deleted == 3
    assert purge.await_args.kwargs == {"keep_activity_history": True}
    session.commit.assert_awaited_once()
