"""X-6 (a): Suggested chains: a dry run, an apply that never overwrites, no name in the code, an admin-only button, and the stand-in for an approver who is away."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from gtm.modules.content import suggested
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

pytestmark = pytest.mark.usefixtures("unseeded_chains")

MARKETING = {workspace.HEADER: "marketing"}
PARTNER = {workspace.HEADER: "partner"}
PIECES, SETTINGS = "/api/v2/content-pieces", "/api/v2/content-pieces/settings"
PREVIEW, APPLY = f"{SETTINGS}/suggested-chains/preview", f"{SETTINGS}/suggested-chains/apply"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), **MARKETING}


def _by_kind(body):
    return {k["kind"]: k for k in body["kinds"]}


async def test_the_dry_run_lists_every_kind_and_writes_nothing(api, db_session):
    _, admin = await _admin(db_session)
    seo, _ = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    done = await api.post(PREVIEW, headers=admin, json={"seo": str(seo), "head": str(head), "keeper": str(seo), "final": str(head)})
    assert done.status_code == 200, done.text
    kinds = _by_kind(done.json())
    assert len(kinds) == len(suggested.TEMPLATES) and {k["state"] for k in kinds.values()} == {"create"}
    assert [s["who"] for s in kinds["comparison_page"]["steps"]] == ["the piece's author", "the product reviewer", "the SEO reviewer", "the head of marketing"]
    assert (await api.get(SETTINGS, headers=admin)).json()["chains"] == {}  # nothing was written


async def test_apply_fills_empty_kinds_and_never_overwrites_a_chain_that_exists(api, db_session):
    _, admin = await _admin(db_session)
    seo, _ = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    own = [{"label": "Mine", "approver_id": str(head)}]
    await api.put(SETTINGS, headers=admin, json={"chains": {"page": own}})
    applied = await api.post(APPLY, headers=admin, json={"seo": str(seo), "head": str(head), "keeper": str(seo), "final": str(head)})
    assert applied.status_code == 200, applied.text
    kinds = _by_kind(applied.json())
    assert kinds["page"]["state"] == "skip" and kinds["article"]["state"] == "create"
    saved = (await api.get(SETTINGS, headers=admin)).json()["chains"]
    assert [s["label"] for s in saved["page"]] == ["Mine"]  # untouched
    assert [s["label"] for s in saved["article"]] == ["Writer check", "SEO check", "Head approval"] and saved["article"][1]["approver"]["id"] == str(seo)
    assert saved["comparison_page"][1]["role"] == "product" and saved["comparison_page"][1]["optional"] is False  # a required step: nobody named, so it stops sending
    assert saved["case_study"][2]["optional"] is True  # the client step is skipped when nobody holds it
    again = _by_kind((await api.post(APPLY, headers=admin, json={"seo": str(seo), "head": str(head), "keeper": str(seo), "final": str(head)})).json())
    assert {k["state"] for k in again.values()} == {"skip"}  # a second click changes nothing


async def test_a_kind_whose_seat_is_empty_is_reported_not_guessed(api, db_session):
    _, admin = await _admin(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    kinds = _by_kind((await api.post(APPLY, headers=admin, json={"head": str(head)})).json())
    assert kinds["page"]["state"] == "blocked" and "SEO reviewer" in kinds["page"]["reason"]
    assert kinds["post"]["state"] == "create"  # it needs only the head
    saved = (await api.get(SETTINGS, headers=admin)).json()["chains"]
    assert "page" not in saved and "post" in saved


async def test_a_person_must_be_an_active_teammate_and_only_an_admin_can_use_it(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    assert (await api.post(PREVIEW, headers=mine, json={"head": str(head)})).status_code == 403
    assert (await api.post(APPLY, headers=mine, json={"head": str(head)})).status_code == 403
    gone = "00000000-0000-0000-0000-000000000001"
    assert (await api.post(PREVIEW, headers=admin, json={"head": gone})).status_code == 422


async def test_ae_sdr_partnerships_and_viewer_get_403(api, db_session):
    head = await make_user(db_session, role="marketing_head")
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in ({}, MARKETING, PARTNER):
            auth = {**bearer(token_for(user, role)), **headers}
            for url in (PREVIEW, APPLY):
                assert (await api.post(url, headers=auth, json={"head": str(head)})).status_code == 403, (role, url, headers)


async def test_the_stand_in_takes_the_awayers_steps_only_while_on_and_only_for_the_chosen_kinds(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    raghav, raghav_h = await _marketer(db_session, "marketing_head")
    harika, harika_h = await _marketer(db_session)
    await api.put(SETTINGS, headers=admin, json={"chains": {"article": [{"label": "Head approval", "approver_id": str(raghav)}], "page": [{"label": "Head approval", "approver_id": str(raghav)}]}})
    off = await api.put(SETTINGS, headers=admin, json={"delegate": {"from_id": str(raghav), "to_id": str(harika), "kinds": ["article"], "away": False}})
    assert off.status_code == 200 and off.json()["delegate"]["away"] is False
    piece = (await api.post(PIECES, headers=mine, json={"title": "A", "kind": "article", "body": "x"})).json()["id"]
    sent = (await api.post(f"{PIECES}/{piece}/submit", headers=mine)).json()
    assert sent["approver"]["id"] == str(raghav)  # off by default: nothing moves
    await api.put(SETTINGS, headers=admin, json={"delegate": {"from_id": str(raghav), "to_id": str(harika), "kinds": ["article"], "away": True}})
    other = (await api.post(PIECES, headers=mine, json={"title": "B", "kind": "article", "body": "x"})).json()["id"]
    moved = (await api.post(f"{PIECES}/{other}/submit", headers=mine)).json()
    assert moved["approver"]["id"] == str(harika)
    assert (await api.post(f"{PIECES}/{other}/approve", headers=harika_h)).json()["status"] == "approved"
    page = (await api.post(PIECES, headers=mine, json={"title": "C", "kind": "page", "body": "x"})).json()["id"]
    assert (await api.post(f"{PIECES}/{page}/submit", headers=mine)).json()["approver"]["id"] == str(raghav)  # a kind it does not cover


async def test_switching_the_stand_in_on_needs_every_field(api, db_session):
    _, admin = await _admin(db_session)
    raghav, _ = await _marketer(db_session, "marketing_head")
    assert (await api.put(SETTINGS, headers=admin, json={"delegate": {"from_id": str(raghav), "kinds": ["article"], "away": True}})).status_code == 422


async def test_a_newsletter_gets_the_writer_then_head_chain_and_a_saved_one_is_left_alone(api, db_session):
    _, admin = await _admin(db_session)
    seo, _ = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    done = await api.post(PREVIEW, headers=admin, json={"seo": str(seo), "head": str(head), "keeper": str(seo), "final": str(head)})
    assert [s["who"] for s in _by_kind(done.json())["newsletter"]["steps"]] == ["the piece's author", "the head of marketing"]
    own = [{"label": "Mine", "approver_id": str(head)}]
    await api.put(SETTINGS, headers=admin, json={"chains": {"newsletter": own}})
    applied = await api.post(APPLY, headers=admin, json={"seo": str(seo), "head": str(head), "keeper": str(seo), "final": str(head)})
    assert _by_kind(applied.json())["newsletter"]["state"] != "create"
    assert [s["label"] for s in (await api.get(SETTINGS, headers=admin)).json()["chains"]["newsletter"]] == ["Mine"]
