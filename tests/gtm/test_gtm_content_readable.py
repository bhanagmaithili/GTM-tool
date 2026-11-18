"""Readable drafts: the piece says whether its draft opens on a Preview with an Edit tab. Behind an OFF admin switch; the draft text is never changed. Nothing is sent or posted."""
from __future__ import annotations

import pytest

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_pieces import _marketer

PIECES = "/api/v2/content-pieces"
SETTINGS = "/api/v2/content-sequences/settings"


async def _admin(db_session):
    admin_id = await make_user(db_session, role="admin")
    return {**bearer(token_for(admin_id, "admin")), workspace.HEADER: "marketing"}


async def _piece(api, headers, approver, kind):
    made = await api.post(PIECES, headers=headers, json={"title": "Pillar", "kind": kind, "body": '{"h1": "Hello"}', "approver_id": str(approver)})
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def test_off_by_default_no_piece_is_readable(api, db_session):
    _, mine = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    piece_id = await _piece(api, mine, head, "page")
    assert (await api.get(f"{PIECES}/{piece_id}", headers=mine)).json()["readable"] is False
    assert (await api.get(SETTINGS, headers=await _admin(db_session))).json()["readable_drafts_on"] is False


@pytest.mark.parametrize(("kind", "readable"), [("page", True), ("article", True), ("comparison_page", True), ("case_study", True), ("post", False), ("newsletter", False)])
async def test_switched_on_only_pages_articles_comparison_pages_and_case_studies_are_readable(api, db_session, kind, readable):
    _, mine = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    assert (await api.put(SETTINGS, headers=await _admin(db_session), json={"readable_drafts_on": True})).json()["readable_drafts_on"] is True
    piece_id = await _piece(api, mine, head, kind)
    got = (await api.get(f"{PIECES}/{piece_id}", headers=mine)).json()
    assert got["readable"] is readable and got["body"] == '{"h1": "Hello"}'


async def test_only_an_admin_turns_it_on(api, db_session):
    _, mine = await _marketer(db_session)
    assert (await api.put(SETTINGS, headers=mine, json={"readable_drafts_on": True})).status_code in (401, 403)
