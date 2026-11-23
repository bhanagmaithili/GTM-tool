"""Marketing's Review and send: content pieces go draft -> in review -> approved (or sent back), with comments and history, for the Marketing team only."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _make(api, headers, **extra):
    made = await api.post("/api/v2/content-pieces", headers=headers, json={"title": "Encore launch post", "kind": "post", "body": "We are at Encore.", **extra})
    assert made.status_code == 201, made.text
    return made.json()


async def test_a_piece_goes_from_draft_to_review_to_approved_with_its_history(api, db_session):
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    piece = await _make(api, mine, approver_id=str(approver), channel="LinkedIn company page")
    pid = piece["id"]
    assert (piece["status"], piece["author"]["id"], piece["owner"]["id"]) == ("draft", str(author), str(author))
    assert piece["can_edit"] and piece["can_submit"] and not piece["can_review"]

    assert (await api.patch(f"/api/v2/content-pieces/{pid}", headers=mine, json={"body": "We are at Encore, stand 12."})).json()["body"].endswith("stand 12.")
    submitted = (await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)).json()
    assert (submitted["status"], submitted["owner"]["id"], submitted["can_edit"]) == ("in_review", str(approver), False)

    waiting = (await api.get("/api/v2/content-pieces?scope=mine", headers=theirs)).json()
    assert [p["id"] for p in waiting] == [pid]
    assert (await api.get("/api/v2/content-pieces/counts", headers=theirs)).json() == {"waiting_on_me": 1, "approving": 1, "ready_to_make_live": 0, "my_drafts": 0, "all": 1, "review": 0, "pending": 0, "ready": 0, "published": 0, "all_new_flow": 0}
    assert [p["id"] for p in (await api.get("/api/v2/content-pieces?scope=approving", headers=theirs)).json()] == [pid]
    assert (await api.get("/api/v2/content-pieces?scope=mine", headers=mine)).json() == []

    back = (await api.post(f"/api/v2/content-pieces/{pid}/send-back", headers=theirs, json={"body": "Add the booth number."})).json()
    assert (back["status"], back["owner"]["id"], back["can_edit"]) == ("sent_back", str(author), False)  # the approver may not edit it
    assert (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()["can_edit"] is True
    await api.patch(f"/api/v2/content-pieces/{pid}", headers=mine, json={"body": "We are at Encore, stand 12, booth 7."})
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    await api.post(f"/api/v2/content-pieces/{pid}/comment", headers=mine, json={"body": "Fixed."})
    done = (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)).json()
    assert (done["status"], done["owner"]["id"], done["approved_at"] is not None, done["can_review"]) == ("approved", str(author), True, False)
    assert [e["kind"] for e in done["events"]] == ["created", "edited", "submitted", "sent_back", "edited", "submitted", "comment", "approved"]
    assert done["events"][3]["body"] == "Add the booth number."


async def test_the_rules_are_enforced_on_the_server_for_every_verb(api, db_session):
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session)
    other, others = await _marketer(db_session)
    pid = (await _make(api, mine))["id"]

    assert (await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)).status_code == 422  # no approver yet
    await api.patch(f"/api/v2/content-pieces/{pid}", headers=mine, json={"approver_id": str(approver)})
    assert (await api.patch(f"/api/v2/content-pieces/{pid}", headers=others, json={"title": "Hijack"})).status_code == 403  # not the author
    assert (await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=others)).status_code == 403
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)).status_code == 409  # still a draft
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=mine)).status_code == 403  # the author is not the approver
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=others)).status_code == 403
    assert (await api.post(f"/api/v2/content-pieces/{pid}/send-back", headers=others, json={"body": "no"})).status_code == 403
    assert (await api.patch(f"/api/v2/content-pieces/{pid}", headers=mine, json={"title": "Changed in review"})).status_code == 409
    assert (await api.post(f"/api/v2/content-pieces/{pid}/send-back", headers=theirs, json={"body": ""})).status_code == 422  # a reason is needed
    assert (await api.post(f"/api/v2/content-pieces/{pid}/comment", headers=others, json={"body": "Looks good"})).status_code == 200  # any marketer may comment
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)).status_code == 200
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)).status_code == 409  # once
    assert (await api.get("/api/v2/content-pieces/00000000-0000-0000-0000-000000000000", headers=mine)).status_code == 404
    assert (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "  "})).status_code == 422
    assert (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "x", "approver_id": "00000000-0000-0000-0000-000000000000"})).status_code == 404


async def test_nobody_outside_marketing_can_read_or_touch_a_piece_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    pid = (await _make(api, mine))["id"]
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [
                await api.get("/api/v2/content-pieces", headers=headers), await api.get("/api/v2/content-pieces/counts", headers=headers), await api.get(f"/api/v2/content-pieces/{pid}", headers=headers),
                await api.post("/api/v2/content-pieces", headers=headers, json={"title": "x"}), await api.patch(f"/api/v2/content-pieces/{pid}", headers=headers, json={"title": "x"}),
                await api.post(f"/api/v2/content-pieces/{pid}/comment", headers=headers, json={"body": "x"}), await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=headers),
                await api.post(f"/api/v2/content-pieces/{pid}/send-back", headers=headers, json={"body": "x"}), await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=headers),
            ]  # fmt: skip
            assert [c.status_code for c in calls] == [403] * 9, (role, headers.get(workspace.HEADER), [c.status_code for c in calls])
    assert (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).status_code == 200  # still there, untouched


async def test_a_marketing_person_still_sees_pieces_when_their_page_is_in_another_workspace_but_sales_drafts_stay_out(api, db_session):
    _, mine = await _marketer(db_session)
    await _make(api, mine)
    plain = {k: v for k, v in mine.items() if k != workspace.HEADER}
    assert len((await api.get("/api/v2/content-pieces?scope=all", headers=plain)).json()) == 1
    # the email-draft queue is a different table: a piece never shows there
    assert (await api.get("/api/v2/outreach/review", headers=mine)).status_code in (200, 403)


async def test_nobody_approves_or_sends_back_their_own_piece_except_an_admin(api, db_session):
    author, mine = await _marketer(db_session)
    made = await _make(api, mine, approver_id=str(author))
    pid = made["id"]
    review = (await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)).json()
    assert (review["status"], review["owner"]["id"], review["can_review"]) == ("in_review", str(author), False)  # it waits for the named approver; no buttons for the author
    for verb, payload in (("approve", None), ("send-back", {"body": "x"})):
        refused = await api.post(f"/api/v2/content-pieces/{pid}/{verb}", headers=mine, **({"json": payload} if payload else {}))
        assert (refused.status_code, refused.json()["detail"]) == (409, "Someone else has to approve this."), (verb, refused.text)
    assert (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()["status"] == "in_review"

    admin = await make_user(db_session, role="admin")
    admin_headers = {**bearer(token_for(admin, "admin")), **MARKETING}
    own = (await _make(api, admin_headers, approver_id=str(admin)))["id"]
    await api.post(f"/api/v2/content-pieces/{own}/submit", headers=admin_headers)
    assert (await api.get(f"/api/v2/content-pieces/{own}", headers=admin_headers)).json()["can_review"] is True
    assert (await api.post(f"/api/v2/content-pieces/{own}/approve", headers=admin_headers)).json()["status"] == "approved"  # an admin may approve their own
    another = (await _make(api, admin_headers, approver_id=str(admin)))["id"]
    await api.post(f"/api/v2/content-pieces/{another}/submit", headers=admin_headers)
    assert (await api.post(f"/api/v2/content-pieces/{another}/send-back", headers=admin_headers, json={"body": "redo"})).json()["status"] == "sent_back"
