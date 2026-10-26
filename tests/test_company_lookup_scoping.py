"""Dedupe/import/assignment lookups ignore soft-deleted and merged accounts (B14).

get_by_name / get_by_normalized_name matched trashed accounts, so a manual
add or workbook import merged into an invisible account (and backfilled
orphans into it); the assignment upload indexed merged losers, assigning AEs
to accounts nobody can see and calling live ones "ambiguous".
"""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.repositories.company import CompanyRepository
from app.services.assignment_upload import CompanyIndex


class _Result:
    def __init__(self, rows=()):
        self._rows = list(rows)

    def scalars(self):
        return SimpleNamespace(first=lambda: self._rows[0] if self._rows else None, all=lambda: self._rows)


def _repo():
    session = MagicMock()
    session.execute = AsyncMock(return_value=_Result())
    return CompanyRepository(session), session


def _sql(session) -> str:
    return str(session.execute.call_args.args[0].compile(dialect=postgresql.dialect()))


async def test_get_by_name_skips_deleted_accounts():
    repo, session = _repo()
    await repo.get_by_name("Acme")
    assert "companies.deleted_at IS NULL" in _sql(session)


async def test_get_by_normalized_name_skips_deleted_accounts_without_a_user():
    repo, session = _repo()
    await repo.get_by_normalized_name("Acme Inc")
    assert "companies.deleted_at IS NULL" in _sql(session)


def _company(name, domain, *, aliases=None, deleted=False):
    return SimpleNamespace(
        id=uuid4(), name=name, domain=domain, additional_domains=aliases,
        deleted_at=datetime(2026, 9, 1) if deleted else None, assigned_to_id=None, sdr_id=None,
    )


def test_assignment_index_ignores_merged_losers():
    winner = _company("Dayforce", "dayforce.com", aliases=["ceridian.com"])
    loser = _company("Ceridian", "ceridian.com", deleted=True)
    index = CompanyIndex([winner, loser])

    assert index.match("ceridian.com", "") == (winner, None)
    assert index.match("", "Ceridian") == (None, None)
    assert index.match("", "Dayforce") == (winner, None)


def test_assignment_index_matches_alias_domains_but_prefers_primary():
    primary = _company("Ceridian Ltd", "ceridian.com")
    aliased = _company("Dayforce", "dayforce.com", aliases=["ceridian.com", "www.dayforce.io"])
    index = CompanyIndex([primary, aliased])

    assert index.match("ceridian.com", "") == (primary, None)
    assert index.match("https://dayforce.io/x", "") == (aliased, None)


async def test_assignment_upload_queries_live_accounts_only(monkeypatch):
    from app.services import assignment_upload

    session = MagicMock()
    session.execute = AsyncMock(return_value=_Result())
    await assignment_upload.plan_assignment_upload(session, [])

    company_query = str(session.execute.call_args_list[1].args[0].compile(dialect=postgresql.dialect()))
    assert "FROM companies" in company_query and "companies.deleted_at IS NULL" in company_query
