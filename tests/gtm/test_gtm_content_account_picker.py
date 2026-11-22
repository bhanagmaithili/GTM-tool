"""Case studies and founder posts on the new piece page: the picker reuses the old drawer's account list (client-facts customers) and saves the choice on the piece through the existing piece change (account_id, byline_id). A link only:
nothing is sent. YouTube is marked posted by hand."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_user, token_for

M = {workspace.HEADER: "marketing"}


def _customers(monkeypatch):
    """Every account counts as a customer here (that is worked out from Closed Won deals in Sales, read-only, and has its own tests)."""
    from gtm.modules.client_facts import service as facts
    from gtm.modules.content import links

    async def customer_ids(session, ids):
        return set(ids)

    async def need_customer(session, account_id):
        return None

    monkeypatch.setattr(facts, "customer_ids", customer_ids)
    monkeypatch.setattr(facts, "need_customer", need_customer)
    monkeypatch.setattr(links.facts, "need_customer", need_customer)


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role, name="Harika")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:i, 'marketing_workspace', true)"), {"i": user})
    await session.commit()
    return user, {**bearer(token_for(user, role)), **M}


async def test_the_choice_is_saved_on_the_piece_through_the_existing_change(api, db_session, monkeypatch):
    _customers(monkeypatch)
    owner = await make_user(db_session, role="ae", name="Olive Owner")
    account = await make_account(db_session, name="Encore Health", assigned_to_id=owner)
    await db_session.commit()
    user, h = await _marketer(db_session)
    approver = await make_user(db_session, role="marketing_head")
    made = (await api.post("/api/v2/content-pieces", headers=h, json={"title": "Encore case study", "kind": "case_study", "body": "Draft", "approver_id": str(approver)})).json()
    assert made["account"] is None
    saved = (await api.patch(f"/api/v2/content-pieces/{made['id']}", headers=h, json={"account_id": str(account)})).json()
    assert saved["account"]["name"] == "Encore Health"
    assert (await api.patch(f"/api/v2/content-pieces/{made['id']}", headers=h, json={"account_id": None})).json()["account"] is None


async def test_a_founder_post_saves_the_person_it_is_for_through_the_existing_change(api, db_session):
    _, h = await _marketer(db_session)
    person = await make_user(db_session, role="marketing", name="Rakesh Founder")
    approver = await make_user(db_session, role="marketing_head")
    made = (await api.post("/api/v2/content-pieces", headers=h, json={"title": "Founder note", "kind": "founder_post", "body": "Draft", "approver_id": str(approver)})).json()
    assert made["byline"] is None
    saved = (await api.patch(f"/api/v2/content-pieces/{made['id']}", headers=h, json={"byline_id": str(person)})).json()
    assert saved["byline"]["name"] == "Rakesh Founder"


async def test_a_youtube_video_is_marked_posted_by_hand_with_a_video_address_even_while_the_old_tool_is_on(api, db_session, monkeypatch):
    from gtm.modules.content import tool_publish_flow
    from gtm.modules.marketing_plan import seed

    async def tool_is_on(session, piece):
        return True  # the old YouTube tool "reports back"; the new flow does not use it

    monkeypatch.setattr(tool_publish_flow, "by_tool_only", tool_is_on)
    await seed.apply(db_session, dry_run=False)
    await db_session.execute(text("UPDATE mp_channel SET new_flow = true WHERE name ILIKE 'YouTube%'"))
    admin = await make_user(db_session, role="admin")
    for cap in ("marketing_workspace", "marketing_admin"):
        await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:i, :c, true)"), {"i": admin, "c": cap})
    await db_session.commit()
    h = {**bearer(token_for(admin, "admin")), **M}
    made = (await api.post("/api/v2/content-pieces", headers=h, json={"title": "Encore demo video", "kind": "video", "body": "Script", "channel": "YouTube", "approver_id": str(await make_user(db_session, role="marketing_head"))})).json()
    pid = made["id"]
    await db_session.execute(text("UPDATE content_pieces SET status = 'approved', approved_at = now() WHERE id = :i"), {"i": pid})
    await db_session.commit()
    rows = (await api.get("/api/v2/content-publish", headers=h)).json()["rows"]
    assert [(r["destination"], r["can_mark_posted"]) for r in rows] == [("youtube", True)] and "YouTube" in rows[0]["note"]
    mark = f"/api/v2/content-publish/{pid}/mark-posted"
    assert (await api.post(mark, headers=h, json={"url": ""})).status_code == 422
    done = await api.post(mark, headers=h, json={"url": "https://youtu.be/test-video"})
    assert done.status_code == 200, done.text
    assert (done.json()["status"], done.json()["posted_url"]) == ("posted", "https://youtu.be/test-video")
