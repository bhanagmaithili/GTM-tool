"""Organic and AEO API (Phase 2 pilot, hand D): the route list, the shapes, and who may reach it. Marketing only; nothing is sent, posted or spent."""
from __future__ import annotations

import uuid

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/marketing/organic"
ID = uuid.UUID(int=7)
CALLS = [("get", "/ai-answers"), ("post", "/ai-answers/run"), ("post", f"/gaps/{ID}/add-to-plan"), ("post", f"/gaps/{ID}/ignore"), ("post", f"/gaps/{ID}/reopen"), ("get", "/site-audit"),
         ("post", "/site-audit/run"), ("post", f"/findings/{ID}/fix"), ("post", f"/findings/{ID}/add-to-plan"), ("post", f"/findings/{ID}/ignore"), ("post", f"/findings/{ID}/confirm-fixed"), ("post", f"/findings/{ID}/still-wrong")]


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


def test_every_route_of_the_contract_is_registered_under_one_prefix():
    from gtm.modules.marketing_organic.api import router

    paths = {(m.lower(), r.path) for r in router.routes if getattr(r, "path", "").startswith("/marketing/organic") for m in r.methods}
    want = {(m, "/marketing/organic" + p.replace(str(ID), "{id}")) for m, p in CALLS}
    got = {(m, p.replace("{gap_id}", "{id}").replace("{finding_id}", "{id}")) for m, p in paths}
    assert want <= got and len(got) == len(want), got ^ want


async def test_the_two_screens_read_for_a_marketing_person_with_the_documented_shape(api, db_session):
    _, mine = await _marketer(db_session)
    first = (await api.get(f"{URL}/ai-answers", headers=mine)).json()
    assert {"channel_id", "week_of", "last_read_at", "next_read", "prompts_tracked", "citations", "mention_rate", "trend", "gaps", "published", "runs", "banner"} <= set(first)
    assert set(first["citations"]) == {"chatgpt", "claude", "google_aio"} and first["gaps"] == []
    site = (await api.get(f"{URL}/site-audit", headers=mine)).json()
    assert {"channel_id", "next_run", "stats", "findings", "hidden_count", "runs", "search_console", "banner"} <= set(site)
    assert set(site["stats"]) == {"open", "high", "medium", "low", "pages_checked", "fixed_since"}


async def test_only_marketing_reaches_organic_under_any_workspace_header(api, db_session):
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for header in ({}, MARKETING, {workspace.HEADER: "partner"}):
            headers = {**bearer(token_for(user, role)), **header}
            for method, path in CALLS:
                response = await getattr(api, method)(URL + path, headers=headers)
                assert response.status_code == 403, (role, header, method, path, response.status_code)
