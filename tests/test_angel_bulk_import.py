"""Angel-mapping bulk import: match the full name, skip existing mappings."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.api.v1.endpoints import angel_mapping
from app.models.angel import AngelInvestor, AngelMapping
from app.models.contact import Contact


class _Session:
    def __init__(self, *, contacts, existing_mapping=False, angels=()):
        self.contacts = contacts
        self.existing_mapping = existing_mapping
        self.angels = list(angels)
        self.sql: list[str] = []
        self.added: list = []
        self.commit = AsyncMock()
        self.flush = AsyncMock()

    async def execute(self, stmt):
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        self.sql.append(sql)
        if "FROM angel_mappings" in sql:
            rows = [uuid4()] if self.existing_mapping else []
        elif "FROM angel_investors" in sql:
            rows = self.angels
        elif "FROM contacts" in sql:
            rows = self.contacts
        else:
            rows = []
        return SimpleNamespace(
            scalars=lambda: SimpleNamespace(all=lambda: rows, first=lambda: rows[0] if rows else None),
            scalar_one_or_none=lambda: rows[0] if rows else None,
            first=lambda: rows[0] if rows else None,
        )

    def add(self, obj):
        self.added.append(obj)

    def begin_nested(self):
        return MagicMock(__aenter__=AsyncMock(), __aexit__=AsyncMock(return_value=False))


def _row(**overrides):
    base = dict(prospect_name="John Smith", company_name="Acme", angel_1_name="Naval", angel_1_strength=4)
    base.update(overrides)
    return angel_mapping.BulkAngelImportRow(**base)


async def _run(monkeypatch, session, rows):
    monkeypatch.setattr(angel_mapping.ContactRepository, "visible_to", AsyncMock(return_value=angel_mapping.select(Contact)))
    monkeypatch.setattr(angel_mapping, "authorize_contact_edit", AsyncMock())
    body = angel_mapping.BulkAngelImportRequest(rows=rows)
    return await angel_mapping.bulk_import(body, session, SimpleNamespace(id=uuid4(), role="admin", is_admin=True))


async def test_contact_match_uses_last_name_too(monkeypatch):
    contact = Contact(id=uuid4(), first_name="John", last_name="Smith", company_id=None)
    session = _Session(contacts=[contact])

    result = await _run(monkeypatch, session, [_row()])

    contact_query = next(sql for sql in session.sql if "FROM contacts" in sql)
    assert "contacts.last_name" in contact_query
    assert result.mappings_created == 1


async def test_two_matching_contacts_are_reported_not_guessed(monkeypatch):
    a = Contact(id=uuid4(), first_name="John", last_name="Smith")
    b = Contact(id=uuid4(), first_name="John", last_name="Smithers")
    session = _Session(contacts=[a, b])

    result = await _run(monkeypatch, session, [_row()])

    assert result.mappings_created == 0
    assert "matches more than one" in result.errors[0]


async def test_existing_mapping_is_skipped(monkeypatch):
    contact = Contact(id=uuid4(), first_name="John", last_name="Smith")
    angel = AngelInvestor(id=uuid4(), name="Naval")
    session = _Session(contacts=[contact], existing_mapping=True, angels=[angel])

    result = await _run(monkeypatch, session, [_row()])

    assert result.mappings_created == 0
    assert result.mappings_skipped == 1
    assert not any(isinstance(obj, AngelMapping) for obj in session.added)
