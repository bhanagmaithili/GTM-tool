"""One consistent role list (H9).

`agency` is assignable as an AE/SDR owner (assignments.py, account_sourcing.py)
but used to be rejected by user management and had no permission defaults.
Blank and unknown roles — prod has two users with role '' — must behave as
least-privileged and never crash.
"""
from __future__ import annotations

from uuid import uuid4

import pytest

from app.api.v1.endpoints import auth as auth_endpoints
from app.core.exceptions import ForbiddenError
from app.models.settings import WorkspaceSettings
from app.models.user import User, UserUpdate
from app.services import permissions
from app.services.permissions import user_has_permission
from gtm.platform.identity import CAPABILITIES, resolve_role


class _Session:
    """Answers session.get(WorkspaceSettings, 1) and single-user selects."""

    def __init__(self, target: User | None = None, role_permissions: dict | None = None):
        self._target = target
        self._settings = WorkspaceSettings(id=1, role_permissions=role_permissions or {})

    async def get(self, model, key):
        return self._settings if model is WorkspaceSettings else None

    async def execute(self, _stmt):
        target = self._target

        class _Result:
            def scalar_one_or_none(self):
                return target

            def scalar_one(self):
                return 2

            def all(self):
                return []  # no personal permissions

        return _Result()


def _user(role: str) -> User:
    return User(id=uuid4(), email=f"{role or 'blank'}@beacon.li", name="Teammate", google_id=f"g-{uuid4()}", role=role)


def test_agency_is_an_allowed_role():
    assert "agency" in auth_endpoints.ALLOWED_USER_ROLES
    assert auth_endpoints._validate_seed_user("vendor@agency.io", "Vendor", "Agency")[2] == "agency"


def test_agency_defaults_are_least_privileged():
    assert resolve_role("agency", {}) == frozenset()


@pytest.mark.parametrize("role", ["", "agency", "contractor"])
async def test_blank_unknown_and_agency_roles_get_no_workspace_permissions(role):
    session = _Session()
    user = _user(role)
    assert user.is_admin is False
    for key in CAPABILITIES:
        assert await user_has_permission(session, user, key) is False


async def test_require_permission_on_blank_role_is_a_clean_403():
    with pytest.raises(ForbiddenError):
        await permissions.require_workspace_permission(_Session(), _user(""), "manage_team")


@pytest.mark.parametrize("bad_role", ["", "   ", None, "owner"])
async def test_update_user_rejects_blank_or_unknown_role(bad_role):
    admin = _user("admin")
    target = _user("sdr")
    with pytest.raises(ForbiddenError):
        await auth_endpoints.update_user(
            target.id, UserUpdate(role=bad_role), session=_Session(target), current_user=admin
        )
    assert target.role == "sdr"


def test_role_error_message_lists_every_allowed_role():
    with pytest.raises(ForbiddenError) as excinfo:
        auth_endpoints._validate_seed_user("x@beacon.li", "X", "owner")
    for role in auth_endpoints.ALLOWED_USER_ROLES:
        assert role in str(excinfo.value)


async def test_only_admins_and_the_head_of_sales_change_who_takes_new_accounts():
    """Rakesh, 5 Nov: a delegated team manager can't take someone off new accounts."""
    manager, target = _user("marketing_head"), _user("ae")
    with pytest.raises(ForbiddenError):
        await auth_endpoints.update_user(
            target.id, UserUpdate(takes_new_accounts=False), session=_Session(target, {"marketing_head": {"manage_users": True}}), current_user=manager
        )
    assert target.takes_new_accounts is True
    with pytest.raises(ForbiddenError):  # never blank
        await auth_endpoints.update_user(target.id, UserUpdate(takes_new_accounts=None), session=_Session(target), current_user=_user("sales_head"))
