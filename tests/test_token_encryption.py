"""Opt-in encryption at rest for stored Google OAuth tokens (D9).

Pure-logic tests: the column type's bind/result hooks are exercised directly,
no database involved. The contract that matters for a no-migration rollout:

* key unset  -> values pass through untouched (today's behaviour);
* key set    -> writes are ciphertext, reads give back the original dict;
* legacy plaintext rows stay readable after the key is introduced;
* a bad or missing key never raises out of a query.
"""
from __future__ import annotations

from cryptography.fernet import Fernet
from sqlalchemy import JSON
from sqlalchemy.dialects import postgresql

from app.config import settings
from app.core import encrypted_json
from app.core.encrypted_json import EncryptedJSON, EncryptedJSONB
from app.models.settings import WorkspaceSettings
from app.models.user_email_connection import UserEmailConnection

TOKEN = {
    "token": "ya29.access",
    "refresh_token": "1//refresh-secret",
    "scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
    "expiry": "2026-10-25T10:00:00",
}


def _write(value, typ=None):
    return (typ or EncryptedJSONB()).process_bind_param(value, postgresql.dialect())


def _read(value, typ=None):
    return (typ or EncryptedJSONB()).process_result_value(value, postgresql.dialect())


def test_without_a_key_values_pass_through(monkeypatch):
    monkeypatch.setattr(settings, "TOKEN_ENCRYPTION_KEY", "")
    assert _write(TOKEN) == TOKEN
    assert _read(TOKEN) == TOKEN


def test_with_a_key_writes_ciphertext_and_reads_back(monkeypatch):
    monkeypatch.setattr(settings, "TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    stored = _write(TOKEN)
    assert stored != TOKEN
    assert "refresh-secret" not in repr(stored)
    assert _read(stored) == TOKEN


def test_legacy_plaintext_rows_stay_readable_once_a_key_is_set(monkeypatch):
    monkeypatch.setattr(settings, "TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    assert _read(TOKEN) == TOKEN
    assert _read({}) == {}


def test_none_stays_none(monkeypatch):
    monkeypatch.setattr(settings, "TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    assert _write(None, EncryptedJSON()) is None
    assert _read(None, EncryptedJSON()) is None


def test_key_rotation_new_key_first_old_key_still_decrypts(monkeypatch):
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "TOKEN_ENCRYPTION_KEY", old_key)
    stored_with_old = _write(TOKEN)

    monkeypatch.setattr(settings, "TOKEN_ENCRYPTION_KEY", f"{new_key},{old_key}")
    assert _read(stored_with_old) == TOKEN
    stored_with_new = _write(TOKEN)

    # The new key alone can read what is written after the rotation.
    monkeypatch.setattr(settings, "TOKEN_ENCRYPTION_KEY", new_key)
    assert _read(stored_with_new) == TOKEN


def test_invalid_key_never_raises_and_keeps_plaintext(monkeypatch):
    monkeypatch.setattr(settings, "TOKEN_ENCRYPTION_KEY", "not-a-fernet-key")
    assert _write(TOKEN) == TOKEN
    assert _read(TOKEN) == TOKEN
    assert encrypted_json.token_key_problem()


def test_encrypted_row_without_the_key_reads_as_disconnected(monkeypatch):
    monkeypatch.setattr(settings, "TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    stored = _write(TOKEN)
    monkeypatch.setattr(settings, "TOKEN_ENCRYPTION_KEY", "")
    assert _read(stored) == {}
    # A different (wrong) key behaves the same way.
    monkeypatch.setattr(settings, "TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    assert _read(stored) == {}


def test_valid_or_unset_key_reports_no_problem(monkeypatch):
    monkeypatch.setattr(settings, "TOKEN_ENCRYPTION_KEY", "")
    assert encrypted_json.token_key_problem() is None
    monkeypatch.setattr(settings, "TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    assert encrypted_json.token_key_problem() is None


def test_columns_keep_their_database_types_so_no_migration_is_needed():
    dialect = postgresql.dialect()
    table = UserEmailConnection.__table__
    assert table.c.token_data.type.compile(dialect=dialect) == "JSONB"
    for name in ("gmail_token_data", "report_sender_token_data", "zippy_calendar_token_data"):
        column = WorkspaceSettings.__table__.c[name]
        assert isinstance(column.type, EncryptedJSON), name
        assert column.type.compile(dialect=dialect) == "JSON", name
    assert isinstance(table.c.token_data.type, EncryptedJSONB)


def test_none_handling_matches_the_plain_json_column():
    # Plain JSON persists Python None as JSON null; the wrapper must not
    # silently switch that to SQL NULL.
    assert EncryptedJSON().should_evaluate_none == JSON().should_evaluate_none


def test_flush_time_scrub_still_covers_the_wrapped_jsonb_column():
    from app.database import _sanitize_on_flush

    connection = UserEmailConnection(email_address="rep@beacon.li", token_data={"token": "ab\x00c"})

    class _Session:
        new = [connection]
        dirty: list = []

    _sanitize_on_flush(_Session(), None, None)
    assert connection.token_data == {"token": "abc"}
