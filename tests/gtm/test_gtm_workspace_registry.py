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


def test_admins_hold_every_workspace_capability_and_every_workspace_is_offered():
    assert set(workspace.CAPABILITIES.values()) <= set(identity.resolve_role("admin", {}))
    everything = _actor(*workspace.CAPABILITIES.values())
    assert workspace.workspaces_of(everything) == ["sales", "partner", "marketing"]
    assert workspace.workspaces_of(_actor()) == ["sales"]
    assert workspace.workspaces_of(_actor("marketing_workspace")) == ["sales", "marketing"]


def test_the_marketing_team_opens_in_marketing_and_nobody_else_does():
    mk = _actor("marketing_workspace", role="marketing_head")
    assert workspace.home_workspace(mk, None, given=False) == "marketing"
    assert workspace.home_workspace(_actor("marketing_workspace", role="marketing"), None, given=False) == "marketing"
    assert workspace.home_workspace(mk, "sales", given=False) == "sales"  # their last choice wins
    assert workspace.home_workspace(_actor("marketing_workspace", role="admin"), None, given=False) == "sales"
    assert workspace.home_workspace(_actor("marketing_workspace", role="ae"), None, given=True) == "sales"
    assert workspace.home_workspace(_actor("marketing_workspace", role="marketing_head"), None, given=False) == "marketing"
    assert workspace.home_workspace(_actor("partner_workspace"), None, given=True) == "partner"
    assert workspace.home_workspace(_actor(role="marketing_head"), None, given=False) == "sales"  # without the capability


def test_the_marketing_roles_have_the_workspace_by_default():
    for role in ("marketing", "marketing_head"):
        assert identity.CAPABILITY_DEFAULTS[role]["marketing_workspace"]
    for role in ("ae", "sdr"):
        assert not identity.CAPABILITY_DEFAULTS[role]["marketing_workspace"]


async def _asked(api, db_session, header: str, role: str):
    user_id = await make_user(db_session, role=role)
    headers = bearer(token_for(user_id, role))
    return (await api.get("/api/v2/deals", headers={**headers, workspace.HEADER: header})).status_code


@pytest.mark.asyncio
async def test_the_middleware_gates_each_workspace_by_its_own_capability(api, db_session):
    assert await _asked(api, db_session, "marketing", "ae") == 403
    assert await _asked(api, db_session, "marketing", "marketing_head") == 200
    assert await _asked(api, db_session, "marketing", "admin") == 200
    assert await _asked(api, db_session, "finance", "admin") == 400
    assert await _asked(api, db_session, "sales", "ae") == 200


@pytest.mark.asyncio
async def test_a_workspace_without_its_own_agent_never_borrows_sales(db_session):
    assert await drafter.usable_slot(db_session, workspace.MARKETING) is None
    assert await pieces.usable_slot(db_session, workspace.MARKETING) is None


@pytest.mark.asyncio
async def test_marketing_reads_sales_numbers_but_never_writes_sales(api, db_session):
    user_id = await make_user(db_session, role="marketing_head")
    headers = bearer(token_for(user_id, "marketing_head"))
    marketing = {**headers, workspace.HEADER: "marketing"}
    plain = await api.get("/api/v2/marketing/summary", headers=headers)
    cross = await api.get("/api/v2/marketing/summary", headers=marketing)
    assert plain.status_code == cross.status_code == 200
    assert plain.json() == cross.json()
    assert (await api.get("/api/v2/marketing/accounts", headers=marketing)).status_code == 200
    assert (await api.get("/api/v2/intake/leads", headers=marketing)).status_code == 200
    for method in ("post", "put", "patch", "delete"):
        sent = await getattr(api, method)("/api/v2/deals", headers=marketing) if method in ("post", "put", "patch") else await api.delete("/api/v2/deals/x", headers=marketing)
        assert sent.status_code == 403, method
    assert (await api.post("/api/v2/accounts", headers=marketing, json={})).status_code == 403
    # Someone without the capability is still refused on the header itself.
    ae = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    assert (await api.get("/api/v2/marketing/summary", headers={**ae, workspace.HEADER: "marketing"})).status_code == 403


async def test_marketing_lead_inbox_writes_run_as_sales_whatever_the_header_says():
    session = SimpleNamespace(info={})
    workspace.scope(session, workspace.MARKETING)
    await workspace.acts_in_sales(session)
    assert workspace.current(session) == workspace.SALES  # a row made now is Sales', never tagged Marketing


@pytest.mark.asyncio
async def test_adding_a_lead_by_hand_from_marketing_follows_who_may_work_the_inbox(api, db_session):
    """The marketing head (Approve inbound leads) adds a lead under the marketing header, as Sales; the plain marketing role is refused as in Sales."""
    body = {"email": "mk@northwind.example", "first_name": "Mia", "company": "Northwind"}
    head = bearer(token_for(await make_user(db_session, role="marketing_head"), "marketing_head"))
    made = await api.post("/api/v2/intake/leads/add", json=body, headers={**head, workspace.HEADER: "marketing"})
    assert made.status_code == 200 and made.json()["existing"] is False
    plain = bearer(token_for(await make_user(db_session, role="marketing"), "marketing"))
    refused = await api.post("/api/v2/intake/leads/add", json={**body, "email": "mk2@northwind.example"}, headers={**plain, workspace.HEADER: "marketing"})
    assert refused.status_code == 403
