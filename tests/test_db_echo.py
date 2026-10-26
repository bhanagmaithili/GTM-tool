"""SQL echo is opt-in (S4): ENVIRONMENT=development — which staging runs — must
not switch on statement logging, and bound values never reach the logs."""
from __future__ import annotations

from app.config import Settings, settings
from app.database import engine


def test_db_echo_defaults_off_even_in_development():
    assert Settings(_env_file=None, ENVIRONMENT="development").DB_ECHO is False


def test_engine_echo_follows_db_echo_not_environment():
    assert engine.echo is bool(settings.DB_ECHO)
    if settings.ENVIRONMENT == "development" and not settings.DB_ECHO:
        assert engine.echo is False


def test_engine_hides_bound_parameters():
    assert engine.sync_engine.hide_parameters is True
