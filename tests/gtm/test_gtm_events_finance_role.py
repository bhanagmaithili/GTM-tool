"""The Finance role (event finance approvals, phase 2): a signed-in account that sees only the approval pages.

The protection is one allow-list on the backend (gtm.platform.finance_access), read by both sign-in dependencies. These tests
try every route of the whole app with a Finance token, then check what Finance may do and that every other role is unchanged.
"""
from __future__ import annotations

import re
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime

import httpx
import pytest_asyncio
from fastapi.routing import iter_route_contexts
from sqlalchemy import select, text

from gtm.modules.events import approvals, documents, service
from gtm.modules.events.models import EventApprovalDecisionRecord
from gtm.modules.events.schemas import EventCreate
from gtm.platform import finance_access
from gtm.platform.auth import Actor
from gtm.platform.identity import ADMIN_ROLES, CAPABILITIES, CAPABILITY_DEFAULTS, EDITABLE_ROLES, ROLES, TEAM_ROLES, capabilities_for, resolve_role
from tests.gtm.factories import bearer, make_user, token_for

NOW = datetime(2026, 11, 16, 9, 0)
ZERO = "00000000-0000-0000-0000-000000000000"
REFUSAL = "Finance accounts only use the approval pages."


# ---- fixtures: the WHOLE app (the classic /api/v1 routes and /api/v2), over the test's database ----

@pytest_asyncio.fixture
async def full(db_session):
    from app.database import get_session as legacy_session
    from app.main import app
    from gtm.platform.db import background_sessions, get_session

    async def _session():
        yield db_session

    @asynccontextmanager
    async def _same():
        yield db_session

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[legacy_session] = _session
    app.dependency_overrides[background_sessions] = lambda: _same
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            client.app = app  # type: ignore[attr-defined]
            yield client
    finally:
        for key in (get_session, legacy_session, background_sessions):
            app.dependency_overrides.pop(key, None)


async def person(session, role, name=None, **fields):
    user_id = await make_user(session, role=role, name=name or role.title(), **fields)
    return user_id, bearer(token_for(user_id, role))


async def actor_of(session, user_id, role) -> Actor:
    return Actor(user_id=user_id, email="x@beacon.test", name=role, role=role, capabilities=await capabilities_for(session, role, user_id))


async def event_with_request(session, *, chain=None, kind="finance", name="Example Summit", asked_by=None, amount=3_350_000):
    """An event, one approval request on it with the given chain (user ids), and a document on the event. Test data only."""
    admin = asked_by or await make_user(session, role="admin")
    event = await service.create(session, admin, EventCreate(name=name, organiser="Example Organiser", city="London", location="London, UK", date_start=date(2026, 12, 1), date_end=date(2026, 12, 3), expected_cost_cents=amount, currency="USD"), NOW, sweep=False)
    row = await approvals.request(session, event, await actor_of(session, admin, "admin"), kind=kind, amount_cents=amount, currency="USD", description="Sponsorship package", note=None, now=NOW)
    row.chain = [{"user_id": str(u)} for u in chain or []]
    await documents.link(session, event.id, kind="quote", filename="Quote.pdf", url="https://drive.google.com/file/d/abc/view", drive_file_id="abc", content_type="application/pdf", user_id=admin, by_name="Ada", now=NOW)
    await session.commit()
    return event, row


# ---- the roles and capabilities ----

def test_finance_is_a_valid_role_with_only_the_one_capability_and_is_not_a_selling_role():
    assert "finance" in ROLES and "finance" not in ADMIN_ROLES and "finance" not in TEAM_ROLES and "finance" not in EDITABLE_ROLES
    assert resolve_role("finance", {}) == frozenset({"view_event_finance"})
    assert CAPABILITY_DEFAULTS["finance"]["manage_events"] is False and CAPABILITY_DEFAULTS["finance"]["manage_sourcing"] is False
    for role in ("ae", "sdr", "agency", "marketing", "marketing_head", "sales_head", "admin"):
        assert "view_event_finance" not in resolve_role(role, {}) or role in ADMIN_ROLES
    assert "view_event_finance" in CAPABILITIES


async def test_admins_hold_the_capability_and_marketing_runs_events_without_it(db_session):
    assert "view_event_finance" in await capabilities_for(db_session, "admin")
    assert "view_event_finance" not in await capabilities_for(db_session, "marketing")
    assert "manage_events" in await capabilities_for(db_session, "marketing")
    assert await capabilities_for(db_session, "finance") == frozenset({"view_event_finance"})


async def test_settings_cannot_widen_the_finance_role_and_a_widened_one_would_still_hit_the_allow_list(full, db_session):
    _, admin_token = await person(db_session, "admin")
    refused = await full.put("/api/v2/access/roles", json={"roles": {"finance": {"manage_events": True}}}, headers=admin_token)
    assert refused.status_code == 422, refused.text
    # Even a stored grant (written by hand) changes nothing: the allow-list is not capability-based.
    await db_session.execute(text("INSERT INTO workspace_settings (id, role_permissions) VALUES (1, CAST(:p AS json)) ON CONFLICT (id) DO UPDATE SET role_permissions = EXCLUDED.role_permissions"), {"p": '{"finance": {"manage_events": true, "manage_sourcing": true}}'})
    finance, token = await person(db_session, "finance")
    event, _ = await event_with_request(db_session)
    assert (await full.get(f"/api/v2/events/{event.id}/detail", headers=token)).status_code == 403
    assert (await full.get("/api/v2/events", headers=token)).status_code == 403
    assert finance


# ---- the allow-list itself ----

def test_the_allow_list_is_exactly_this_and_every_entry_is_a_real_route_served_by_that_handler():
    from app.main import app

    assert [tuple(a) for a in finance_access.ALLOW_FINANCE] == [
        ("GET", "/api/v1/auth/me", "app.api.v1.endpoints.auth.get_me"), ("GET", "/api/v2/me", "gtm.modules.me.api.get_me"),
        ("GET", "/api/v2/events/approvals", "gtm.modules.events.finance_api.list_all_event_approvals"),
        ("POST", "/api/v2/events/finance/approvals/{approval_id}/decide", "gtm.modules.events.finance_api.decide_from_the_approvals_page"),
        ("POST", "/api/v2/events/finance/approvals/{approval_id}/comment", "gtm.modules.events.finance_api.comment_from_the_approvals_page"),
        ("GET", "/api/v2/events/approvals/{approval_id}", "gtm.modules.events.approval_api.approval_request_detail"),
        ("POST", "/api/v2/events/approvals/{approval_id}/notes", "gtm.modules.events.approval_api.add_approval_note"),
        ("GET", "/api/v2/events/spend", "gtm.modules.events.spend_api.event_spend"),
    ]
    assert len(finance_access.ALLOW_FINANCE) == 8
    real = {(m, r.path, f"{r.endpoint.__module__}.{r.endpoint.__qualname__}") for r in iter_route_contexts(app.routes) for m in r.methods or () if getattr(r, "endpoint", None)}
    assert {tuple(a) for a in finance_access.ALLOW_FINANCE} <= real
    # No other route is served by an allowed handler (the handler is the key, so a second URL for it would be allowed too).
    handlers = {a.endpoint for a in finance_access.ALLOW_FINANCE}
    assert {(m, p) for m, p, h in real if h in handlers} == {(a.method, a.path) for a in finance_access.ALLOW_FINANCE}


def test_the_check_reads_the_handler_the_router_chose_not_the_url_text():
    from gtm.modules.me.api import get_me

    class Route:
        endpoint = staticmethod(get_me)

    assert finance_access.finance_may("GET", {"route": Route(), "path": "/api/v2/accounts"})  # the url text is never looked at
    assert not finance_access.finance_may("POST", {"route": Route()})
    assert not finance_access.finance_may("GET", {})
    assert not finance_access.finance_may("GET", {"route": object()})
    assert finance_access.finance_may("get", {"route": Route()})


# ---- the whole-app sweep: every route that asks for a sign-in answers 403 to Finance, unless it is on the list ----

def _calls(dependant, found=None):
    found = set() if found is None else found
    for sub in dependant.dependencies:
        found.add(sub.call)
        _calls(sub, found)
    return found


def _signed_in_routes(app):
    """(method, path template) of every route that depends on one of the two sign-in dependencies; and the paths of those that don't."""
    from app.core.dependencies import get_current_user
    from gtm.platform.auth import current_actor, current_actor_writing_while_viewing_as

    guards = {get_current_user, current_actor, current_actor_writing_while_viewing_as}
    guarded: list[tuple[str, str]] = []
    open_paths: list[tuple[str, str]] = []
    for route in iter_route_contexts(app.routes):
        dependant = getattr(route, "dependant", None)
        if dependant is None:
            continue
        methods = sorted(m for m in (route.methods or ()) if m not in ("HEAD", "OPTIONS"))
        for method in methods:
            (guarded if _calls(dependant) & guards else open_paths).append((method, route.path))
    return guarded, open_paths


# Routes with no sign-in dependency, reviewed by hand one by one: Google sign-in and its callbacks, provider webhooks, routes that check
# their own key (the extension's, Watchtower's scoped token, the feedback build keys, the context service token, Studio's), health and metrics.
# A Finance token opens none of them as a person (their keys are not user sessions), and none returns a signed-in person's records.
# A new route here fails the test until someone has looked at it.
# GET /api/v2/oauth/reddit/callback: Reddit's redirect cannot carry a sign-in. The one-time state vouches for it (one use, only its hash kept, 10 minutes, constant-time compare,
# the person who asked must still be a marketing admin, a fixed redirect target), the same as the outreach inbox callback. It returns no record, only a redirect.
OPEN_ROUTES = """
GET /api/v1/auth/google/login
GET /api/v1/auth/google/callback
POST /api/v1/auth/exchange
POST /api/v1/enrichment/apollo-phone/{token}
POST /api/v1/webhooks/instantly
POST /api/v1/webhooks/fireflies
POST /api/v1/webhooks/tldv
POST /api/v1/webhooks/aircall
POST /api/v1/webhooks/rb2b
POST /api/v1/linkedin-leads
GET /api/v1/context/contact/{contact_id}
GET /api/v1/context/account/{company_id}
GET /api/v1/context/deal/{deal_id}
POST /api/v1/context/known-companies
POST /api/v1/studio/ping
POST /api/v1/studio/results
POST /api/v1/studio/post-results
POST /api/v1/signals/webhook/signado
GET /api/v1/linkedin/config
GET /api/v1/linkedin/send-queue
POST /api/v1/linkedin/send-queue/ack
GET /api/v1/linkedin/competitor-watch
POST /api/v1/linkedin/competitor-watch/results
GET /api/v1/linkedin/engage-checks
POST /api/v1/linkedin/engage-checks/ack
GET /api/v1/linkedin/verify-checks
POST /api/v1/linkedin/verify-checks/ack
POST /api/v1/linkedin/events
POST /api/v1/linkedin/health
POST /api/v1/linkedin/observed
POST /api/v1/linkedin/profile-pairs
POST /api/v1/linkedin/sweep-sent
POST /api/v1/linkedin/sweep-connections
POST /api/v1/linkedin/monitor
POST /api/v1/linkedin/diag
GET /api/v1/linkedin/history-config
POST /api/v1/linkedin/history/request
POST /api/v1/linkedin/history
GET /api/v1/linkedin/expectations/open
POST /api/v1/linkedin/expectations/{expectation_id}/observed
POST /api/v1/linkedin/expectations/{expectation_id}/closed
GET /api/v1/settings/email-sync/google/callback
GET /api/v1/personal-email-sync/callback
GET /api/v1/zippy/documents/{token}
GET /api/v2/outreach/inboxes/callback
GET /api/v2/oauth/reddit/callback
POST /api/v2/intake/leads
POST /api/v2/intake/feeds/{feed_id}/rows
POST /api/v2/intake/webhooks/framer/{form_key}
GET /api/v2/feedback/agent/tasks
POST /api/v2/feedback/agent/{feedback_id}/progress
GET /api/v2/feedback/agent/built
POST /api/v2/feedback/agent/live
POST /api/v2/intent/marketing-signals
POST /api/v2/email-events/brevo
POST /api/v2/events/intake/suggested
POST /api/v2/marketing/control/audits/callback
GET /metrics
GET /zippy_outputs/{filename:path}
GET /health
GET /
""".strip().splitlines()


def test_every_route_without_a_sign_in_dependency_is_one_of_the_reviewed_open_ones():
    from app.main import app

    _, open_paths = _signed_in_routes(app)
    assert sorted(f"{m} {p}" for m, p in open_paths) == sorted(OPEN_ROUTES)


def _urlize(path: str) -> str:
    path = re.sub(r"\{[^}:]+:path\}", "x", path)
    return re.sub(r"\{[^}]+\}", ZERO, path)


async def test_finance_gets_403_on_every_route_of_the_app_that_asks_for_a_sign_in_except_the_allow_list(full, db_session):
    finance, token = await person(db_session, "finance")
    guarded, _ = _signed_in_routes(full.app)
    assert len(guarded) > 600, len(guarded)  # the classic app and the rebuilt one, together
    allowed = {(a.method, a.path) for a in finance_access.ALLOW_FINANCE}
    refused = checked = 0
    wrong: list[tuple[str, str, int]] = []
    for method, path in sorted(set(guarded)):
        if (method, path) in allowed:
            continue
        response = await full.request(method, _urlize(path), headers=token, json={} if method in ("POST", "PUT", "PATCH", "DELETE") else None)
        checked += 1
        if response.status_code == 403 and REFUSAL in response.text:
            refused += 1
        else:
            wrong.append((method, path, response.status_code))
    assert not wrong, f"Finance got through, or was refused for another reason, on {len(wrong)} of {checked} routes: {wrong[:20]}"
    assert refused == checked > 600


# Real route templates (checked against the app below), across every area Finance must not reach.
REPRESENTATIVE = (
    # accounts, deals, prospects, contacts
    ("GET", "/api/v2/accounts"), ("GET", "/api/v1/companies/"), ("GET", "/api/v2/deals"), ("GET", "/api/v1/deals/"), ("GET", "/api/v2/prospects"), ("GET", "/api/v1/contacts/"), ("GET", "/api/v2/meetings"),
    # sequences, outreach
    ("GET", "/api/v2/sequences"), ("GET", "/api/v2/outreach/review/count"), ("GET", "/api/v2/mailboxes/me"), ("GET", "/api/v2/mailboxes/team"),
    # settings, users, team, permissions
    ("GET", "/api/v1/settings/workspace"), ("GET", "/api/v1/settings/report-sender"), ("GET", "/api/v2/access/permissions"), ("GET", "/api/v2/access/log"), ("GET", "/api/v1/auth/users"), ("GET", "/api/v1/auth/users/all"),
    ("POST", "/api/v1/auth/users"), ("POST", "/api/v1/auth/impersonate"), ("POST", "/api/v1/auth/extension/token"), ("PUT", "/api/v2/access/roles"),
    # the event: list, detail, checklist, logistics, passes, leads, accounts, the event page's own approval endpoints
    ("GET", "/api/v2/events"), ("POST", "/api/v2/events"), ("GET", "/api/v2/events/{event_id}/detail"), ("GET", "/api/v2/events/{event_id}/checklist"), ("GET", "/api/v2/events/{event_id}/logistics"),
    ("GET", "/api/v2/events/{event_id}/captured-leads"), ("GET", "/api/v2/events/{event_id}/accounts"), ("GET", "/api/v2/events/{event_id}/approvals"), ("GET", "/api/v2/events/{event_id}/payables"),
    ("POST", "/api/v2/events/approvals/{approval_id}/decide"), ("POST", "/api/v2/events/approvals/{approval_id}/answer"), ("POST", "/api/v2/events/approvals/{approval_id}/withdraw"), ("GET", "/api/v2/events/config"),
    # tasks, my day, search, the assistant, notifications, inbox
    ("GET", "/api/v2/tasks"), ("GET", "/api/v2/my-day"), ("GET", "/api/v1/search/global"), ("GET", "/api/v2/assistant/threads"), ("GET", "/api/v1/zippy/conversations"), ("GET", "/api/v2/notifications"), ("GET", "/api/v2/inbox"),
    # exports, reports, analytics, marketing, partnerships, the live stream
    ("GET", "/api/v1/contacts/export.csv"), ("POST", "/api/v2/accounts/export"), ("POST", "/api/v2/access/exports"), ("GET", "/api/v1/account-sourcing/export"), ("GET", "/api/v1/analytics/sales-dashboard"),
    ("GET", "/api/v2/analytics/funnel"), ("GET", "/api/v1/settings/sales-report"), ("GET", "/api/v2/marketing/accounts"), ("GET", "/api/v1/marketing/funnel"), ("GET", "/api/v2/partner-accounts"), ("GET", "/api/v1/deals/board/stream"),
    ("GET", "/api/v2/training"), ("GET", "/api/v2/feedback"), ("GET", "/api/v2/knowledge/search"), ("GET", "/api/v2/library"), ("GET", "/api/v1/admin/job-health"),
)


async def test_a_representative_list_of_real_routes_across_every_area_answers_403(full, db_session):
    _, token = await person(db_session, "finance")
    real = {(m, r.path) for r in iter_route_contexts(full.app.routes) for m in getattr(r, "methods", None) or ()}
    assert len(REPRESENTATIVE) >= 40 and set(REPRESENTATIVE) <= real, sorted(set(REPRESENTATIVE) - real)
    for method, path in REPRESENTATIVE:
        response = await full.request(method, _urlize(path), headers=token, json={} if method in ("POST", "PUT", "PATCH") else None)
        assert response.status_code == 403 and REFUSAL in response.text, (method, path, response.status_code)


async def test_path_tricks_do_not_get_finance_past_the_list(full, db_session):
    _, token = await person(db_session, "finance")
    for path in (
        "/api/v2/me/../accounts", "//api/v2/accounts", "/api/v2/accounts/", "/api/v2/events/approvals/", "/api/v2/events//approvals", "/api/v2/events/approvals%2F..%2Faccounts", "/api/v2/me%00/accounts",
        "/API/V2/accounts", "/api/v2/events/%61pprovals/../../accounts", "/api/v2/me;/accounts", "/api/v1/auth/me/../users", "/api/v2/events/approvals?x=/api/v2/me",
    ):
        response = await full.get(path, headers=token, follow_redirects=True)
        # Whatever the text of the url, a 200 is only ever one of the allowed routes answering as itself.
        assert response.status_code != 200 or response.url.path in ("/api/v2/events/approvals", "/api/v2/me"), (path, response.status_code, response.url.path)
    assert (await full.head("/api/v2/me", headers=token)).status_code in (403, 405)
    assert (await full.request("DELETE", "/api/v2/me", headers=token)).status_code in (403, 405)
    assert (await full.request("POST", "/api/v2/events/approvals", headers=token, json={})).status_code in (403, 405)


async def test_the_unauthenticated_and_the_wrong_token_cases_are_unchanged(full, db_session):
    assert (await full.get("/api/v2/events/approvals")).status_code == 401
    assert (await full.get("/api/v2/events/approvals", headers=bearer("not-a-token"))).status_code == 401
    finance, _ = await person(db_session, "finance")
    assert (await full.get("/api/v2/events/approvals", headers=bearer(token_for(finance, "finance", secret="x" * 40)))).status_code == 401
    # A token that SAYS admin for a Finance user is judged by the stored role, not the claim.
    assert (await full.get("/api/v2/accounts", headers=bearer(token_for(finance, "admin")))).status_code == 403


async def test_an_inactive_finance_account_is_refused_everywhere(full, db_session):
    gone, token = await person(db_session, "finance", is_active=False)
    for path in ("/api/v2/me", "/api/v2/events/approvals", "/api/v1/auth/me"):
        assert (await full.get(path, headers=token)).status_code == 401, path
    assert gone


# ---- what Finance may do ----

async def test_finance_boots_from_me_and_reads_the_approvals_page(full, db_session):
    finance, token = await person(db_session, "finance", "Fin")
    me = (await full.get("/api/v2/me", headers=token)).json()
    assert (me["role"], me["is_admin"], me["capabilities"]) == ("finance", False, ["view_event_finance"]) and me["impersonated_by"] is None
    classic = await full.get("/api/v1/auth/me", headers=token)
    assert classic.status_code == 200 and classic.json()["role"] == "finance"
    event, row = await event_with_request(db_session, chain=[finance])
    page = await full.get("/api/v2/events/approvals", headers=token)
    assert page.status_code == 200, page.text
    body = page.json()
    assert (body["waiting"], body["total"]) == (1, 1)
    item = body["items"][0]
    assert item["id"] == str(row.id) and item["event"]["name"] == "Example Summit" and item["event"]["city"] == "London" and item["event"]["organiser"] == "Example Organiser"
    assert (item["event"]["date_start"], item["event"]["date_end"]) == ("2026-12-01", "2026-12-03")
    assert (item["amount_cents"], item["currency"], item["purpose"], item["kind"], item["status"]) == (3_350_000, "USD", "Sponsorship package", "finance", "waiting")
    assert item["requested_by"]["name"] and item["created_at"] and item["can_decide"] is True and [p["id"] for p in item["still_needed"]] == [str(finance)]
    assert [(d["filename"], d["url"]) for d in item["documents"]] == [("Quote.pdf", "https://drive.google.com/file/d/abc/view")]
    # Only what a request needs: nothing of the event page.
    assert set(item) == {"id", "event", "kind", "status", "amount_cents", "currency", "purpose", "note", "requested_by", "created_at", "decided_at", "outcome", "decisions", "still_needed", "can_decide", "documents", "vendor"}
    assert set(item["event"]) == {"id", "name", "date_start", "date_end", "organiser", "city", "location"}


async def test_the_page_lists_newest_first_and_filters_to_what_is_still_open(full, db_session):
    finance, token = await person(db_session, "finance")
    admin = await make_user(db_session, role="admin")
    _, old = await event_with_request(db_session, chain=[finance], name="First", asked_by=admin)
    old.status, old.created_at = "approved", datetime(2026, 11, 1)
    _, newer = await event_with_request(db_session, chain=[finance], name="Second", asked_by=admin)
    newer.created_at = datetime(2026, 11, 10)
    _, paused = await event_with_request(db_session, chain=[finance], name="Third", asked_by=admin, kind="expense")
    paused.status, paused.created_at = "more_info", datetime(2026, 11, 12)
    await db_session.commit()
    everything = (await full.get("/api/v2/events/approvals", headers=token)).json()
    assert [i["event"]["name"] for i in everything["items"]] == ["Third", "Second", "First"] and (everything["waiting"], everything["total"]) == (2, 3)
    waiting = (await full.get("/api/v2/events/approvals?show=waiting", headers=token)).json()
    assert [i["event"]["name"] for i in waiting["items"]] == ["Third", "Second"]
    assert (await full.get("/api/v2/events/approvals?show=nonsense", headers=token)).status_code == 422


async def test_finance_decides_only_where_named_and_never_sees_the_event_page_in_the_answer(full, db_session):
    finance, token = await person(db_session, "finance")
    other_finance, other_token = await person(db_session, "finance", "Other")
    _, named = await event_with_request(db_session, chain=[finance])
    _, not_named = await event_with_request(db_session, chain=[other_finance], name="Elsewhere")
    _, no_chain = await event_with_request(db_session, chain=[], name="No chain")
    assert (await full.post(f"/api/v2/events/finance/approvals/{not_named.id}/decide", json={"decision": "approve"}, headers=token)).status_code == 403
    assert (await full.post(f"/api/v2/events/finance/approvals/{no_chain.id}/decide", json={"decision": "approve"}, headers=token)).status_code == 403  # admin-level only when no chain was set
    for row in (not_named, no_chain):
        await db_session.refresh(row)
        assert row.status == "waiting" and row.step == 0
    done = await full.post(f"/api/v2/events/finance/approvals/{named.id}/decide", json={"decision": "approve", "reason": "Within budget"}, headers=token)
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["status"] == "approved" and body["can_decide"] is False and body["decisions"][0]["decision"] == "approve" and body["decisions"][0]["decided_by"]["id"] == str(finance)
    assert not {"checklist", "logistics", "leads", "passes", "accounts", "history", "tabs", "approvals"} & set(body)
    assert (await full.post(f"/api/v2/events/finance/approvals/{named.id}/decide", json={"decision": "approve"}, headers=token)).status_code == 422  # already answered
    assert (await full.post(f"/api/v2/events/finance/approvals/{ZERO}/decide", json={"decision": "approve"}, headers=token)).status_code == 404
    assert (await full.post(f"/api/v2/events/finance/approvals/{named.id}/decide", json={"decision": "buy"}, headers=token)).status_code == 422
    assert other_token


async def test_a_reason_is_still_needed_to_reject_and_the_status_follows_the_decision(full, db_session):
    finance, token = await person(db_session, "finance")
    _, row = await event_with_request(db_session, chain=[finance])
    assert (await full.post(f"/api/v2/events/finance/approvals/{row.id}/decide", json={"decision": "reject"}, headers=token)).status_code == 422
    answered = await full.post(f"/api/v2/events/finance/approvals/{row.id}/decide", json={"decision": "reject", "reason": "Over the cap"}, headers=token)
    assert answered.status_code == 200 and answered.json()["status"] == "rejected"


async def test_a_comment_is_kept_with_who_and_when_and_changes_nothing(full, db_session):
    finance, token = await person(db_session, "finance", "Fin")
    _, row = await event_with_request(db_session, chain=[])  # Finance is not named, and may still leave a note
    posted = await full.post(f"/api/v2/events/finance/approvals/{row.id}/comment", json={"text": "  Is VAT recoverable?  "}, headers=token)
    assert posted.status_code == 200, posted.text
    body = posted.json()
    assert body["status"] == "waiting" and body["can_decide"] is False
    assert [(d["decision"], d["reason"], d["decided_by"]["name"]) for d in body["decisions"]] == [("comment", "Is VAT recoverable?", "Fin")]
    await db_session.refresh(row)
    assert (row.status, row.step, row.outcome) == ("waiting", 0, None)
    assert (await full.post(f"/api/v2/events/finance/approvals/{row.id}/comment", json={"text": "  "}, headers=token)).status_code == 422
    assert (await full.post(f"/api/v2/events/finance/approvals/{ZERO}/comment", json={"text": "x"}, headers=token)).status_code == 404
    assert await db_session.scalar(select(EventApprovalDecisionRecord.id).where(EventApprovalDecisionRecord.approval_id == row.id, EventApprovalDecisionRecord.decision == "comment", EventApprovalDecisionRecord.decided_by_id == finance))


async def test_finance_cannot_use_the_event_pages_own_approval_endpoints_that_answer_with_the_whole_event(full, db_session):
    finance, token = await person(db_session, "finance")
    event, row = await event_with_request(db_session, chain=[finance])
    for method, path, body in (
        ("POST", f"/api/v2/events/approvals/{row.id}/decide", {"decision": "approve"}), ("POST", f"/api/v2/events/approvals/{row.id}/answer", {"note": "x"}),
        ("POST", f"/api/v2/events/approvals/{row.id}/withdraw", None), ("GET", f"/api/v2/events/{event.id}/approvals", None), ("GET", f"/api/v2/events/{event.id}/detail", None),
        ("POST", f"/api/v2/events/{event.id}/approvals", {"kind": "expense", "description": "x"}),
    ):
        assert (await full.request(method, path, headers=token, json=body)).status_code == 403, (method, path)
    await db_session.refresh(row)
    assert row.status == "waiting"


# ---- the other roles are unchanged ----

async def test_the_approvals_page_is_for_finance_marketing_and_admins_not_for_reps(full, db_session):
    await event_with_request(db_session)
    for role, expected in (("finance", 200), ("marketing", 200), ("marketing_head", 200), ("admin", 200), ("sales_head", 200), ("ceo", 200), ("ae", 403), ("sdr", 403)):
        _, token = await person(db_session, role)
        assert (await full.get("/api/v2/events/approvals", headers=token)).status_code == expected, role


async def test_other_roles_still_reach_what_they_reached_before(full, db_session):
    for role in ("ae", "sdr", "marketing", "marketing_head", "admin", "sales_head", "ceo"):
        _, token = await person(db_session, role)
        for path in ("/api/v2/me", "/api/v1/auth/me", "/api/v2/events", "/api/v1/auth/users/all"):
            assert (await full.get(path, headers=token)).status_code == 200, (role, path)


async def test_marketing_cannot_decide_a_finance_approval_it_is_not_named_on_and_sees_the_old_endpoint_as_before(full, db_session):
    finance, _ = await person(db_session, "finance")
    marketing, market_token = await person(db_session, "marketing")
    event, row = await event_with_request(db_session, chain=[finance])
    assert (await full.post(f"/api/v2/events/finance/approvals/{row.id}/decide", json={"decision": "approve"}, headers=market_token)).status_code == 403
    assert (await full.post(f"/api/v2/events/approvals/{row.id}/decide", json={"decision": "approve"}, headers=market_token)).status_code == 403
    page = (await full.get("/api/v2/events/approvals", headers=market_token)).json()
    assert page["items"][0]["can_decide"] is False
    # The event page still answers as before for the people who run events.
    assert (await full.get(f"/api/v2/events/{event.id}/detail", headers=market_token)).status_code == 200
    # ... and an admin, who may answer when no chain was set, still can from either place.
    _, admin_token = await person(db_session, "admin")
    _, open_row = await event_with_request(db_session, chain=[], name="Open")
    assert (await full.post(f"/api/v2/events/finance/approvals/{open_row.id}/decide", json={"decision": "approve"}, headers=admin_token)).status_code == 200
    assert marketing


async def test_sdr_and_ae_still_cannot_use_the_new_actions(full, db_session):
    finance, _ = await person(db_session, "finance")
    _, row = await event_with_request(db_session, chain=[finance])
    for role in ("ae", "sdr"):
        _, token = await person(db_session, role)
        assert (await full.post(f"/api/v2/events/finance/approvals/{row.id}/decide", json={"decision": "approve"}, headers=token)).status_code == 403
        assert (await full.post(f"/api/v2/events/finance/approvals/{row.id}/comment", json={"text": "hi"}, headers=token)).status_code == 403


# ---- view as ----

async def test_an_admin_viewing_as_finance_sees_what_finance_sees_and_nothing_more(full, db_session):
    finance, _ = await person(db_session, "finance")
    admin, _ = await person(db_session, "admin")
    view = bearer(token_for(finance, "finance", impersonated_by=admin))
    me = (await full.get("/api/v2/me", headers=view)).json()
    assert me["role"] == "finance" and me["is_admin"] is False and me["impersonated_by"] == str(admin)
    assert (await full.get("/api/v2/events/approvals", headers=view)).status_code == 200
    for path in ("/api/v2/accounts", "/api/v2/events", "/api/v2/mailboxes/team", "/api/v1/auth/users"):
        assert (await full.get(path, headers=view)).status_code == 403, path
    _, row = await event_with_request(db_session, chain=[finance])
    # View-as is read only, so answering as Finance is refused too.
    assert (await full.post(f"/api/v2/events/finance/approvals/{row.id}/decide", json={"decision": "approve"}, headers=view)).status_code == 403
    await db_session.refresh(row)
    assert row.status == "waiting"


async def test_nobody_without_admin_rights_can_act_as_finance_or_through_finance(full, db_session):
    finance, _ = await person(db_session, "finance")
    marketing, _ = await person(db_session, "marketing")
    admin, _ = await person(db_session, "admin")
    # A non-admin behind a view-as token ends the session.
    assert (await full.get("/api/v2/events/approvals", headers=bearer(token_for(finance, "finance", impersonated_by=marketing)))).status_code == 401
    # Finance as the impersonator of an admin: not an admin, so the session is void.
    assert (await full.get("/api/v2/me", headers=bearer(token_for(admin, "admin", impersonated_by=finance)))).status_code == 401
    assert (await full.get("/api/v1/auth/me", headers=bearer(token_for(admin, "admin", impersonated_by=finance)))).status_code == 401
    # And Finance cannot start a view-as session.
    assert (await full.post("/api/v1/auth/impersonate", json={"user_id": str(admin)}, headers=bearer(token_for(finance, "finance")))).status_code == 403


# ---- who may give the role ----

async def test_only_admins_give_or_change_the_finance_role(full, db_session):
    manager, manager_token = await person(db_session, "ae")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'manage_users', true)"), {"u": manager})
    _, admin_token = await person(db_session, "admin")
    payload = {"email": f"fin-{uuid.uuid4().hex[:6]}@beacon.test", "name": "Fin Person", "role": "finance"}
    assert (await full.post("/api/v1/auth/users", json=payload, headers=manager_token)).status_code == 403
    created = await full.post("/api/v1/auth/users", json=payload, headers=admin_token)
    assert created.status_code == 200 and created.json()["role"] == "finance", created.text
    target = created.json()["id"]
    assert (await full.patch(f"/api/v1/auth/users/{target}", json={"role": "ae"}, headers=manager_token)).status_code == 403
    assert (await full.patch(f"/api/v1/auth/users/{target}", json={"role": "ae"}, headers=admin_token)).status_code == 200
    ordinary, _ = await person(db_session, "sdr")
    assert (await full.patch(f"/api/v1/auth/users/{ordinary}", json={"role": "finance"}, headers=manager_token)).status_code == 403
    assert (await full.patch(f"/api/v1/auth/users/{ordinary}", json={"role": "finance"}, headers=admin_token)).status_code == 200


async def test_a_finance_person_can_be_named_in_an_approval_order_by_role_or_by_name(db_session):
    from gtm.modules.events import config

    finance = await make_user(db_session, role="finance")
    admin = await make_user(db_session, role="admin")
    saved = await config.save(db_session, admin, approval_chain={"finance": [{"user_id": str(finance)}, {"role": "finance"}]}, tasks_enabled=None, now=NOW)
    assert saved["approval_chain"]["finance"] == [{"user_id": str(finance)}, {"role": "finance"}]


async def test_the_assistant_never_falls_back_to_an_admin_profile_for_finance():
    from gtm.modules.assistant import profiles

    assert profiles.for_role("finance").key != "manager" and profiles.role_label("finance") == "Finance"


async def test_negative_control_the_sweep_would_notice_a_missing_check(full, db_session, monkeypatch):
    """With the check switched off Finance would read accounts: so the 403s above are the allow-list's doing, not an accident of the data."""
    from gtm.platform import auth

    _, token = await person(db_session, "finance")
    assert (await full.get("/api/v2/accounts", headers=token)).status_code == 403
    monkeypatch.setattr(auth, "finance_may", lambda method, scope: True)
    assert (await full.get("/api/v2/accounts", headers=token)).status_code != 403
