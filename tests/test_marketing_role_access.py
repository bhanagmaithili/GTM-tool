"""The marketing role works Marketing Inbound with admin-level rights, and only there."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.dependencies import is_marketing_operator
from app.services.record_access import (
    authorize_account_assignment,
    authorize_prospect_delete,
    can_edit_record,
)


def _user(role):
    return SimpleNamespace(id="u1", role=role, is_admin=role in {"admin", "superadmin"})


def test_marketing_operator_needs_marketing_scope():
    assert is_marketing_operator(_user("admin"), False)
    assert is_marketing_operator(_user("marketing"))
    assert not is_marketing_operator(_user("marketing"), False)
    assert not is_marketing_operator(_user("sdr"))


def test_marketing_role_edits_only_marketing_records():
    marketing_lead = SimpleNamespace(lead_origin="marketing", marketing_shared_at=None, assigned_to_id=None, sdr_id=None)
    shared_account = SimpleNamespace(lead_origin=None, marketing_shared_at="2026-10-01", assigned_to_id=None, sdr_id=None)
    regular = SimpleNamespace(lead_origin=None, marketing_shared_at=None, assigned_to_id=None, sdr_id=None)
    user = _user("marketing")
    assert can_edit_record(user, marketing_lead)
    assert can_edit_record(user, shared_account)
    assert not can_edit_record(user, regular)
    assert not can_edit_record(_user("sdr"), marketing_lead)


def test_marketing_role_assigns_and_deletes_only_inside_marketing():
    user = _user("marketing")
    authorize_account_assignment(user, marketing_scope=True)
    with pytest.raises(HTTPException):
        authorize_account_assignment(user)
    authorize_prospect_delete(user, SimpleNamespace(lead_origin="marketing", marketing_shared_at=None))
    with pytest.raises(HTTPException):
        authorize_prospect_delete(user, SimpleNamespace(lead_origin=None, marketing_shared_at=None))


def test_superadmin_can_hold_an_ae_or_sdr_slot():
    from app.api.v1.endpoints.assignments import _validate_assignment_user
    from app.core.exceptions import ValidationError

    for role in ("superadmin", "admin", "ae", "sdr", "agency"):
        _validate_assignment_user(SimpleNamespace(name="x", role=role), role="sdr")
    with pytest.raises(ValidationError):
        _validate_assignment_user(SimpleNamespace(name="x", role="marketing"), role="sdr")
