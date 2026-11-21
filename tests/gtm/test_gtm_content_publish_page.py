"""Phase 1 track F: the Publish page. Off by default; Raghav's role and named people only; LinkedIn by hand with a required post address; nothing posts, sends or schedules."""
from __future__ import annotations

from sqlalchemy import text

from gtm.modules.marketing_plan import seed
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/content-publish"
POST = "https://www.linkedin.com/posts/beacon_launch-123"


async def _person(session, *caps, role="marketing"):
    user = await make_user(session, role=role)
    for cap in ("marketing_workspace", *caps):
        await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, :c, true)"), {"id": user, "c": cap})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _setup(api, db_session, channel="LinkedIn company page"):
    admin = await make_user(db_session, role="admin")
    admins = {**bearer(token_for(admin, "admin")), **MARKETING}
    raghav, raghavs = await _person(db_session, "marketing_admin")
    harika, harikas = await _person(db_session)
    vinay, vinays = await _person(db_session)
    other, others = await _person(db_session)
    approver, theirs = await _person(db_session)
    made = (await api.post("/api/v2/content-pieces", headers=harikas, json={"title": "Encore launch post", "kind": "post", "body": "Hello LinkedIn", "approver_id": str(approver), "channel": channel})).json()
    pid = made["id"]
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=harikas)
    await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)
    return {"admins": admins, "raghavs": raghavs, "harikas": harikas, "vinays": vinays, "others": others, "harika": harika, "vinay": vinay, "pid": pid}


async def _on(api, s, channel="LinkedIn company page", db=None):
    """Name Harika and Vinay, and switch the channel's own new-flow flag on (mp_channel.new_flow, off by default)."""
    await seed.apply(db, dry_run=False)
    await db.execute(text("UPDATE mp_channel SET new_flow = true WHERE name LIKE :n"), {"n": f"{channel}%"})
    await db.commit()
    return await api.put(f"{URL}/settings", headers=s["admins"], json={"people": [str(s["harika"]), str(s["vinay"])]})


async def test_it_is_off_and_closed_to_everyone_else(api, db_session):
    s = await _setup(api, db_session)
    assert (await api.get(URL, headers=s["others"])).json() == {"rows": []}  # anyone on the Marketing menu opens it (read only); no channel is on, so nothing shows
    assert (await api.get(URL, headers=s["harikas"])).json() == {"rows": []}
    assert (await api.get(URL, headers=s["raghavs"])).json() == {"rows": []}  # Raghav passes; no channel is on, so nothing shows
    assert (await api.put(f"{URL}/settings", headers=s["raghavs"], json={"people": []})).status_code == 403  # only an admin turns it on
    ae = await make_user(db_session, role="ae")
    assert (await api.get(URL, headers={**bearer(token_for(ae, "ae")), workspace.HEADER: "sales"})).status_code == 403


async def test_named_people_see_only_channels_on_the_new_flow(api, db_session):
    s = await _setup(api, db_session)
    assert (await _on(api, s, "Blog articles", db_session)).status_code == 200
    assert (await api.get(URL, headers=s["harikas"])).json() == {"rows": []}  # her piece is on another channel
    await _on(api, s, db=db_session)
    for who in ("harikas", "vinays", "raghavs"):
        rows = (await api.get(URL, headers=s[who])).json()["rows"]
        assert [(r["destination"], r["state"], r["text"], r["can_mark_posted"]) for r in rows] == [("linkedin", "ready", "Hello LinkedIn", True)]
    assert (await api.get(f"{URL}?destination=framer", headers=s["harikas"])).json() == {"rows": []}
    assert (await api.get(f"{URL}?destination=brevo", headers=s["harikas"])).json() == {"rows": []}


async def test_linkedin_by_hand_needs_a_linkedin_post_address_and_writes_it_once(api, db_session):
    s = await _setup(api, db_session)
    await _on(api, s, db=db_session)
    pid = s["pid"]
    posted = f"{URL}/{pid}/linkedin-posted"
    assert (await api.post(posted, headers=s["others"], json={"url": POST})).status_code == 403
    assert (await api.post(posted, headers=s["harikas"], json={"url": ""})).status_code == 422
    assert (await api.post(posted, headers=s["harikas"], json={"url": "https://example.com/p"})).status_code == 422
    assert (await api.post(posted, headers=s["harikas"], json={"url": "https://www.linkedin.com/"})).status_code == 422
    assert (await api.get(f"/api/v2/content-pieces/{pid}", headers=s["harikas"])).json()["status"] == "approved"
    done = (await api.post(posted, headers=s["harikas"], json={"url": POST})).json()
    assert (done["status"], done["posted_url"]) == ("posted", POST)
    row = (await api.get(URL, headers=s["harikas"])).json()["rows"][0]
    assert (row["state"], row["post_address"], row["can_mark_posted"], row["posted_by"] is not None, row["posted_at"] is not None) == ("posted", POST, False, True, True)
    assert (await api.post(posted, headers=s["harikas"], json={"url": POST})).status_code == 409  # only once


async def test_the_author_chooses_one_saved_profile_and_the_choice_shows(api, db_session):
    s = await _setup(api, db_session)
    await _on(api, s, db=db_session)
    saved = {"company": "https://www.linkedin.com/company/beacon", "people": [{"user_id": str(s["vinay"]), "url": "https://www.linkedin.com/in/founder"}]}
    assert (await api.put("/api/v2/content-pieces/linkedin-profiles", headers=s["admins"], json=saved)).status_code == 200
    mine = f"{URL}/{s['pid']}/profile"
    assert (await api.put(mine, headers=s["harikas"], json={"profile": "nobody"})).status_code == 422
    assert (await api.put(mine, headers=s["others"], json={"profile": "company"})).status_code == 403
    assert (await api.put(mine, headers=s["harikas"], json={"profile": str(s["vinay"])})).status_code == 200
    row = (await api.get(URL, headers=s["harikas"])).json()["rows"][0]
    assert row["profile"] == str(s["vinay"]) and [c["key"] for c in row["profiles"]] == [str(s["vinay"]), "company"]


async def test_a_non_linkedin_piece_has_no_hand_mark(api, db_session):
    s = await _setup(api, db_session, channel="Blog articles")
    await _on(api, s, "Blog articles", db_session)
    made = (await api.post("/api/v2/content-pieces", headers=s["harikas"], json={"title": "Blog one", "kind": "article", "body": "Body", "channel": "Blog articles", "approver_id": str(s["harika"])})).json()
    assert made["id"]
    assert (await api.post(f"{URL}/{s['pid']}/linkedin-posted", headers=s["harikas"], json={"url": POST})).status_code == 404  # not a LinkedIn piece of this flow
