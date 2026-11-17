"""Saving a sequence's steps keeps its audience, motion and theme request, and the owner can be changed (the drawer's owner picker): only by its owner, creator or an admin, never to nobody."""
from __future__ import annotations

from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequences import BASE, MARKETING, STEPS, _marketer, _sequence


async def test_saving_the_steps_keeps_the_motion_the_audience_and_the_theme_request(api, db_session):
    owner, mine = await _marketer(db_session)
    approver, _ = await _marketer(db_session, "marketing_head")
    made = await _sequence(api, mine, approver, persona="Head of Implementation", motion="B - SI partner leads", theme_request="Pick a customer story")
    sid = made["id"]
    assert (made["persona"], made["motion"]) == ("Head of Implementation", "B - SI partner leads")
    put = (await api.put(f"{BASE}/{sid}/steps", headers=mine, json=STEPS)).json()
    assert (put["persona"], put["motion"], put["theme_request"]) == ("Head of Implementation", "B - SI partner leads", "Pick a customer story")  # replacing the steps never touches the sequence's own fields
    changed = (await api.patch(f"{BASE}/{sid}", headers=mine, json={"motion": "A - mid-market"})).json()
    assert changed["motion"] == "A - mid-market"
    again = (await api.put(f"{BASE}/{sid}/steps", headers=mine, json=STEPS[:2])).json()
    assert (again["motion"], again["persona"]) == ("A - mid-market", "Head of Implementation")
    assert (await api.get(f"{BASE}/{sid}", headers=mine)).json()["motion"] == "A - mid-market"  # and it is what is stored
    cleared = (await api.patch(f"{BASE}/{sid}", headers=mine, json={"motion": ""})).json()
    assert cleared["motion"] is None  # an empty box clears it: "unknown" goes to the Brief agent again


async def test_the_owner_can_be_changed_by_its_owner_or_an_admin_but_never_to_nobody(api, db_session):
    owner, mine = await _marketer(db_session)
    approver, _ = await _marketer(db_session, "marketing_head")
    other, theirs = await _marketer(db_session)
    admin = await make_user(db_session, role="admin")
    admin_headers = {**bearer(token_for(admin, "admin")), **MARKETING}
    sid = (await _sequence(api, mine, approver))["id"]
    assert (await api.patch(f"{BASE}/{sid}", headers=theirs, json={"owner_id": str(other)})).status_code == 403  # a stranger cannot take it
    assert (await api.patch(f"{BASE}/{sid}", headers=mine, json={"owner_id": None})).status_code == 422  # nobody is not an owner
    moved = await api.patch(f"{BASE}/{sid}", headers=mine, json={"owner_id": str(other)})
    assert moved.status_code == 200 and moved.json()["owner"]["id"] == str(other)
    assert (await api.patch(f"{BASE}/{sid}", headers=admin_headers, json={"owner_id": str(owner)})).json()["owner"]["id"] == str(owner)  # an admin can always
    assert (await api.patch(f"{BASE}/{sid}", headers=mine, json={"owner_id": "00000000-0000-0000-0000-000000000000"})).status_code == 404  # not a teammate
