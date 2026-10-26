"""Startup warnings for open security settings in production (S1, S3).

Warnings only: production runs today without an allowlist or webhook secrets,
so these must never block boot.
"""
from __future__ import annotations

import logging

from cryptography.fernet import Fernet

# Imported at module level on purpose: importing app.main runs setup_logging(),
# which replaces the root handlers — doing that inside a test would detach
# pytest's caplog handler.
from app import main
from app.config import Settings

_ALL_SECRETS = {
    "INSTANTLY_WEBHOOK_SECRET": "a",
    "AIRCALL_WEBHOOK_SECRET": "b",
    "TLDV_WEBHOOK_SECRET": "c",
    "FIREFLIES_WEBHOOK_SECRET": "d",
    "RB2B_WEBHOOK_SECRET": "e",
}


def _settings(**overrides) -> Settings:
    base = {"VAPID_PRIVATE_KEY": "", "TOKEN_ENCRYPTION_KEY": "", "DB_ECHO": False}
    base.update(overrides)
    return Settings(_env_file=None, **base)


def test_no_warnings_outside_production():
    assert _settings(ENVIRONMENT="development").security_warnings() == []


def test_production_today_warns_about_allowlist_and_every_unset_webhook_secret():
    warnings = _settings(
        ENVIRONMENT="production", ALLOWED_EMAIL_DOMAINS="", REQUIRE_WEBHOOK_SECRETS=False,
        **{name: "" for name in _ALL_SECRETS},
    ).security_warnings()
    joined = " ".join(warnings)
    assert "ALLOWED_EMAIL_DOMAINS" in joined
    for name in _ALL_SECRETS:
        assert name in joined
    assert "WITHOUT verification" in joined


def test_fully_configured_production_is_quiet():
    warnings = _settings(
        ENVIRONMENT="production",
        ALLOWED_EMAIL_DOMAINS="beacon.li",
        REQUIRE_WEBHOOK_SECRETS=True,
        TOKEN_ENCRYPTION_KEY=Fernet.generate_key().decode(),
        **_ALL_SECRETS,
    ).security_warnings()
    assert warnings == []


def test_startup_logs_warnings_without_raising(monkeypatch, caplog):
    monkeypatch.setattr(main.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(main.settings, "ALLOWED_EMAIL_DOMAINS", "")
    monkeypatch.setattr(main.settings, "TOKEN_ENCRYPTION_KEY", "definitely-not-a-key")
    with caplog.at_level(logging.WARNING, logger="app.main"):
        main._log_security_warnings()
    text = caplog.text
    assert "ALLOWED_EMAIL_DOMAINS" in text
    assert "TOKEN_ENCRYPTION_KEY is not a valid Fernet key" in text
