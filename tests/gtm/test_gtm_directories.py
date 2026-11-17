"""Partner directories (W2, fix-list #10): the list with owner, side and status; the tracked link made by the asset link code; the listing piece and its approval state; Mark as posted (which posts an approved
piece, so the S3 Measure task follows); the weekly live check (a pass marks Posted, a failure never un-posts); referrals by listing; Marketing only. Nothing is posted or sent."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import select, text

from gtm.modules.content_sequences import measure_tasks
from gtm.modules.directories import check
from gtm.modules.directories.models import DirectoryListingRecord as Listing
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/marketing/directories"
ROW = {"name": "G2", "listing_url": "https://www.g2.com/products/beacon", "destination_url": "https://beacon.li/demo?ref=1", "side": "both"}


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def test_a_directory_has_an_owner_a_side_and_a_tracked_link_made_by_the_asset_link_code_and_every_change_is_history(api, db_session):
    me, mine = await _marketer(db_session)
    made = await api.post(URL, headers=mine, json=ROW)
    assert made.status_code == 201, made.text
    row = made.json()
    assert row["owner"]["id"] == str(me) and row["side"] == "both" and row["status"] == "not_listed"
    assert (row["utm_source"], row["utm_medium"], row["utm_campaign"]) == ("directory", "listing", "partner-directories") and row["utm_content"].startswith("directory-g2")
    assert row["tracked_link"].startswith("https://beacon.li/demo?ref=1&utm_source=directory&utm_medium=listing&utm_campaign=partner-directories&utm_content=directory-g2")  # other parameters stay
    assert (await api.post(f"/api/v2/marketing/assets/{row['asset_id']}/tracked-link", headers=mine)).json()["utm_content"] == row["utm_content"]  # the same values the asset's own link carries

    changed = await api.patch(f"{URL}/{row['id']}", headers=mine, json={"status": "drafting", "notes": "Vinay has the login", "side": "marketing"})
    assert changed.status_code == 200 and changed.json()["status"] == "drafting" and changed.json()["notes"] == "Vinay has the login"
    assert any("status not_listed -> drafting" in (e["body"] or "") for e in changed.json()["events"])
    cleared = (await api.patch(f"{URL}/{row['id']}", headers=mine, json={"destination_url": ""})).json()
    assert cleared["tracked_link"] is None  # no destination, no link

    assert (await api.post(URL, headers=mine, json={**ROW, "name": "Bad", "listing_url": "javascript:alert(1)"})).status_code == 422
    assert (await api.post(URL, headers=mine, json={**ROW, "name": "  "})).status_code == 422
    assert (await api.post(URL, headers=mine, json={**ROW, "name": "Early", "status": "posted"})).status_code == 422
    assert (await api.post(URL, headers=mine, json={**ROW, "name": "Ghost", "owner_id": str(uuid.uuid4())})).status_code == 404
    assert (await api.post(URL, headers=mine, json={**ROW, "name": "Same address"})).status_code == 409  # one asset per listing address


async def test_removing_a_directory_archives_it_and_keeps_its_history(api, db_session):
    _, mine = await _marketer(db_session)
    row = (await api.post(URL, headers=mine, json=ROW)).json()
    gone = await api.delete(f"{URL}/{row['id']}", headers=mine)
    assert gone.status_code == 200 and gone.json()["archived"] is True
    assert (await api.get(URL, headers=mine)).json() == []
    assert [r["id"] for r in (await api.get(f"{URL}?include_archived=true", headers=mine)).json()] == [row["id"]]
    back = (await api.patch(f"{URL}/{row['id']}", headers=mine, json={"archived": False})).json()
    assert back["archived"] is False and [e["body"] for e in back["events"]][-2:] == ["archived", "brought back"]


async def test_a_listing_piece_goes_through_review_and_the_row_shows_its_state_and_a_posted_piece_gets_its_measure_task(api, db_session):
    me, mine = await _marketer(db_session)
    row = (await api.post(URL, headers=mine, json=ROW)).json()
    made = await api.post(f"{URL}/{row['id']}/piece", headers=mine)
    assert made.status_code == 201, made.text
    piece = made.json()["piece"]
    assert piece["status"] == "draft" and made.json()["status"] == "drafting"
    kind, owner = (await db_session.execute(text("SELECT kind, author_id FROM content_pieces WHERE id = :i"), {"i": piece["id"]})).one()
    assert kind == "listing" and owner == me
    assert (await api.post(f"{URL}/{row['id']}/piece", headers=mine)).status_code == 409  # one piece per listing

    assert (await api.post(f"{URL}/{row['id']}/mark-posted", headers=mine, json={"url": "ftp://x"})).status_code == 422
    await db_session.execute(text("UPDATE content_pieces SET status = 'approved' WHERE id = :i"), {"i": piece["id"]})
    await db_session.commit()
    done = await api.post(f"{URL}/{row['id']}/mark-posted", headers=mine, json={"url": "https://www.g2.com/products/beacon/live"})
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["status"] == "posted" and body["listing_url"].endswith("/live") and body["piece"]["status"] == "posted" and body["posted_at"]
    posted_at = datetime.fromisoformat(body["piece"]["posted_at"])
    assert await measure_tasks.make_measure_tasks(db_session, posted_at + timedelta(days=15)) == 1  # listings get the 14-day default
    await db_session.commit()
    assert (await db_session.scalar(select(tasks.c.title).where(tasks.c.source == measure_tasks.TASK_SOURCE))).startswith("Measure: Listing: G2")


async def test_setting_the_status_to_posted_by_hand_needs_the_address_and_takes_the_same_path(api, db_session):
    _, mine = await _marketer(db_session)
    bare = (await api.post(URL, headers=mine, json={"name": "Capterra"})).json()
    assert (await api.patch(f"{URL}/{bare['id']}", headers=mine, json={"status": "posted"})).status_code == 422
    row = (await api.post(URL, headers=mine, json=ROW)).json()
    posted = await api.patch(f"{URL}/{row['id']}", headers=mine, json={"status": "posted"})
    assert posted.status_code == 200 and posted.json()["status"] == "posted"
    assert any("No content piece is linked" in (e["body"] or "") for e in posted.json()["events"])  # said plainly: no Measure task without a piece


async def test_the_weekly_check_marks_posted_on_a_pass_and_a_failure_never_un_posts(api, db_session):
    _, mine = await _marketer(db_session)
    a = (await api.post(URL, headers=mine, json={**ROW, "name": "Alpha", "listing_url": "https://a.example/beacon"})).json()
    b = (await api.post(URL, headers=mine, json={**ROW, "name": "Beta", "listing_url": "https://b.example/beacon", "status": "drafting"})).json()
    c = (await api.post(URL, headers=mine, json={**ROW, "name": "Gamma", "listing_url": "https://c.example/beacon"})).json()
    await api.post(f"{URL}/{c['id']}/mark-posted", headers=mine, json={})
    ask = await check.studio_listings(db_session)
    assert {r["name"] for r in ask} == {"Beta", "Gamma"}  # Not listed rows are not opened
    assert all(r["expect_link"].startswith("https://beacon.li/demo") for r in ask)

    answer = {"results": [{"listing_id": b["id"], "ok": True}, {"listing_id": c["id"], "ok": False, "note": "Page not found"}, {"listing_id": a["id"], "ok": "maybe"}, {"listing_id": str(uuid.uuid4()), "ok": True}, {"ok": True}]}
    run = SimpleNamespace()
    counts = await check.take_in(db_session, None, run, answer)
    await db_session.commit()
    assert counts == {"passed": 1, "failed": 1, "skipped": 3}
    rows = {r["name"]: r for r in (await api.get(URL, headers=mine)).json()}
    assert rows["Beta"]["status"] == "posted" and rows["Beta"]["last_check_ok"] is True  # the check posted it
    assert rows["Gamma"]["status"] == "posted" and rows["Gamma"]["last_check_ok"] is False and rows["Gamma"]["check_failed_at"] and rows["Gamma"]["last_check_note"] == "Page not found"  # not un-posted
    assert rows["Alpha"]["status"] == "not_listed" and rows["Alpha"]["last_check_at"] is None  # an unclear answer changes nothing
    detail = (await api.get(f"{URL}/{c['id']}", headers=mine)).json()
    assert any(e["kind"] == "check_failed" and "It stays Posted" in e["body"] and e["by"] is None for e in detail["events"])
    assert (run.found, run.fixed) == (1, 1)


async def test_referrals_count_leads_by_the_tracked_links_utm_and_sessions_from_the_metric_store(api, db_session):
    _, mine = await _marketer(db_session)
    g2 = (await api.post(URL, headers=mine, json=ROW)).json()
    capterra = (await api.post(URL, headers=mine, json={"name": "Capterra", "destination_url": "https://beacon.li/demo"})).json()
    now = datetime.now(UTC)
    for content, source in ((g2["utm_content"], "directory"), (g2["utm_content"], "directory"), (g2["utm_content"], "linkedin"), ("directory-unknown", "directory")):
        db_session.add(Lead(source="api", email=f"{uuid.uuid4().hex[:6]}@x.example", attribution={"utm_source": source, "utm_content": content}, received_at=now))
    db_session.add(Lead(source="api", email="old@x.example", attribution={"utm_source": "directory", "utm_content": g2["utm_content"]}, received_at=now - timedelta(days=90)))
    week = (now - timedelta(days=now.weekday())).date()
    db_session.add(AssetMetric(asset_id=uuid.UUID(g2["asset_id"]), week_start=week, source="manual", metric="sessions", value=Decimal("120")))
    await db_session.commit()
    out = (await api.get(f"{URL}/referrals?days=30", headers=mine)).json()
    by = {i["name"]: i for i in out["items"]}
    assert (by["G2"]["leads"], by["G2"]["sessions"]) == (2, 120)  # not the LinkedIn lead, not the 90-day-old one
    assert (by["Capterra"]["leads"], by["Capterra"]["sessions"]) == (0, None)  # nothing loaded is not a zero
    assert (out["total_leads"], out["total_sessions"], out["other_leads"]) == (2, 120, 1) and capterra["id"]
    assert (await api.get(f"{URL}/referrals?days=0", headers=mine)).status_code == 422


async def test_only_marketing_reaches_directories_under_any_workspace_header(api, db_session):
    _, mine = await _marketer(db_session)
    row = (await api.post(URL, headers=mine, json=ROW)).json()
    calls = [("get", URL, None), ("get", f"{URL}/referrals", None), ("get", f"{URL}/{row['id']}", None), ("post", URL, ROW), ("patch", f"{URL}/{row['id']}", {"notes": "x"}), ("delete", f"{URL}/{row['id']}", None),
             ("post", f"{URL}/{row['id']}/mark-posted", {}), ("post", f"{URL}/{row['id']}/piece", None), ("put", f"{URL}/{row['id']}/piece/{uuid.uuid4()}", None)]  # fmt: skip
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for header in ({}, MARKETING, {workspace.HEADER: "partner"}):
            headers = {**bearer(token_for(user, role)), **header}
            for method, path, body in calls:
                response = await getattr(api, method)(path, headers=headers, **({"json": body} if body is not None else {}))
                assert response.status_code == 403, (role, header, method, path, response.status_code)
    assert (await db_session.scalar(select(Listing.notes).where(Listing.id == uuid.UUID(row["id"])))) is None
