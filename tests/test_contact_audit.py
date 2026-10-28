"""Prospect activity log: what the mapper listeners record."""
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from sqlalchemy.orm.attributes import set_committed_value

from app.models.contact import Contact
from app.services import contact_audit as ca


def _captured(connection):
    return [c.args[0].compile().params for c in connection.execute.call_args_list]


def _contact(**fields):
    c = Contact()
    # Loaded state (what an UPDATE sees): first/last name already persisted.
    for k, v in {"first_name": "Ann", "last_name": "Phillips"}.items():
        set_committed_value(c, k, v)
    for k, v in fields.items():
        set_committed_value(c, k, v)
    return c


def test_insert_is_logged_with_actor_and_route():
    token = ca.audit_actor_var.set((uuid4(), "Maithili", "upload"))
    try:
        conn = MagicMock()
        ca._on_insert(None, conn, Contact(id=uuid4(), first_name="Ann", last_name="Phillips"))
        (row,) = _captured(conn)
        assert row["action"] == "added"
        assert row["actor_name"] == "Maithili"
        assert row["summary"] == "Added by Maithili via upload"
        assert row["contact_name"] == "Ann Phillips"
    finally:
        ca.audit_actor_var.reset(token)


def test_insert_outside_a_request_is_attributed_to_system():
    conn = MagicMock()
    ca._on_insert(None, conn, Contact(id=uuid4(), first_name="A"))
    (row,) = _captured(conn)
    assert row["actor_name"] == "System" and row["via"] == "system"


def test_edit_records_field_diff_and_groups_assignment_first(monkeypatch):
    monkeypatch.setattr(ca, "_resolve_names", lambda conn, field, ids: {i: f"user-{str(i)[:1]}" for i in ids if i})
    c = _contact(phone="111", sdr_id=None, id=uuid4())
    c.phone = "222"
    c.sdr_id = uuid4()
    conn = MagicMock()
    ca._on_update(None, conn, c)
    (row,) = _captured(conn)
    assert row["action"] == "assigned"
    fields = {ch["field"]: ch for ch in row["changes"]}
    assert fields["phone"]["from"] == "111" and fields["phone"]["to"] == "222"
    assert fields["sdr_id"]["from"] is None and fields["sdr_id"]["to"].startswith("user-")
    assert "Phone: 111 → 222" in row["summary"]


def test_untracked_or_unchanged_fields_write_nothing():
    c = _contact(title="CTO", id=uuid4())
    c.title = "CTO"          # same value
    c.email_open_count = 5   # untracked noise
    conn = MagicMock()
    ca._on_update(None, conn, c)
    conn.execute.assert_not_called()


def test_logging_failure_never_breaks_the_write():
    conn = MagicMock()
    conn.execute.side_effect = RuntimeError("db down")
    ca._on_insert(None, conn, Contact(id=uuid4(), first_name="A"))  # must not raise


def test_delete_rows_name_the_actor():
    token = ca.audit_actor_var.set((uuid4(), "Maithili", "bulk"))
    try:
        (row,) = ca.deleted_rows([(uuid4(), "Ann", "Phillips", None)])
        assert row["action"] == "deleted"
        assert row["summary"] == "Deleted by Maithili via a bulk action"
    finally:
        ca.audit_actor_var.reset(token)


def test_via_from_path():
    assert ca.via_from_path("POST", "/api/v1/contacts/bulk-delete") == "bulk"
    assert ca.via_from_path("POST", "/api/v1/contacts/import-csv") == "upload"
    assert ca.via_from_path("PATCH", "/api/v1/assignments/contact/1") == "assignment"
    assert ca.via_from_path("PUT", "/api/v1/contacts/1") == "app"
