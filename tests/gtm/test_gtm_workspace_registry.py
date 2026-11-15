"""The workspaces are a registry, not a pair (Marketing workspace W0).

Sales, Partnerships and Marketing are each a value of ``workspace.Workspace``. Every workspace besides Sales is opened by its
own capability, the middleware refuses anyone without it (403) and an unknown one (400), and a workspace nobody offers yet
(Marketing, until W1) never shows in ``workspaces_of``. Nothing changes for Sales or Partnerships.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from gtm.modules.outreach import drafter, pieces
from gtm.platform import identity, workspace
from tests.gtm.factories import bearer, make_user, token_for


def _actor(*capabilities: str, role: str = "ae") -> SimpleNamespace:
    return SimpleNamespace(capabilities=frozenset(capabilities), role=role)


def test_the_registry_is_consistent():
    assert workspace.WORKSPACES == ("sales", "partner", "marketing")
    assert set(workspace.CAPABILITIES) == set(workspace.WORKSPACES) - {workspace.SALES}
    assert set(workspace.LABELS) == set(workspace.WORKSPACES)
    assert workspace.OPEN_WORKSPACES <= set(workspace.WORKSPACES)
    for capability in workspace.CAPABILITIES.values():
        assert capability in identity.BY_KEY, capability


def test_admins_hold_every_workspace_capability_but_only_open_workspaces_are_offered():
    assert set(workspace.CAPABILITIES.values()) <= set(identity.resolve_role("admin", {}))
    everything = _actor(*workspace.CAPABILITIES.values())
    assert workspace.workspaces_of(everything) == ["sales", "partner"]  # Marketing opens in W1
    assert workspace.workspaces_of(_actor()) == ["sales"]
    assert workspace.workspaces_of(_actor("marketing_workspace")) == ["sales"]


def test_nobody_opens_in_marketing_until_it_is_offered():
    assert workspace.home_workspace(_actor("marketing_workspace"), "marketing", given=True) == "sales"
    assert workspace.home_workspace(_actor("partner_workspace"), None, given=True) == "partner"


def test_no_role_has_marketing_by_default_yet():
    assert not any("marketing_workspace" in defaults and defaults["marketing_workspace"] for defaults in identity.CAPABILITY_DEFAULTS.values())


async def _asked(api, db_session, header: str, role: str):
    user_id = await make_user(db_session, role=role)
    headers = bearer(token_for(user_id, role))
    return (await api.get("/api/v2/deals", headers={**headers, workspace.HEADER: header})).status_code


@pytest.mark.asyncio
async def test_the_middleware_gates_each_workspace_by_its_own_capability(api, db_session):
    assert await _asked(api, db_session, "marketing", "ae") == 403
    assert await _asked(api, db_session, "marketing", "marketing_head") == 403  # not given until W1
    assert await _asked(api, db_session, "marketing", "admin") == 200
    assert await _asked(api, db_session, "finance", "admin") == 400
    assert await _asked(api, db_session, "sales", "ae") == 200


@pytest.mark.asyncio
async def test_a_workspace_without_its_own_agent_never_borrows_sales(db_session):
    assert await drafter.usable_slot(db_session, workspace.MARKETING) is None
    assert await pieces.usable_slot(db_session, workspace.MARKETING) is None
