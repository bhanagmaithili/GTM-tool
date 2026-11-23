"""Phase 1 content fixes, backend (hand D): ONE link rule by action, My day as one path of new-flow pieces, the Pieces page's Review / Approved views and counts, comments that quote and resolve and ring the author's bell, an Approve note, and old-flow pieces left out of the lists. Nothing is sent or posted."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from gtm.modules.content import comments, piece_link
from gtm.modules.marketing_plan import seed
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_pieces import MARKETING, _make, _marketer

PIECES = "/api/v2/content-pieces"
NEW, OLD = "Pillar pages (5)", "LinkedIn company page"
A = uuid.uuid4()


async def _flow_on(db):
    await seed.apply(db, dry_run=False)
    await db.execute(text("UPDATE mp_channel SET new_flow = true WHERE name LIKE 'Pillar pages%'"))
    await db.commit()


async def _two(db):
    author, mine = await _marketer(db)
    approver, theirs = await _marketer(db, "marketing_head")
    return author, mine, approver, theirs


async def _piece(api, headers, approver, channel=NEW, **extra):
    return (await _make(api, headers, approver_id=str(approver), channel=channel, **extra))["id"]


def test_the_one_link_rule_by_state():
    tab = lambda status, mine=True: piece_link.piece_path(A, status, mine)  # noqa: E731
    want = lambda t: f"/marketing/pieces?tab={t}&piece={A}"  # noqa: E731
    assert [tab(s) for s in ("draft", "sent_back", "in_review")] == [want("review")] * 3 and tab("in_review", False) == want("pending")
    assert tab("approved") == tab("approved", False) == want("ready") and tab("posted") == tab("posted", False) == want("published")
    assert [piece_link.bell_path(k, A) for k in ("piece_to_review", "piece_sent_back", "piece_approved_make_live", "piece_comment", "theme_needed")] == [want("review"), want("review"), want("ready"), want("review"), None]


async def test_the_link_follows_the_viewer_author_reviewer_and_other(api, db_session):
    from gtm.modules.content import pieces_view, service

    await _flow_on(db_session)
    author, mine, approver, theirs = await _two(db_session)
    other, _ = await _marketer(db_session)
    pid = await _piece(api, mine, approver, title="Linked")

    async def links():
        piece = await service.get(db_session, uuid.UUID(pid))
        return [(await pieces_view.link_for(db_session, piece, who)).split("&")[0].split("=")[1] for who in (author, approver, other)]

    assert await links() == ["review", "pending", "pending"]  # a draft is its author's
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    assert await links() == ["pending", "review", "pending"]
    await api.post(f"{PIECES}/{pid}/comment", headers=theirs, json={"body": "Change it."})
    assert await links() == ["review", "pending", "pending"]  # back with the author
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    assert await links() == ["pending", "review", "pending"]
    await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    assert await links() == ["ready"] * 3
    await db_session.execute(text("UPDATE content_pieces SET status = 'posted' WHERE id = :i"), {"i": pid})
    await db_session.commit()
    db_session.expire_all()
    assert await links() == ["published"] * 3


def test_a_comment_body_round_trips_and_a_plain_body_is_a_system_line_never_open():
    assert comments.decode("Written by hand: no agent draft was asked for.") == {"text": "Written by hand: no agent draft was asked for.", "quote": None, "prefix": None, "suffix": None, "closed": True}
    assert comments.decode('{"text": broken')["closed"] is True and not comments.is_comment("Plain words.")
    body = comments.encode("Say it softer.", "hard sell", "a ", " here", False)
    assert comments.is_comment(body) and comments.decode(body) == {"text": "Say it softer.", "quote": "hard sell", "prefix": "a ", "suffix": " here", "closed": False}
    assert comments.decode(comments.encode("No quote."))["closed"] is False and comments.decode(comments.encode("Note.", closed=True))["closed"] is True


async def test_the_views_partition_new_flow_pieces_and_the_counts_add_up(api, db_session):
    await _flow_on(db_session)
    _, mine, approver, theirs = await _two(db_session)
    draft = await _piece(api, mine, approver, title="New draft")
    sent = await _piece(api, mine, approver, title="Sent for review")
    await api.post(f"{PIECES}/{sent}/submit", headers=mine)
    done = await _piece(api, mine, approver, title="Approved one")
    await api.post(f"{PIECES}/{done}/submit", headers=mine)
    await api.post(f"{PIECES}/{done}/approve", headers=theirs)
    posted = await _piece(api, mine, approver, title="Posted one")
    await db_session.execute(text("UPDATE content_pieces SET status = 'posted' WHERE id = :i"), {"i": posted})
    await db_session.commit()
    old = await _piece(api, mine, approver, channel=OLD, title="Old flow draft")
    ids = lambda r: {p["id"] for p in r.json()}  # noqa: E731
    expect = {"review": {draft}, "pending": {sent}, "ready": {done}, "published": {posted}}
    for who, want in ((mine, {**expect, "review": {draft}, "pending": {sent}}), (theirs, {**expect, "review": {sent}, "pending": set()})):
        for view, rows in want.items():
            got = await api.get(f"{PIECES}?view={view}", headers=who)
            assert got.status_code == 200 and ids(got) == rows, (view, who is mine)
        everything = ids(await api.get(f"{PIECES}?view=all", headers=who))
        assert everything == {draft, sent, done, posted} and old not in everything
        n = (await api.get(f"{PIECES}/counts", headers=who)).json()
        assert [n[k] for k in ("review", "pending", "ready", "published", "all_new_flow")] == [len(want[k]) for k in ("review", "pending", "ready", "published")] + [4]
        assert n["review"] + n["pending"] + n["ready"] + n["published"] == (4 if who is mine else 3)  # a draft someone else wrote is in All only
    assert old in ids(await api.get(f"{PIECES}?scope=all", headers=mine))  # the old scope list is unchanged (only the new views leave old-flow pieces out)
    assert ids(await api.get(f"{PIECES}?view=review&status=draft", headers=mine)) == {draft}
    assert (await api.get(f"{PIECES}?view=nonsense", headers=mine)).status_code == 422


async def test_with_no_new_flow_channel_the_views_are_empty(api, db_session):
    _, mine, approver, _ = await _two(db_session)
    await _piece(api, mine, approver)
    assert (await api.get(f"{PIECES}?view=all", headers=mine)).json() == []
    assert (await api.get(f"{PIECES}/counts", headers=mine)).json()["review"] == 0


@pytest.mark.parametrize("role", ["ae", "sdr", "partnerships", "viewer"])
async def test_other_roles_get_403_on_every_new_route_and_param(api, db_session, role):
    _, mine, approver, _ = await _two(db_session)
    pid = await _piece(api, mine, approver)
    user = await make_user(db_session, role=role)
    headers = {**bearer(token_for(user, role)), **MARKETING}
    assert (await api.get(f"{PIECES}?view=review", headers=headers)).status_code == 403
    assert (await api.get(f"{PIECES}/counts", headers=headers)).status_code == 403
    assert (await api.post(f"{PIECES}/{pid}/comment", headers=headers, json={"body": "hi", "quote": "x"})).status_code == 403
    assert (await api.post(f"{PIECES}/{pid}/comments/{uuid.uuid4()}/resolve", headers=headers)).status_code == 403


async def test_a_comment_can_quote_the_draft_rings_the_authors_bell_and_resolves(api, db_session):
    await _flow_on(db_session)
    author, mine, approver, theirs = await _two(db_session)
    pid = await _piece(api, mine, approver, title="Quoted post")
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    seen = (await api.post(f"{PIECES}/{pid}/comment", headers=theirs, json={"body": "Too salesy.", "quote": "We are at Encore.", "prefix": "", "suffix": ""})).json()
    line = [e for e in seen["events"] if e["kind"] == "comment"][-1]
    assert (line["body"], line["quote"], line["resolved"], seen["open_comments"]) == ("Too salesy.", "We are at Encore.", False, 1)
    plain = (await api.post(f"{PIECES}/{pid}/comment", headers=theirs, json={"body": "Also check the date."})).json()
    assert [e["quote"] for e in plain["events"] if e["kind"] == "comment"][-2:] == ["We are at Encore.", None] and plain["open_comments"] == 2
    bells = (await db_session.execute(text("SELECT title, action_payload, workspace FROM notifications WHERE user_id=:u AND type='piece_comment'"), {"u": author})).all()
    assert len(bells) == 2 and bells[0].workspace == "marketing" and bells[0].action_payload["piece_id"] == pid  # one per comment
    inbox = (await api.get("/api/v2/inbox?box=action", headers=mine)).json()["items"]
    assert {i["link"] for i in inbox if i["kind"] == "piece_comment"} == {f"/marketing/pieces?tab=review&piece={pid}"}
    self_note = await db_session.scalar(text("SELECT count(*) FROM notifications WHERE user_id=:u AND type='piece_comment'"), {"u": approver})
    assert self_note == 0  # the commenter is not told of their own comment
    await api.post(f"{PIECES}/{pid}/comment", headers=mine, json={"body": "On it."})
    assert await db_session.scalar(text("SELECT count(*) FROM notifications WHERE user_id=:u AND type='piece_comment'"), {"u": author}) == 2  # nor is the author of their own

    cid = line["id"]
    done = (await api.post(f"{PIECES}/{pid}/comments/{cid}/resolve", headers=mine)).json()
    assert done["open_comments"] == 2 and [e["resolved"] for e in done["events"] if e["kind"] == "comment"][0] is True  # the author's own comment is open until resolved too
    resolved = [e for e in done["events"] if e["kind"] == "comment_resolved"]
    assert len(resolved) == 1 and resolved[0]["comment_id"] == cid
    again = (await api.post(f"{PIECES}/{pid}/comments/{cid}/resolve", headers=mine)).json()
    assert len([e for e in again["events"] if e["kind"] == "comment_resolved"]) == 1  # twice changes nothing
    assert (await api.post(f"{PIECES}/{pid}/comments/{uuid.uuid4()}/resolve", headers=mine)).status_code == 404
    other = await _piece(api, mine, approver, title="Another")
    assert (await api.post(f"{PIECES}/{other}/comments/{cid}/resolve", headers=mine)).status_code == 404  # a comment of a different piece


async def test_approve_takes_a_note_and_says_how_many_comments_were_open(api, db_session):
    await _flow_on(db_session)
    _, mine, approver, theirs = await _two(db_session)
    pid = await _piece(api, mine, approver, title="Approve me")
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    await api.post(f"{PIECES}/{pid}/comment", headers=theirs, json={"body": "One thing."})
    done = await api.post(f"{PIECES}/{pid}/approve", headers=theirs, json={"note": " Good to go. "})
    assert done.status_code == 200, done.text  # open comments do not block
    body = done.json()
    assert body["status"] == "approved" and body["open_comments"] == 1
    note = [e for e in body["events"] if e["kind"] == "comment"][-1]
    assert (note["body"], note["resolved"]) == ("Good to go.", True)
    assert (await api.get(f"{PIECES}/{pid}", headers=theirs)).json()["open_comments"] == 1  # the note is not an open comment
    quiet = await _piece(api, mine, approver, title="No note")
    await api.post(f"{PIECES}/{quiet}/submit", headers=mine)
    answer = (await api.post(f"{PIECES}/{quiet}/approve", headers=theirs)).json()
    assert answer["open_comments"] == 0 and not [e for e in answer["events"] if e["kind"] == "comment"]


async def test_my_day_is_one_path_of_new_flow_pieces_with_the_one_link_rule(api, db_session):
    await _flow_on(db_session)
    author, mine, approver, theirs = await _two(db_session)
    draft = await _piece(api, mine, approver, title="Finish this")
    review = await _piece(api, mine, approver, title="Approve this")
    await api.post(f"{PIECES}/{review}/submit", headers=mine)
    old = await _piece(api, mine, approver, channel=OLD, title="Old one")
    items = lambda r: {i["open_id"]: i for i in r.json()["items"] if i["open_as"] == "piece"}  # noqa: E731
    got = items(await api.get("/api/v2/marketing/my-day?tz=UTC", headers=mine))
    assert set(got) == {draft} and got[draft]["link"] == f"/marketing/pieces?tab=review&piece={draft}"  # old flow absent; the piece in review is with the approver, so no 'in review with someone else' row
    seen = await api.get("/api/v2/marketing/my-day?tz=UTC", headers=theirs)
    row = items(seen)
    assert set(row) == {review} and row[review]["link"] == f"/marketing/pieces?tab=review&piece={review}" and row[review]["title"].startswith("Approve")
    assert seen.json()["counts"]["to_approve"] == 1 and old not in row
    await api.post(f"{PIECES}/{review}/approve", headers=theirs)
    assert items(await api.get("/api/v2/marketing/my-day?tz=UTC", headers=mine))[review]["link"] == f"/marketing/pieces?tab=ready&piece={review}"
