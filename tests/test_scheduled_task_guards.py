"""Scheduled jobs: the AE meeting reminder (live accounts only, engine
disposed, no real Chat posts outside production) and the legacy cadence
scheduler (off with ENABLE_SYSTEM_TASKS, cleaning up its hidden tasks)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.dialects import postgresql

from app.config import settings
from app.tasks import ae_meeting_reminder

_WEBHOOK = "https://chat.googleapis.com/v1/spaces/AAAAteam/messages?key=k&token=t"


def _sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


async def test_domain_match_skips_deleted_accounts_and_is_ordered():
    captured = []

    async def execute(stmt):
        captured.append(stmt)
        return SimpleNamespace(scalars=lambda: SimpleNamespace(first=lambda: "acme"))

    company = await ae_meeting_reminder._match_company(SimpleNamespace(execute=execute),
                                                        ["pat@acme.com"], "Acme intro")
    assert company == "acme"
    sql = str(captured[0].compile(dialect=postgresql.dialect()))
    assert "companies.deleted_at IS NULL" in sql
    assert "ORDER BY lower(companies.domain) = " in sql and "LIMIT" in sql


async def test_title_match_skips_deleted_accounts():
    captured = []

    async def execute(stmt):
        captured.append(stmt)
        return SimpleNamespace(all=lambda: [])

    await ae_meeting_reminder._match_company(SimpleNamespace(execute=execute), [], "Quarterly review with Acme")
    assert "companies.deleted_at IS NULL" in _sql(captured[0])


@pytest.mark.parametrize("environment, spaces, allowed", [
    ("production", "", True),
    ("development", "", False),
    ("staging", "AAAAother", False),
    ("development", "AAAAother, AAAAteam", True),
])
def test_nonprod_posts_only_to_allowlisted_spaces(monkeypatch, environment, spaces, allowed):
    monkeypatch.setattr(settings, "ENVIRONMENT", environment)
    monkeypatch.setattr(ae_meeting_reminder, "_nonprod_chat_spaces",
                        lambda: {s.strip() for s in spaces.split(",") if s.strip()})
    assert ae_meeting_reminder._nonprod_chat_allowed(_WEBHOOK) is allowed


def test_allowlist_is_empty_until_the_setting_exists():
    assert ae_meeting_reminder._nonprod_chat_spaces() == set()


async def test_nonprod_run_skips_before_reading_the_calendar(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    engine = SimpleNamespace(dispose=AsyncMock())
    monkeypatch.setattr(ae_meeting_reminder, "create_async_engine", lambda *_a, **_k: engine)
    monkeypatch.setattr(ae_meeting_reminder, "_configured_webhook", AsyncMock(return_value=_WEBHOOK))
    monkeypatch.setattr(ae_meeting_reminder, "_send_with_engine", AsyncMock(side_effect=AssertionError("no calendar")))
    result = await ae_meeting_reminder._async_send_ae_meeting_reminder()
    assert result == {"status": "skipped", "reason": "nonprod_chat_space_not_allowlisted"}
    engine.dispose.assert_awaited_once()


async def test_engine_is_disposed_even_when_the_run_fails(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    engine = SimpleNamespace(dispose=AsyncMock())
    monkeypatch.setattr(ae_meeting_reminder, "create_async_engine", lambda *_a, **_k: engine)
    monkeypatch.setattr(ae_meeting_reminder, "_configured_webhook", AsyncMock(return_value=_WEBHOOK))
    monkeypatch.setattr(ae_meeting_reminder, "_send_with_engine", AsyncMock(side_effect=RuntimeError("calendar down")))
    with pytest.raises(RuntimeError):
        await ae_meeting_reminder._async_send_ae_meeting_reminder()
    engine.dispose.assert_awaited_once()


# ── legacy cadence scheduler ────────────────────────────────────────────────

class _SessionContext:
    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *_exc):
        return False
