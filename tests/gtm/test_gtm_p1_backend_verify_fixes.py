"""Verify's rev 792 blocker: the author's own Writer check is done by sending (the reviewer gets the piece at once); and a reviewer's comment on a post of a new-flow channel brings it back to the author (list, bell)."""
from __future__ import annotations

from sqlalchemy import text

from gtm.modules.marketing_plan import seed
from tests.gtm.test_gtm_content_chains import PIECES, _admin, _chain, _marketer

CHANNEL = "LinkedIn company page"


async def _linkedin_flow_on(db):
    await seed.apply(db, dry_run=False)
    await db.execute(text("UPDATE mp_channel SET new_flow = true WHERE name LIKE 'LinkedIn company page%'"))
    await db.commit()


async def _world(api, db, title="P1 check round trip"):
    await _linkedin_flow_on(db)
    _, admin = await _admin(db)
    vinay, vh = await _marketer(db)
    raghav, rh = await _marketer(db, "marketing_head")
    await _chain(api, admin, "post", [{"label": "Writer check", "role": "author"}, {"label": "Head approval", "approver_id": str(raghav)}])
    made = await api.post(PIECES, headers=vh, json={"title": title, "kind": "post", "body": "We are at Encore.", "channel": CHANNEL, "approver_id": str(raghav)})
    assert made.status_code == 201, made.text
    return made.json()["id"], vinay, vh, raghav, rh


async def _tab(api, headers, view):
    return {p["id"] for p in (await api.get(f"{PIECES}?view={view}", headers=headers)).json()}


async def test_sending_is_the_authors_own_check_so_the_reviewer_gets_it_at_once(api, db_session):
    pid, vinay, vh, raghav, rh = await _world(api, db_session)
    sent = (await api.post(f"{PIECES}/{pid}/submit", headers=vh)).json()
    assert sent["status"] == "in_review" and [c["label"] for c in sent["chain"]] == ["Head approval"]
    assert sent["approver"]["id"] == str(raghav) and sent["owner"]["id"] == str(raghav)
    assert "You sent it, so your own check is done." in [e["body"] for e in sent["events"]]
    assert sent["open_comments"] == 0  # a history line, not a comment to answer
    assert (await _tab(api, rh, "review"), await _tab(api, vh, "pending")) == ({pid}, {pid})  
    assert pid not in await _tab(api, vh, "review")
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=rh)).json()["status"] == "approved"  # one approval, Raghav's


async def test_a_reviewers_comment_brings_a_post_back_to_the_author_with_a_bell(api, db_session):
    pid, vinay, vh, raghav, rh = await _world(api, db_session)
    await api.post(f"{PIECES}/{pid}/submit", headers=vh)
    said = (await api.post(f"{PIECES}/{pid}/comment", headers=rh, json={"body": "Shorter.", "quote": "We are at Encore."})).json()
    mine = (await api.get(f"{PIECES}/{pid}", headers=vh)).json()
    assert said["waiting_on_author"] is True and (mine["can_edit"], mine["can_submit"]) == (True, True)
    assert (await _tab(api, vh, "review"), await _tab(api, rh, "pending")) == ({pid}, {pid})
    assert pid not in await _tab(api, rh, "review") and pid not in await _tab(api, vh, "pending")
    bells = (await db_session.execute(text("SELECT title FROM notifications WHERE user_id=:u AND type='piece_comment' AND dismissed_at IS NULL"), {"u": vinay})).all()
    assert len(bells) == 1 and "New comment on P1 check round trip" in bells[0].title
    n = (await api.get(f"{PIECES}/counts", headers=vh)).json()
    assert (n["review"], n["pending"]) == (1, 0)
    assert (await api.post(f"{PIECES}/{pid}/submit", headers=vh)).status_code == 200  # send again: back to Raghav
    assert pid in await _tab(api, rh, "review")


async def test_a_system_history_line_is_not_an_open_comment_but_a_posted_one_is(api, db_session):
    from gtm.modules.content import service as content_service

    pid, vinay, vh, raghav, rh = await _world(api, db_session)
    piece = await content_service.get(db_session, __import__("uuid").UUID(pid))
    actor = type("A", (), {"user_id": vinay})()
    content_service.log(db_session, piece, actor, "comment", "Written by hand: no agent draft was asked for.")  # what 'Write it yourself' writes, by the person
    await db_session.commit()
    read = (await api.get(f"{PIECES}/{pid}", headers=vh)).json()
    assert read["open_comments"] == 0 and [e["resolved"] for e in read["events"] if e["kind"] == "comment"] == [None]  # None: a history line, not a comment
    await api.post(f"{PIECES}/{pid}/submit", headers=vh)
    said = (await api.post(f"{PIECES}/{pid}/comment", headers=rh, json={"body": "Shorter."})).json()
    assert said["open_comments"] == 1 and [e["resolved"] for e in said["events"] if e["kind"] == "comment"][-1:] == [False] and None not in [e["resolved"] for e in said["events"] if e["kind"] == "comment"][-1:]
    cid = [e["id"] for e in said["events"] if e["kind"] == "comment"][-1]
    assert (await api.post(f"{PIECES}/{pid}/comments/{cid}/resolve", headers=vh)).json()["open_comments"] == 0
    answer = (await api.post(f"{PIECES}/{pid}/approve", headers=rh, json={"note": "Good."})).json()
    assert answer["open_comments"] == 0 and (await api.get(f"{PIECES}/{pid}", headers=rh)).json()["open_comments"] == 0  # the approve note is closed


async def test_waiting_on_is_one_answer_for_the_list_the_piece_and_the_publish_list(api, db_session):
    pid, vinay, vh, raghav, rh = await _world(api, db_session, title="P1 waiting on")

    async def seen():
        listed = {p["id"]: p for p in (await api.get(f"{PIECES}?view=all", headers=rh)).json()}[pid]["waiting_on"]
        detail = (await api.get(f"{PIECES}/{pid}", headers=rh)).json()["waiting_on"]
        assert listed == detail, (listed, detail)
        return detail and detail["id"]

    assert await seen() == str(vinay)  # a draft: the author
    await api.post(f"{PIECES}/{pid}/submit", headers=vh)
    assert await seen() == str(raghav)  # in review: the current reviewer
    await api.post(f"{PIECES}/{pid}/comment", headers=rh, json={"body": "Shorter."})
    assert await seen() == str(vinay)  # a reviewer's comment: back with the author
    await api.post(f"{PIECES}/{pid}/submit", headers=vh)
    await api.post(f"{PIECES}/{pid}/approve", headers=rh)
    assert await seen() == str(vinay)  # approved: whoever makes it live (the author here)
    rows = (await api.get("/api/v2/content-publish/pieces", headers=rh)).json()
    row = [r for r in rows["rows"] if r["piece_id"] == pid] if isinstance(rows, dict) and "rows" in rows else []
    assert row and row[0]["waiting_on_id"] == str(vinay)  # the Ready to publish / Published list reads the same function
    await db_session.execute(text("UPDATE content_pieces SET status = 'posted' WHERE id = :i"), {"i": pid})
    await db_session.commit()
    assert await seen() is None


async def test_a_website_fix_on_any_channel_name_is_listed_and_counted(api, db_session):
    _, admin = await _admin(db_session)
    vinay, vh = await _marketer(db_session)
    raghav, _ = await _marketer(db_session, "marketing_head")
    fix = (await api.post(PIECES, headers=vh, json={"title": "Fix the pricing link", "kind": "site_fix", "body": "x", "channel": "Blog articles", "approver_id": str(raghav)})).json()["id"]
    other = (await api.post(PIECES, headers=vh, json={"title": "Old flow post", "kind": "post", "body": "x", "channel": "LinkedIn company page"})).json()["id"]
    got = {p["id"] for p in (await api.get(f"{PIECES}?view=review", headers=vh)).json()}
    assert fix in got and other not in got  # other kinds on an old-flow channel stay out
    assert fix in {p["id"] for p in (await api.get(f"{PIECES}?view=all", headers=vh)).json()}
    assert (await api.get(f"{PIECES}/counts", headers=vh)).json()["review"] == 1
    day = (await api.get("/api/v2/marketing/my-day?tz=UTC", headers=vh)).json()["items"]
    assert fix in {i["open_id"] for i in day if i["open_as"] == "piece"}
