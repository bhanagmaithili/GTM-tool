"""Automated account-status bumps are audited, and deleted deals don't drive
prospect deal signals (B21)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.models.account_status_history import AccountStatusHistory
from app.models.company import Company
from app.services.account_status import bump_company_account_status
from app.services.contact_tracking import load_deal_signals


def _session(company):
    session = MagicMock()
    session.get = AsyncMock(return_value=company)
    session.add = MagicMock()
    return session


async def test_bump_records_history_and_clears_a_left_over_reason():
    company = Company(id=uuid4(), name="Acme", domain="acme.com", account_status="in_progress",
                      account_status_reason="No budget this year")
    session = _session(company)

    assert await bump_company_account_status(session, company.id, "in_pipeline") == "in_pipeline"

    assert company.account_status == "in_pipeline"
    assert company.account_status_reason is None
    history = [obj for (obj,), _ in session.add.call_args_list if isinstance(obj, AccountStatusHistory)]
    assert len(history) == 1
    assert (history[0].from_status, history[0].to_status) == ("in_progress", "in_pipeline")
    assert history[0].changed_by_id is None  # automated, not a rep


async def test_refused_bump_writes_nothing():
    company = Company(id=uuid4(), name="Acme", domain="acme.com", account_status="in_pipeline")
    session = _session(company)

    assert await bump_company_account_status(session, company.id, "in_progress") is None
    session.add.assert_not_called()


async def test_deal_signals_ignore_soft_deleted_deals():
    session = MagicMock()
    session.execute = AsyncMock(return_value=SimpleNamespace(all=lambda: []))

    await load_deal_signals(session, [uuid4()])

    sql = str(session.execute.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert "deals.deleted_at IS NULL" in sql
