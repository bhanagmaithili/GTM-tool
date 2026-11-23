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
