"""Rakesh's decision: anyone who sees the Marketing menu OPENS Plan, Research, Pieces and Publish (read only); every WRITE keeps its own gate (marketing admin and the named lists). Nobody outside Marketing opens anything."""
from __future__ import annotations

import uuid

from gtm.modules.content.models import ContentPieceRecord
from tests.gtm.test_gtm_content_plan_research import CHANNEL, _person, switch_flow
from tests.gtm.test_gtm_content_plan_slots import FULL

PLAN, PUBLISH = "/api/v2/content-plan", "/api/v2/content-publish"


async def _setup(db_session):
    plain = await _person(db_session, "marketing")  # on the Marketing menu, not an admin, not named anywhere
    head = await _person(db_session, "marketing_head")
    raghav = await _person(db_session, "marketing_head", admin=True)
    ceo = await _person(db_session, "ceo")
    outside = [await _person(db_session, r) for r in ("ae", "sdr", "finance", "agency")]
    await switch_flow(db_session, CHANNEL, True)
    piece = ContentPieceRecord(id=uuid.uuid4(), kind="post", title="A post", channel=CHANNEL, owner_id=plain[0], created_by_id=plain[0])
    db_session.add(piece)
    await db_session.commit()
    return plain, head, raghav, ceo, outside, piece


async def test_a_plain_marketing_user_opens_the_four_pages_and_the_piece_page_read_only_and_sees_every_entry(api, db_session):
    plain, head, raghav, ceo, _, piece = await _setup(db_session)
    for who in (plain, head, raghav, ceo):
        assert (await api.get(f"{PLAN}/slots", headers=who[1])).status_code == 200
        assert (await api.get(f"{PLAN}/slots/options", headers=who[1])).status_code == 200
        assert (await api.get(f"{PLAN}/research", headers=who[1])).status_code == 200
        assert (await api.get(PUBLISH, headers=who[1])).status_code == 200
        assert (await api.get(f"{PUBLISH}/pieces", headers=who[1])).status_code == 200
        assert (await api.get(f"{PUBLISH}/{piece.id}/page", headers=who[1])).json()["open"] is True
        menu = (await api.get(f"{PLAN}/menu", headers=who[1])).json()
        assert menu["new_menu"] is True and menu["content"] == ["plan", "research", "publish"]
    assert (await api.get(f"{PLAN}/menu", headers=plain[1])).json()["workflows"] is False  # Workflows is for marketing admins
    assert (await api.get(f"{PLAN}/menu", headers=raghav[1])).json()["workflows"] is True and (await api.get(f"{PLAN}/menu", headers=ceo[1])).json()["workflows"] is True


async def test_every_write_still_refuses_a_marketing_user_who_is_neither_admin_nor_named(api, db_session):
    plain, _head, _raghav, _ceo, _, piece = await _setup(db_session)
    rid = str(uuid.uuid4())
    writes = [("post", f"{PLAN}/research/{rid}/suggest", {}), ("put", f"{PLAN}/research/{rid}/keywords", {"keywords": [{"keyword": "x"}]}), ("post", f"{PLAN}/research/{rid}/approve", None),
              ("post", f"{PLAN}/research/{rid}/reject", None), ("post", f"{PLAN}/slots", {"channel": CHANNEL, "publish_on": "2026-12-09"}), ("put", f"{PLAN}/slots/{rid}/brief", FULL),
              ("put", f"{PLAN}/slots/{rid}/publish-on", {"publish_on": "2026-12-09"}), ("post", f"{PLAN}/slots/create-ahead", None), ("get", f"{PLAN}/people", None), ("put", f"{PLAN}/people", {}),
              ("get", f"{PUBLISH}/settings", None), ("put", f"{PUBLISH}/settings", {"people": []}), ("put", f"{PUBLISH}/{piece.id}/profile", {"profile": "x"}),
              ("post", f"{PUBLISH}/{piece.id}/linkedin-posted", {"url": "https://example.com/x"})]
    for method, url, body in writes:
        got = await getattr(api, method)(url, headers=plain[1], **({"json": body} if body is not None else {}))
        assert got.status_code == 403, (method, url, got.status_code)


async def test_nobody_outside_marketing_opens_anything_or_sees_an_entry(api, db_session):
    *_, outside, piece = await _setup(db_session)
    for who in outside:  # a rep, an SDR, finance, an agency user
        for url in (f"{PLAN}/slots", f"{PLAN}/slots/options", f"{PLAN}/research", PUBLISH, f"{PUBLISH}/pieces"):
            assert (await api.get(url, headers=who[1])).status_code == 403, url
        door = await api.get(f"{PUBLISH}/{piece.id}/page", headers=who[1])
        assert door.status_code == 403 or door.json().get("open") is False
        menu = await api.get(f"{PLAN}/menu", headers=who[1])
        assert menu.status_code == 403 or menu.json() == {"new_menu": False, "content": [], "workflows": False, "demand_gen": []}
