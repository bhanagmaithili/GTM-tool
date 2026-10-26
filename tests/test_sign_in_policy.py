"""Who may sign in, and with which role (S1, H5).

Pure-logic: the policy helpers in endpoints/auth.py read the module-level
settings object, which each test patches.
"""
from __future__ import annotations

import pytest

from app.api.v1.endpoints import auth as auth_endpoints
from app.config import Settings, settings
from app.services import auth as auth_service


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ALLOWED_EMAIL_DOMAINS", "")
    monkeypatch.setattr(settings, "ADMIN_BOOTSTRAP_EMAILS", "")


@pytest.fixture
def development(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "ALLOWED_EMAIL_DOMAINS", "")
    monkeypatch.setattr(settings, "ADMIN_BOOTSTRAP_EMAILS", "")


# ── Domain allowlist ─────────────────────────────────────────────────────────

def test_production_without_allowlist_falls_back_to_workspace_domain(production):
    assert auth_endpoints._sign_in_domains() == ["beacon.li"]
    assert auth_endpoints._domain_may_sign_in("beacon.li")
    assert not auth_endpoints._domain_may_sign_in("gmail.com")


def test_production_alias_domains_still_get_through(production):
    # Alias identities keep linking to their beacon.li account exactly as before.
    assert auth_endpoints._domain_may_sign_in("beaconli.com")
    assert auth_endpoints._domain_may_sign_in("beaconli.co")


def test_explicit_allowlist_wins_in_production(production, monkeypatch):
    monkeypatch.setattr(settings, "ALLOWED_EMAIL_DOMAINS", "beacon.li, partner.io")
    assert auth_endpoints._sign_in_domains() == ["beacon.li", "partner.io"]
    assert auth_endpoints._domain_may_sign_in("partner.io")
    assert not auth_endpoints._domain_may_sign_in("gmail.com")


def test_outside_production_unset_allowlist_still_admits_any_account(development):
    assert auth_endpoints._sign_in_domains() == []
    assert auth_endpoints._domain_may_sign_in("gmail.com")


# ── First-user bootstrap ─────────────────────────────────────────────────────

def test_first_user_is_not_made_admin_in_production(production):
    assert auth_endpoints._role_for_new_user("first@beacon.li", user_count=0) == "sdr"


def test_first_user_still_becomes_admin_in_development(development):
    assert auth_endpoints._role_for_new_user("first@example.com", user_count=0) == "admin"
    assert auth_endpoints._role_for_new_user("second@example.com", user_count=1) == "sdr"


def test_bootstrap_and_superadmin_emails_apply_in_production(production, monkeypatch):
    monkeypatch.setattr(settings, "ADMIN_BOOTSTRAP_EMAILS", "lead@beacon.li")
    assert auth_endpoints._role_for_new_user("lead@beacon.li", user_count=0) == "admin"
    owner = sorted(auth_service.SUPERADMIN_EMAILS)[0]
    assert auth_endpoints._role_for_new_user(owner, user_count=5) == "superadmin"


# ── Superadmin list comes from config (H5) ───────────────────────────────────

def test_superadmin_emails_default_is_todays_set():
    assert Settings(_env_file=None).superadmin_emails == {"sarthak@beacon.li", "rakesh@beacon.li"}


def test_superadmin_emails_are_configurable():
    s = Settings(_env_file=None, SUPERADMIN_EMAILS=" Owner@Beacon.li ,second@beacon.li")
    assert s.superadmin_emails == {"owner@beacon.li", "second@beacon.li"}


def test_service_constant_reads_the_setting():
    assert auth_service.SUPERADMIN_EMAILS == settings.superadmin_emails
