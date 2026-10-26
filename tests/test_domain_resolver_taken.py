"""The domain resolver's "already taken" check (alias-aware, never raises)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.models.company import Company
from app.services import domain_resolver


def _session(holder):
    session = MagicMock()
    session.execute = AsyncMock(return_value=SimpleNamespace(
        scalars=lambda: SimpleNamespace(first=lambda: holder),
    ))
    session.add = MagicMock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    return session


async def test_domain_held_as_another_accounts_alias_is_taken(monkeypatch):
    monkeypatch.setattr(domain_resolver, "resolve_company_domain", AsyncMock(return_value=("ceridian.com", {"strategy": "x"})))
    company = Company(id=uuid4(), name="Ceridian", domain="ceridian.unknown")
    session = _session(holder=uuid4())

    assert await domain_resolver.resolve_and_update_domain(company, session) is False
    assert company.domain == "ceridian.unknown"
    sql = str(session.execute.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert "additional_domains" in sql
    assert "companies.deleted_at IS NULL" in sql
    assert "LIMIT" in sql


async def test_free_domain_is_applied(monkeypatch):
    monkeypatch.setattr(domain_resolver, "resolve_company_domain", AsyncMock(return_value=("acme.com", {"strategy": "x"})))
    company = Company(id=uuid4(), name="Acme", domain="acme.unknown")
    session = _session(holder=None)

    assert await domain_resolver.resolve_and_update_domain(company, session) is True
    assert company.domain == "acme.com"
