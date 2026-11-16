"""Action item model (Ask 1): type, source, status, Content also opens its Review and send piece, Mark as posted closes it and writes the link."""
from __future__ import annotations

from sqlalchemy import select, text

from gtm.modules.content.models import ContentPieceRecord
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan


async def test_a_content_item_opens_its_piece_and_mark_as_posted_closes_both(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing", name="Harika")
    await _plan(db_session, harika)
    url = f"{BASE}/motions/be-found/items"
    made = (await api.post(url, json={"title": "Blog: onboarding", "channel": "Blog articles", "owner_id": str(harika), "item_type": "content", "source": "audit_finding", "source_ref": "site-audit#4"}, headers=ceo)).json()["item"]
    assert made["item_type"] == "content" and made["source"] == "audit_finding" and made["source_ref"] == "site-audit#4" and made["status"] == "todo"
    piece = (await db_session.scalars(select(ContentPieceRecord).where(ContentPieceRecord.title == "Blog: onboarding"))).one()
    assert piece.owner_id == harika and piece.channel == "Blog articles" and piece.status == "draft"
    for status, label in (("in_review", "In review"), ("blocked", "Blocked"), ("ready_to_post", "Ready to post")):
        moved = (await api.patch(f"{url}/{made['id']}", json={"status": status}, headers=ceo)).json()["item"]
        assert moved["status"] == status and moved["status_label"] == label
    assert (await api.patch(f"{url}/{made['id']}", json={"status": "nonsense"}, headers=ceo)).status_code == 422
    posted_url = f"{url}/{made['id']}/posted"
    assert (await api.post(posted_url, json={"url": "not a link"}, headers=ceo)).status_code == 422
    done = (await api.post(posted_url, json={"url": "https://example.com/blog/onboarding"}, headers=ceo)).json()["item"]
    assert done["status"] == "done" and done["published_link"] == "https://example.com/blog/onboarding" and done["done_at"]
    await db_session.refresh(piece)
    assert piece.posted_url == "https://example.com/blog/onboarding" and piece.posted_at is not None
    trail = (await api.get(f"{BASE}/trail", params={"record_id": made["id"]}, headers=ceo)).json()
    assert {t["action"] for t in trail} >= {"posted", "edit"}
    log = (await api.get(f"{BASE}/motions/be-found/log", headers=ceo)).json()
    assert any("Marked" in e["text"] and "posted" in e["text"] for e in log)


async def test_other_types_file_no_piece_and_a_conversion_fix_keeps_its_tag(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    url = f"{BASE}/motions/be-found/items"
    for kind in ("task", "campaign", "event_checklist", "conversion_fix"):
        row = (await api.post(url, json={"title": f"A {kind}", "item_type": kind}, headers=ceo)).json()["item"]
        assert row["item_type"] == kind and row["source"] == "person" and row["conversion"] is (kind == "conversion_fix")
    assert (await api.post(url, json={"title": "x", "item_type": "bogus"}, headers=ceo)).status_code == 422
    assert (await db_session.scalars(select(ContentPieceRecord))).first() is None


async def test_only_marketing_admins_can_mark_posted(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, plain = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    row = (await api.post(f"{BASE}/motions/be-found/items", json={"title": "Post"}, headers=ceo)).json()["item"]
    for headers in (plain, (await _person(db_session, "admin"))[1], (await _person(db_session, "sales_head"))[1]):
        assert (await api.post(f"{BASE}/motions/be-found/items/{row['id']}/posted", json={"url": "https://example.com/x"}, headers=headers)).status_code == 403
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE id = :i"), {"i": row["id"]})).scalar() == "open"
