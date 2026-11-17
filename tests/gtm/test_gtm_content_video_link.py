"""A8-1: a video's draft and final-file links must be web addresses, and the piece says which approval stage it is in."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
PIECES = "/api/v2/content-pieces"


async def _marketer(session):
    user = await make_user(session, role="marketing")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, "marketing")), **MARKETING}


async def test_a_link_that_is_not_a_web_address_is_refused_on_create_and_change(api, db_session):
    _, mine = await _marketer(db_session)
    for bad in ("javascript:alert(1)", "ftp://x.example/file", "not a link", "https://a.example/with space"):
        assert (await api.post(PIECES, headers=mine, json={"title": "Demo video", "kind": "video", "link": bad})).status_code == 422
    made = await api.post(PIECES, headers=mine, json={"title": "Demo video", "kind": "video", "link": " https://drive.example/script "})
    assert made.status_code in (200, 201) and made.json()["link"] == "https://drive.example/script" and made.json()["stage"] == 1
    pid = made.json()["id"]
    assert (await api.patch(f"{PIECES}/{pid}", headers=mine, json={"link": "javascript:alert(1)"})).status_code == 422
    ok = await api.patch(f"{PIECES}/{pid}", headers=mine, json={"link": "http://files.example/final.mp4"})
    assert ok.status_code == 200 and ok.json()["link"] == "http://files.example/final.mp4"
    cleared = await api.patch(f"{PIECES}/{pid}", headers=mine, json={"link": ""})
    assert cleared.status_code == 200 and cleared.json()["link"] is None


async def test_a_piece_with_no_link_is_unchanged(api, db_session):
    _, mine = await _marketer(db_session)
    made = await api.post(PIECES, headers=mine, json={"title": "Plain post", "kind": "post", "body": "x"})
    assert made.status_code in (200, 201) and made.json()["link"] is None
