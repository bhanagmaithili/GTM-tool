"""Every Dials and Touches figure on the Quota tab links to the rows it counts: the card's number, the list's total and the list's length are one number."""
from __future__ import annotations

from datetime import datetime

import pytest

from tests.gtm.factories import add_activity, bearer, make_account, make_prospect, make_user, token_for
from tests.gtm.test_gtm_sales_plan import _on_plan

ON = "2026-08-15"  # Q3 of a calendar fiscal year: July to September
IN_MONTH = [datetime(2026, 8, 10, 12), datetime(2026, 8, 12, 12)]
IN_QUARTER_ONLY = [datetime(2026, 7, 6, 12), datetime(2026, 9, 2, 12)]
OUTSIDE = datetime(2026, 10, 3, 12)


async def _seed(db):
    sdr = await make_user(db, role="sdr", name="Bhavya", email="bhavya.q@beacon.li")
    other = await make_user(db, role="sdr", name="Mahesh", email="mahesh.q@beacon.li")
    account = await make_account(db, name="Acme", domain="acme.example", sdr_id=sdr)
    buyer = await make_prospect(db, account, first_name="Pat", last_name="Lee", email="buyer@acme.example")
    to = {"email_to": "buyer@acme.example", "contact_id": buyer}
    for n, at in enumerate([*IN_MONTH, *IN_QUARTER_ONLY, OUTSIDE]):
        await add_activity(db, type="email", source="instantly", email_from="bhavya.q@beaconli.co", email_message_id=f"m{n}", email_subject=f"Hello {n}", created_at=at, **to)
        await add_activity(db, type="call", source="manual", created_by_id=sdr, contact_id=buyer, call_outcome="connected", created_at=at)
        await add_activity(db, type="linkedin", medium="linkedin", source="manual", created_by_id=sdr, contact_id=buyer, content="Connected", created_at=at)
        await add_activity(db, type="whatsapp", medium="whatsapp", source="manual", created_by_id=sdr, contact_id=buyer, created_at=at)
    at = IN_MONTH[0]
    # The same message twice, an Aircall call in two rows, a send nobody is mapped to, a private email, and a teammate's own activity: none add to Bhavya's figures.
    await add_activity(db, type="email", source="instantly", email_from="bhavya.q@beaconli.co", email_message_id="m0", created_at=at, **to)
    await add_activity(db, type="call", source="aircall", call_id="ac-1", aircall_user_name="Bhavya", contact_id=buyer, created_at=at)
    await add_activity(db, type="call", source="aircall", call_id="ac-1", aircall_user_name="Bhavya", call_outcome="answered", contact_id=buyer, created_at=at)
    await add_activity(db, type="email", source="instantly", email_from="ghost@beaconli.co", email_message_id="g1", created_at=at, **to)
    await add_activity(db, type="email", source="instantly", email_from="bhavya.q@beaconli.co", email_message_id="p1", email_to="friend@private.example", created_at=at)
    await add_activity(db, type="call", source="manual", created_by_id=other, call_outcome="connected", created_at=at)
    await add_activity(db, type="linkedin", medium="linkedin", source="manual", created_by_id=other, created_at=at)
    await add_activity(db, type="linkedin", medium="linkedin", source="manual", created_at=at)  # nobody's
    return sdr, other


@pytest.mark.parametrize("period", ["month", "quarter"])
async def test_each_figure_equals_its_lists_total_and_length(api, db_session, period):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    sdr, other = await _seed(db_session)
    await _on_plan(api, admin, (sdr, "sdr", None), (other, "sdr", None))
    head = bearer(token_for(sdr, "sdr"))

    card = (await api.get(f"/api/v2/plan/people/{sdr}", params={"on": ON, "period": period}, headers=bearer(admin))).json()["sdr"]["activity"]
    figures = {m["key"]: int(m["value"]) for m in card}
    assert figures["dials"] == (3 if period == "month" else 5)  # the logged calls and the one Aircall call (two rows)

    async def rows(kind: str, headers=head):
        response = await api.get(f"/api/v2/plan/people/{sdr}/activity-rows", params={"kind": kind, "period": period, "on": ON}, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    out = {kind: await rows(kind) for kind in ("dials", "touches", "emails", "linkedin")}
    for kind, body in out.items():
        assert body["total"] == len(body["items"]), kind
    assert out["dials"]["total"] == figures["dials"]
    assert out["touches"]["total"] == figures["touches"]
    assert out["touches"]["total"] == out["dials"]["total"] + out["emails"]["total"] + out["linkedin"]["total"]
    assert out["emails"]["total"] == (2 if period == "month" else 4)
    assert out["linkedin"]["total"] == (2 if period == "month" else 4)  # WhatsApp is seeded too, and is not counted: nothing captures it
    assert {i["channel"] for i in out["linkedin"]["items"]} == {"linkedin"}
    assert {i["channel"] for i in out["dials"]["items"]} == {"call"}
    assert {i["subject"] for i in out["emails"]["items"]} <= {f"Hello {n}" for n in range(4)} | {None}
    stamps = [i["at"] for i in out["touches"]["items"]]
    assert stamps == sorted(stamps, reverse=True)
    first = out["emails"]["items"][0]
    assert (first["person"], first["account"], first["channel"]) == ("Pat Lee", "Acme", "email")
    # Reading the list as an admin shows the same thing.
    assert (await rows("touches", bearer(admin)))["total"] == out["touches"]["total"]


async def test_a_list_is_capped_at_200_with_the_true_total(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    buyer = await make_prospect(db_session, await make_account(db_session, name="Cap Co", sdr_id=sdr), email="cap@cap.example")
    for n in range(205):
        await add_activity(db_session, type="call", source="manual", created_by_id=sdr, contact_id=buyer, call_outcome="connected", created_at=datetime(2026, 8, 5, 8, n % 60, n // 60))
    body = (await api.get(f"/api/v2/plan/people/{sdr}/activity-rows", params={"kind": "dials", "on": ON}, headers=bearer(token_for(sdr, "sdr")))).json()
    assert (body["total"], len(body["items"])) == (205, 200)


async def test_only_the_person_and_those_who_see_scorecards_open_a_list(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    rival = token_for(await make_user(db_session, role="sdr"), "sdr")
    url = f"/api/v2/plan/people/{sdr}/activity-rows"
    assert (await api.get(url, params={"kind": "dials", "on": ON}, headers=bearer(rival))).status_code == 403
    assert (await api.get(url, params={"kind": "dials", "on": ON}, headers=bearer(token_for(sdr, "sdr")))).status_code == 200
    assert (await api.get(url, params={"kind": "bogus"}, headers=bearer(token_for(sdr, "sdr")))).status_code == 422
