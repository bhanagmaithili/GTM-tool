"""Account re-upload: owner changes cascade, conflicts are left alone (B15)."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

import app.services.company_auto_mapping as company_auto_mapping
from app.api.v1.endpoints import account_sourcing, assignments
from app.models.company import Company
from app.models.contact import Contact
from app.models.sourcing_batch import SourcingBatch


def _user(name, email, role):
    return SimpleNamespace(id=uuid4(), name=name, email=email, role=role, is_active=True)


class _Session:
    """Answers the import loop's queries by looking at the SQL."""

    def __init__(self, *, users, email_match=None, name_match=None, others=None, batch=None):
        self.users = users
        self.email_match = email_match
        self.name_match = name_match
        self.others = others or {}
        self.batch = batch
        self.sql: list[str] = []
        self.added: list = []
        self.commit = AsyncMock()
        self.refresh = AsyncMock()
        self.rollback = AsyncMock()

    async def execute(self, stmt):
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        self.sql.append(sql)
        rows: list = []
        if "FROM users" in sql:
            rows = self.users
        elif "lower(contacts.email) =" in sql and "first_name" not in sql.split("WHERE", 1)[1]:
            rows = [self.email_match] if self.email_match else []
        elif "lower(coalesce(contacts.first_name" in sql:
            rows = [self.name_match] if self.name_match else []
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows, first=lambda: rows[0] if rows else None))

    async def get(self, model, ident):
        if model is SourcingBatch:
            return self.batch
        return self.others.get(ident)

    def add(self, obj):
        self.added.append(obj)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(account_sourcing, "known_events", AsyncMock(return_value=[]))
    monkeypatch.setattr(company_auto_mapping, "backfill_orphans_for_company", AsyncMock())
    monkeypatch.setattr(account_sourcing, "_auto_create_angel_records", AsyncMock())
    apply = AsyncMock()
    monkeypatch.setattr(assignments, "_apply_company_assignment", apply)
    plans: list = []
    monkeypatch.setattr(account_sourcing, "refresh_contact_sequence_plan", lambda contact, company: plans.append(contact))
    return SimpleNamespace(apply=apply, plans=plans, monkeypatch=monkeypatch)


def _existing_company(**extra):
    base = dict(id=uuid4(), name="Acme", domain="acme.com", created_at=datetime(2026, 1, 1), updated_at=datetime(2026, 1, 1))
    base.update(extra)
    return Company(**base)


def _batch():
    return SourcingBatch(id=uuid4(), filename="reupload.csv", total_rows=1, status="pending")


async def _run(env, session, company, rows):
    env.monkeypatch.setattr(account_sourcing.CompanyRepository, "get_by_domain", AsyncMock(return_value=company))
    await account_sourcing._process_uploaded_rows(
        session, session.batch, rows, {"id": str(uuid4()), "name": "Admin", "email": "admin@beacon.li"}
    )


async def test_reupload_owner_change_goes_through_the_assignment_cascade(env):
    old_ae = uuid4()
    new_ae = _user("Asha Rao", "asha@beacon.li", "ae")
    new_sdr = _user("Sam Lee", "sam@beacon.li", "sdr")
    company = _existing_company(assigned_to_id=old_ae, assigned_rep_email="old@beacon.li")
    session = _Session(users=[new_ae, new_sdr], batch=_batch())

    await _run(env, session, company, [{
        "company name": "Acme", "domain": "acme.com",
        "ae": "asha@beacon.li", "sdr": "sam@beacon.li",
    }])

    calls = [(c.args[2], c.kwargs["is_sdr"], c.kwargs["current_assigned_id"]) for c in env.apply.await_args_list]
    assert calls == [(new_ae, False, old_ae), (new_sdr, True, None)]
    # merge_company_from_upload no longer writes the slot behind the cascade's back.
    assert company.assigned_to_id == old_ae


async def test_restated_owner_is_not_reassigned(env):
    ae = _user("Asha Rao", "asha@beacon.li", "ae")
    company = _existing_company(assigned_to_id=ae.id)
    session = _Session(users=[ae], batch=_batch())

    await _run(env, session, company, [{"company name": "Acme", "domain": "acme.com", "ae": "asha@beacon.li"}])

    env.apply.assert_not_awaited()


async def test_conflicting_prospect_is_reported_and_left_untouched(env):
    other = _existing_company(name="Other Co", domain="other.com")
    company = _existing_company()
    existing = Contact(id=uuid4(), first_name="John", last_name="Smith", email="john@acme.com", company_id=other.id, title=None)
    session = _Session(users=[], email_match=existing, others={other.id: other}, batch=_batch())

    await _run(env, session, company, [{
        "company name": "Acme", "domain": "acme.com",
        "first name": "John", "last name": "Smith", "email": "john@acme.com", "title": "CTO",
    }])

    assert existing.company_id == other.id
    assert existing.title is None
    assert env.plans == []
    account_sourcing._auto_create_angel_records.assert_not_awaited()
    assert any("conflict" in entry["error"] for entry in (session.batch.error_log or []))


async def test_name_fallback_refuses_a_contradicting_email(env):
    company = _existing_company()
    session = _Session(users=[], batch=_batch())

    await _run(env, session, company, [{
        "company name": "Acme", "domain": "acme.com",
        "first name": "John", "last name": "Smith", "email": "john.smith@acme.com",
    }])

    name_query = next(sql for sql in session.sql if "lower(coalesce(contacts.first_name" in sql)
    assert "contacts.email IS NULL" in name_query
    assert "lower(contacts.email) =" in name_query
