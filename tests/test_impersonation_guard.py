"""View-as (impersonation) tokens (S6).

* They stop working as soon as the admin behind them (`imp_by`) is no longer
  an active admin — demoted, deactivated or deleted — instead of living out
  their 24 h.
* Routes that act with the signed-in user's own Google credentials (Drive
  listing/picking) or mint OAuth state for them refuse view-as tokens: viewing
  a teammate's CRM must not reach their Drive or let the admin connect a
  mailbox to the teammate's account.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from starlette.requests import Request

from app.core import dependencies
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.models.user import User
from app.services.auth import create_access_token, create_impersonation_token


def _request(method: str = "GET") -> Request:
    return Request({"type": "http", "method": method, "path": "/api/v1/x", "headers": [], "query_string": b""})


def _user(role: str = "sdr", active: bool = True) -> User:
    return User(id=uuid4(), email=f"{uuid4().hex[:6]}@beacon.li", name="U", google_id=uuid4().hex, role=role,
                is_active=active)


@pytest.fixture
def users(monkeypatch):
    directory: dict = {}

    async def _load(_session, user_id):
        return directory.get(str(user_id))

    monkeypatch.setattr(dependencies, "_load_user", _load)
    return directory


def _add(directory, user):
    directory[str(user.id)] = user
    return user


async def test_view_as_works_while_the_admin_is_an_active_admin(users):
    admin, target = _add(users, _user("admin")), _add(users, _user("sdr"))
    request = _request()
    token = create_impersonation_token(target.id, target.role, admin.id)
    resolved = await dependencies.get_current_user(request, session=None, authorization=f"Bearer {token}")
    assert resolved is target
    assert request.state.impersonated_by == admin.id


@pytest.mark.parametrize("change", ["demoted", "deactivated", "deleted"])
async def test_view_as_dies_with_the_admins_access(users, change):
    admin, target = _add(users, _user("admin")), _add(users, _user("sdr"))
    token = create_impersonation_token(target.id, target.role, admin.id)
    if change == "demoted":
        admin.role = "ae"
    elif change == "deactivated":
        admin.is_active = False
    else:
        users.pop(str(admin.id))
    with pytest.raises(UnauthorizedError):
        await dependencies.get_current_user(_request(), session=None, authorization=f"Bearer {token}")


async def test_superadmin_can_still_view_as(users):
    owner, target = _add(users, _user("superadmin")), _add(users, _user("ae"))
    token = create_impersonation_token(target.id, target.role, owner.id)
    assert await dependencies.get_current_user(_request(), session=None, authorization=f"Bearer {token}") is target


async def test_view_as_stays_read_only(users):
    admin, target = _add(users, _user("admin")), _add(users, _user("sdr"))
    token = create_impersonation_token(target.id, target.role, admin.id)
    with pytest.raises(ForbiddenError):
        await dependencies.get_current_user(_request("POST"), session=None, authorization=f"Bearer {token}")


async def test_normal_tokens_are_unaffected(users):
    rep = _add(users, _user("sdr"))
    request = _request()
    token = create_access_token(rep.id, rep.role)
    assert await dependencies.get_current_user(request, session=None, authorization=f"Bearer {token}") is rep
    assert getattr(request.state, "impersonated_by", None) is None
    assert await dependencies.get_direct_user(request, rep) is rep


async def test_direct_user_dependency_refuses_view_as():
    request = _request()
    request.state.impersonated_by = uuid4()
    with pytest.raises(ForbiddenError):
        await dependencies.get_direct_user(request, _user("admin"))


def _as_view_as(client, user: User):
    async def _fake_current_user(request: Request):
        request.state.impersonated_by = uuid4()
        return user

    client.app.dependency_overrides[dependencies.get_current_user] = _fake_current_user


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/drive/folders",
        "/api/v1/drive/folders/search?q=deck",
        "/api/v1/drive/folders/abc/files",
        "/api/v1/personal-email-sync/connect",
        "/api/v1/settings/report-sender/google/connect-url",
        "/api/v1/settings/zippy-calendar/google/connect-url",
    ],
)
def test_google_credential_routes_refuse_view_as_tokens(client, path):
    _as_view_as(client, _user("admin"))
    try:
        resp = client.get(path)
    finally:
        client.app.dependency_overrides.pop(dependencies.get_current_user, None)
    assert resp.status_code == 403, resp.text


async def test_only_whoever_holds_view_as_write_changes_things_as_the_teammate(users, monkeypatch):
    rakesh, other, target = _add(users, _user("admin")), _add(users, _user("admin")), _add(users, _user("sdr"))

    async def may_write(_session, admin_id):
        return str(admin_id) == str(rakesh.id)

    monkeypatch.setattr(dependencies, "_may_write_as_viewed", may_write)
    request = _request("POST")
    token = create_impersonation_token(target.id, target.role, rakesh.id)
    assert await dependencies.get_current_user(request, session=None, authorization=f"Bearer {token}") is target
    with pytest.raises(ForbiddenError):
        await dependencies.get_current_user(_request("POST"), session=None, authorization=f"Bearer {create_impersonation_token(target.id, target.role, other.id)}")
