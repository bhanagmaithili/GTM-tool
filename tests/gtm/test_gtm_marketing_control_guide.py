"""Ask 24: How it feeds is data, edited by marketing admins without a release, with live counts for who owns what; nobody else reads or writes it."""
from __future__ import annotations

from datetime import timedelta

from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import _person, _task
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan


async def test_how_it_feeds_reads_defaults_then_an_admin_edit_sticks_and_owner_counts_are_live(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, plain = await _person(db_session, "marketing", name="Harika Rao")
    await _plan(db_session, harika)
    await _task(db_session, harika, "Write post", utc_now_naive() + timedelta(days=2))
    await db_session.commit()
    first = (await api.get(f"{BASE}/guide", headers=ceo)).json()
    assert [b["key"] for b in first["blocks"]] == ["cycle", "kinds", "split", "owns"] and not any(b["edited"] for b in first["blocks"])
    kinds = next(b for b in first["blocks"] if b["key"] == "kinds")
    assert len(kinds["heads"]) == 4 and any("Needs build" in r[2] for r in kinds["rows"])
    assert first["live"]["Harika"] == "1 channel, 1 open action item"
    # An admin edit stays; a bad shape is refused.
    url = f"{BASE}/guide/kinds"
    assert (await api.put(url, json={"rows": [["Only one cell"]]}, headers=ceo)).status_code == 422
    assert (await api.put(url, json={"rows": [["", "a", "b", "c"]]}, headers=ceo)).status_code == 422
    assert (await api.put(f"{BASE}/guide/nope", json={"rows": []}, headers=ceo)).status_code == 404
    edited = [r[:2] + ["Exists"] + r[3:] for r in kinds["rows"]]
    after = (await api.put(url, json={"rows": edited}, headers=ceo)).json()
    block = next(b for b in after["blocks"] if b["key"] == "kinds")
    assert block["edited"] is True and all(r[2] == "Exists" for r in block["rows"]) and block["updated_by"]["name"]
    assert next(b for b in (await api.get(f"{BASE}/guide", headers=ceo)).json()["blocks"] if b["key"] == "kinds")["edited"] is True
    # Non-admins can neither read nor change it.
    assert (await api.get(f"{BASE}/guide", headers=plain)).status_code == 403
    assert (await api.put(url, json={"rows": edited}, headers=plain)).status_code == 403
