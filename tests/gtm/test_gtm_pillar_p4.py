"""Pillar pages P4: a page is never marked as posted by hand (a kind rule, whatever its website section or publish route); the check path still marks it posted
with its live address and time; the staging preview address is on the piece for a page, http or https only; other kinds are unchanged."""
from __future__ import annotations

import uuid

from sqlalchemy import select

from gtm.modules.content import posting, publish, service
from gtm.modules.content.models import ContentPieceRecord
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_posting import MARKETING, _approved

BASE = "/api/v2/content-pieces"
LIVE = "https://www.example.com/pillar/what-is-it"


async def _piece(db_session, pid) -> ContentPieceRecord:
    return (await db_session.scalars(select(ContentPieceRecord).where(ContentPieceRecord.id == uuid.UUID(pid)))).one()


async def test_a_page_has_no_manual_mark_as_posted_with_or_without_a_website_section(api, db_session):
    pid, _, mine, _, theirs = await _approved(api, db_session, kind="page")
    await api.post(f"{BASE}/{pid}/approve", headers=theirs)
    assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"]["by_check_only"] is False  # no section: the old rule let it through
    refused = await api.post(f"{BASE}/{pid}/mark-posted", headers=mine, json={"url": LIVE})
    assert refused.status_code == 409 and "website check" in refused.text
    assert (await _piece(db_session, pid)).status == "approved"


async def test_the_rule_holds_when_the_page_is_not_in_the_publish_kinds(api, db_session, monkeypatch):
    pid, _, mine, _, theirs = await _approved(api, db_session, kind="page")
    await api.post(f"{BASE}/{pid}/approve", headers=theirs)
    monkeypatch.setattr(publish, "KINDS", ("article", "comparison_page"))  # Pipeline takes page out of the Studio route
    assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"] is None
    assert (await api.post(f"{BASE}/{pid}/mark-posted", headers=mine, json={"url": LIVE})).status_code == 409
    assert (await _piece(db_session, pid)).status == "approved"


async def test_the_check_path_still_marks_a_page_posted_with_its_live_address_and_time(api, db_session):
    pid, author, mine, _, theirs = await _approved(api, db_session, kind="page")
    await api.post(f"{BASE}/{pid}/approve", headers=theirs)
    piece = await _piece(db_session, pid)
    await posting.apply_posted(db_session, None, piece, LIVE)  # what the website check and the Framer check call
    await db_session.commit()
    shown = (await api.get(f"{BASE}/{pid}", headers=mine)).json()
    assert shown["status"] == "posted" and shown["posted_url"] == LIVE and shown["posted_at"]


async def test_other_kinds_are_unchanged(api, db_session):
    pid, _, mine, _, theirs = await _approved(api, db_session)  # a post
    await api.post(f"{BASE}/{pid}/approve", headers=theirs)
    assert (await api.post(f"{BASE}/{pid}/mark-posted", headers=mine, json={"url": "https://www.linkedin.com/posts/x"})).status_code == 200


async def test_the_staging_preview_is_on_a_page_for_http_and_https_only(api, db_session, monkeypatch):
    pid, _, mine, _, theirs = await _approved(api, db_session, kind="page")
    piece = await _piece(db_session, pid)
    assert service.staging_link(piece) is None
    for good in ("https://staging.example.com/p/x", "http://staging.example.com/p/x"):
        piece.staging_url = good
        await db_session.commit()
        assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["staging_link"] == good
    for bad in ("javascript:alert(1)", "ftp://x.example.com", "//x.example.com", ""):
        piece.staging_url = bad
        await db_session.commit()
        assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["staging_link"] is None
    monkeypatch.setattr(publish, "KINDS", ("article", "comparison_page"))
    piece.staging_url = "https://staging.example.com/p/x"
    await db_session.commit()
    assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["staging_link"] == "https://staging.example.com/p/x"  # not tied to the publish kinds


async def test_other_kinds_never_show_a_staging_link(api, db_session):
    pid, _, mine, _, _ = await _approved(api, db_session)
    piece = await _piece(db_session, pid)
    piece.staging_url = "https://staging.example.com/p/x"
    await db_session.commit()
    assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["staging_link"] is None


async def test_sales_and_partner_roles_get_403_on_mark_posted_and_the_piece(api, db_session):
    pid, *_ = await _approved(api, db_session, kind="page")
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), **MARKETING}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            for verb, path, body in (("post", f"{BASE}/{pid}/mark-posted", {"url": LIVE}), ("get", f"{BASE}/{pid}", None)):
                response = await getattr(api, verb)(path, headers=headers, **({"json": body} if body is not None else {}))
                assert response.status_code == 403, (role, verb, path, response.status_code)
