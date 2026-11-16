"""Community cards (Marketing, P-17): a card makes the owner's task, Mark as answered needs the reply link and closes the task, the weekly count reads answered cards, Marketing only."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/community-cards"
CARD = {"platform": "reddit", "thread_url": "https://reddit.com/r/sales/comments/abc", "question": "How do we shorten implementation timelines?", "asked_by_name": "u/pm_jo", "suggested_reply": "Start from the SOW."}


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def test_a_card_makes_the_owners_task_and_marking_it_answered_needs_the_link_and_closes_the_task(api, db_session):
    me, mine = await _marketer(db_session)
    owner, theirs = await _marketer(db_session)
    account = await make_account(db_session, name="Encore Co")

    made = await api.post(URL, headers=mine, json={**CARD, "owner_id": str(owner), "account_id": str(account)})
    assert made.status_code == 201, made.text
    card = made.json()
    assert card["status"] == "new" and card["owner"]["id"] == str(owner) and card["account"]["name"] == "Encore Co" and card["task_id"] and card["can_change"] is False  # the creator is not the owner

    queue = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=theirs)).json()["items"]
    assert [t["title"] for t in queue] == ["Answer on Reddit: How do we shorten implementation timelines?"]  # in the owner's Marketing tasks
    assert (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=mine)).json()["items"] == []

    assert (await api.post(f"{URL}/{card['id']}/answered", headers=mine, json={"answer_url": "https://reddit.com/x"})).status_code == 403  # not the owner
    assert (await api.post(f"{URL}/{card['id']}/answered", headers=theirs, json={"answer_url": "reddit.com/x"})).status_code == 422  # not a web link
    assert (await api.post(f"{URL}/{card['id']}/answered", headers=theirs, json={"answer_url": ""})).status_code == 422  # required

    done = await api.post(f"{URL}/{card['id']}/answered", headers=theirs, json={"answer_url": "https://reddit.com/r/sales/comments/abc/def"})
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "answered" and done.json()["answer_url"].endswith("/def") and done.json()["answered_by"]["id"] == str(owner) and done.json()["can_change"] is False
    assert (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=theirs)).json()["items"] == []  # the task closed with it
    assert (await api.post(f"{URL}/{card['id']}/skip", headers=theirs, json={})).status_code == 409  # a closed card is final
    assert (await api.patch(f"{URL}/{card['id']}", headers=theirs, json={"question": "x"})).status_code == 409


async def test_the_weekly_count_reads_answered_cards_and_skipped_ones_do_not_count(api, db_session):
    _, mine = await _marketer(db_session)
    first = (await api.post(URL, headers=mine, json=CARD)).json()
    second = (await api.post(URL, headers=mine, json={**CARD, "platform": "slack"})).json()
    third = (await api.post(URL, headers=mine, json={**CARD, "platform": "forum"})).json()
    assert (await api.get(f"{URL}/summary", headers=mine)).json()["answered_this_week"] == 0

    await api.post(f"{URL}/{first['id']}/answered", headers=mine, json={"answer_url": "https://x.example/a"})
    skipped = await api.post(f"{URL}/{second['id']}/skip", headers=mine, json={"reason": "Not about us"})
    assert skipped.json()["status"] == "skipped" and skipped.json()["skip_reason"] == "Not about us"

    summary = (await api.get(f"{URL}/summary", headers=mine)).json()
    assert (summary["answered_this_week"], summary["open"], len(summary["weeks"])) == (1, 1, 8) and summary["weeks"][0]["answered"] == 1
    listed = (await api.get(f"{URL}?status=new", headers=mine)).json()
    assert [c["id"] for c in listed] == [third["id"]]


async def test_an_owner_or_admin_changes_a_new_card_and_bad_input_is_refused(api, db_session):
    _, mine = await _marketer(db_session)
    _, other = await _marketer(db_session)
    admin = await make_user(db_session, role="admin")
    admin_headers = {**bearer(token_for(admin, "admin")), **MARKETING}
    card = (await api.post(URL, headers=mine, json=CARD)).json()

    assert (await api.patch(f"{URL}/{card['id']}", headers=other, json={"question": "x"})).status_code == 403
    changed = await api.patch(f"{URL}/{card['id']}", headers=mine, json={"suggested_reply": "  ", "asked_by_name": "u/new"})
    assert changed.status_code == 200 and changed.json()["suggested_reply"] is None and changed.json()["asked_by_name"] == "u/new"
    assert (await api.patch(f"{URL}/{card['id']}", headers=admin_headers, json={"question": "Reworded"})).json()["question"] == "Reworded"  # an admin may
    assert (await api.patch(f"{URL}/{card['id']}", headers=mine, json={"question": " "})).status_code == 422
    assert (await api.post(URL, headers=mine, json={**CARD, "thread_url": "javascript:alert(1)"})).status_code == 422
    assert (await api.post(URL, headers=mine, json={**CARD, "owner_id": "00000000-0000-0000-0000-000000000000"})).status_code == 404
    assert (await api.post(URL, headers=mine, json={**CARD, "question": "   "})).status_code == 422


async def test_only_marketing_reaches_community_cards_under_any_workspace_header(api, db_session):
    _, mine = await _marketer(db_session)
    card = (await api.post(URL, headers=mine, json=CARD)).json()
    calls = [("get", URL, None), ("get", f"{URL}/summary", None), ("post", URL, CARD), ("patch", f"{URL}/{card['id']}", {"question": "x"}),
             ("post", f"{URL}/{card['id']}/answered", {"answer_url": "https://x.example"}), ("post", f"{URL}/{card['id']}/skip", {})]  # fmt: skip
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for header in ({}, MARKETING, {workspace.HEADER: "partner"}):
            headers = {**bearer(token_for(user, role)), **header}
            for method, path, body in calls:
                response = await getattr(api, method)(path, headers=headers, **({"json": body} if body is not None else {}))
                assert response.status_code == 403, (role, header, method, path, response.status_code)
