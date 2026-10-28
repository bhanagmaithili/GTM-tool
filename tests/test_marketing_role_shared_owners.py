"""The marketing role sets Marketing Inbound's owners only: a shared account's sourcing pair stays Accounts' to set."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services.record_access import authorize_account_assignment, authorize_account_owner_update, may_assign_account


def _user(role):
    return SimpleNamespace(id="u1", role=role, is_admin=role in {"admin", "superadmin"})


def _account(**fields):
    base = dict(lead_origin=None, marketing_shared_at=None, assigned_to_id="ae-1", sdr_id="sdr-1", marketing_ae_id=None, marketing_sdr_id=None)
    return SimpleNamespace(**{**base, **fields})


SHARED = _account(marketing_shared_at="2026-10-27")
INBOUND = _account(lead_origin="marketing")
REGULAR = _account()


def test_marketing_sets_a_shared_accounts_marketing_pair_only_from_marketing_inbound():
    marketer = _user("marketing")
    assert may_assign_account(marketer, SHARED, marketing_scope=True)
    assert not may_assign_account(marketer, SHARED)  # no origin=marketing: that would be the sourcing pair
    assert may_assign_account(marketer, INBOUND) and may_assign_account(marketer, INBOUND, marketing_scope=True)
    assert not may_assign_account(marketer, REGULAR, marketing_scope=True)
    assert may_assign_account(marketer, None, marketing_scope=True) and not may_assign_account(marketer, None)
    assert all(may_assign_account(_user("admin"), account) for account in (SHARED, INBOUND, REGULAR))
    assert not may_assign_account(_user("sdr"), SHARED, marketing_scope=True)
    with pytest.raises(HTTPException) as refused:
        authorize_account_assignment(marketer, SHARED)
    assert refused.value.status_code == 403


def test_an_edit_from_marketing_may_not_change_a_shared_accounts_sourcing_pair():
    marketer = _user("marketing")
    with pytest.raises(HTTPException):
        authorize_account_owner_update(marketer, SHARED, {"sdr_id": "someone-else"})
    with pytest.raises(HTTPException):
        authorize_account_owner_update(marketer, SHARED, {"sdr_id": "someone-else", "marketing_sdr_id": "someone-else"})
    authorize_account_owner_update(marketer, SHARED, {"marketing_sdr_id": "someone-else"})  # the marketing pair is marketing's
    authorize_account_owner_update(marketer, SHARED, {"sdr_id": "sdr-1"})  # an unchanged echo is no change
    authorize_account_owner_update(marketer, INBOUND, {"sdr_id": "someone-else"})  # a marketing-only account's own pair
