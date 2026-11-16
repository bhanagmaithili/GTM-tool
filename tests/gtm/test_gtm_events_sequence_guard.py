"""The event sequence start never enrols people the normal checks stop, partner-only accounts stay out, and a read-only preview shows who would start."""
from __future__ import annotations

from sqlalchemy import func, select

from gtm.modules.events.accounts_models import EventSequenceRecord
from gtm.modules.sequences.models import EnrollmentRecord
from tests.gtm.factories import insert_row, make_account, make_deal, make_prospect
from tests.gtm.test_gtm_events_accounts import approve_all, make_event, who
from tests.gtm.test_gtm_sequences import CALL, live

PARTNER = "Partnerships-only account: not started from here."


async def counts(session):
    return (await session.scalar(select(func.count()).select_from(EnrollmentRecord)), await session.scalar(select(func.count()).select_from(EventSequenceRecord)))


async def stage(api, db_session):
    rep, token = await who(db_session, "admin", "Rep")
    names = ["Good Co", "Dnd Co", "Nofit Co", "Dncperson Co", "Unsub Co", "Partner Co"]
    ids = {n: await make_account(db_session, name=n, domain=f"{n.split()[0].lower()}.com", assigned_to_id=None if n == "Partner Co" else rep, **({"account_status": "dnd"} if n == "Dnd Co" else {"account_status": "not_a_fit"} if n == "Nofit Co" else {})) for n in names}
    people = {
        "Good Co": await make_prospect(db_session, ids["Good Co"], first_name="Gia", title="VP Sales", email="gia@good.com", phone="+14155550111"),
        "Dnd Co": await make_prospect(db_session, ids["Dnd Co"], first_name="Dan", email="dan@dnd.com", phone="+14155550112"),
        "Nofit Co": await make_prospect(db_session, ids["Nofit Co"], first_name="Nia", email="nia@nofit.com", phone="+14155550113"),
        "Dncperson Co": await make_prospect(db_session, ids["Dncperson Co"], first_name="Dora", email="dora@dncperson.com", phone="+14155550114", do_not_contact=True),
        "Unsub Co": await make_prospect(db_session, ids["Unsub Co"], first_name="Uma", email="uma@unsub.com", phone="+14155550115", sequence_status="unsubscribed"),
        "Partner Co": await make_prospect(db_session, ids["Partner Co"], first_name="Pam", title="VP Sales", email="pam@partner.com", phone="+14155550116"),
    }
    await insert_row(db_session, "company_workspace", company_id=ids["Partner Co"], workspace="partner", status="prospecting")
    event = await make_event(db_session)
    rows = [{"company": n, "domain": f"{n.split()[0].lower()}.com"} for n in names]
    assert (await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": rows}, headers=token)).status_code == 201
    await approve_all(db_session)
    sequence = await live(api, token, [CALL])
    listed = (await api.get(f"/api/v2/events/{event}/accounts", headers=token)).json()
    return rep, token, ids, people, event, sequence, {i["group"] for i in listed["items"]}


async def test_an_event_sequence_never_enrols_people_the_normal_checks_stop_or_partner_only_people(api, db_session):
    _, token, ids, people, event, sequence, groups = await stage(api, db_session)
    left = []
    for group in groups:
        r = await api.post(f"/api/v2/events/{event}/sequences", json={"sequence_id": sequence, "group": group}, headers=token)
        assert r.status_code == 201, r.text
        left += r.json()["left_out"]
    enrolled = {p for p in people.values() if (await db_session.scalars(select(EnrollmentRecord.id).where(EnrollmentRecord.contact_id == p))).first() is not None}
    assert enrolled == {people["Good Co"]}
    assert any(x["reason"] == PARTNER and "Partner Co" in x["name"] for x in left)


async def test_the_preview_shows_who_would_start_and_why_not_and_writes_nothing(api, db_session):
    _, token, ids, people, event, sequence, groups = await stage(api, db_session)
    before = await counts(db_session)
    seen = {}
    for group in groups:
        r = await api.post(f"/api/v2/events/{event}/sequences/preview", json={"sequence_id": sequence, "group": group}, headers=token)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["counts"]["people"] == body["counts"]["will_start"] + body["counts"]["left_out"] == len(body["people"])
        seen.update({p["name"].split()[0]: p for p in body["people"]})
    assert await counts(db_session) == before
    assert seen["Gia"]["status"] == "will_start" and seen["Gia"]["reason"] is None and seen["Gia"]["account_name"] == "Good Co" and seen["Gia"]["flags"] == []
    assert seen["Pam"]["status"] == "left_out" and seen["Pam"]["reason"] == PARTNER
    for name in ("Dan", "Nia", "Dora", "Uma"):
        assert seen[name]["status"] == "left_out" and seen[name]["reason"], name
    # The preview agrees with a real start.
    for group in groups:
        await api.post(f"/api/v2/events/{event}/sequences", json={"sequence_id": sequence, "group": group}, headers=token)
    started = {p for p in people.values() if (await db_session.scalars(select(EnrollmentRecord.id).where(EnrollmentRecord.contact_id == p))).first() is not None}
    assert started == {people[n] for n in ("Good Co",)} and {n for n, p in seen.items() if p["status"] == "will_start"} == {"Gia"}


async def test_the_preview_labels_customers_ceos_and_people_below_director_but_they_still_start(api, db_session):
    rep, token = await who(db_session, "admin", "Rep")
    a = await make_account(db_session, name="Cust Co", domain="cust.com", assigned_to_id=rep)
    await make_deal(db_session, a, stage="closed_won")
    await make_prospect(db_session, a, first_name="Cee", title="CEO", email="cee@cust.com", phone="+14155550121")
    await make_prospect(db_session, a, first_name="Joe", title="Analyst", email="joe@cust.com", phone="+14155550122")
    event = await make_event(db_session)
    await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": [{"company": "Cust Co", "domain": "cust.com"}]}, headers=token)
    await approve_all(db_session)
    sequence = await live(api, token, [CALL])
    group = (await api.get(f"/api/v2/events/{event}/accounts", headers=token)).json()["items"][0]["group"]
    body = (await api.post(f"/api/v2/events/{event}/sequences/preview", json={"sequence_id": sequence, "group": group}, headers=token)).json()
    by = {p["name"].split()[0]: p for p in body["people"]}
    assert "ceo" in by["Cee"]["flags"] and "below_director" not in by["Cee"]["flags"] and by["Cee"]["status"] == "will_start"
    assert "below_director" in by["Joe"]["flags"] and by["Joe"]["status"] == "will_start"
    assert by["Cee"]["flags"].count("customer") == 1 and "customer" in by["Joe"]["flags"]


async def test_the_preview_follows_the_same_permissions_and_own_accounts_rule_as_the_start(api, db_session):
    ada, ada_token = await who(db_session, "ae", "Ada")
    sam, sam_token = await who(db_session, "sdr", "Sam")
    _, mkt = await who(db_session, "marketing", "Mia")
    mine = await make_account(db_session, name="Acme Corp", domain="acme.com", assigned_to_id=ada)
    theirs = await make_account(db_session, name="Globex", domain="globex.io", assigned_to_id=sam)
    await make_prospect(db_session, mine, first_name="Pia", title="VP Sales", email="pia@acme.com", phone="+14155550101")
    await make_prospect(db_session, theirs, first_name="Gus", title="VP Sales", email="gus@globex.io", phone="+14155550102")
    event = await make_event(db_session)
    rows = [{"company": "Acme Corp", "domain": "acme.com"}, {"company": "Globex", "domain": "globex.io"}]
    await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": rows}, headers=mkt)
    await approve_all(db_session)
    base = f"/api/v2/events/{event}"
    by_name = {i["name"]: i["id"] for i in (await api.get(f"{base}/accounts", headers=ada_token)).json()["items"]}
    _, admin_token = await who(db_session, "admin", "Sequencer")
    sequence = await live(api, admin_token, [CALL])  # a sales sequence is made by Sales; marketing only starts it for an event's accounts
    group = {"sequence_id": sequence, "group": "already_prospected"}
    before = await counts(db_session)
    assert (await api.post(f"{base}/sequences/preview", json=group, headers=ada_token)).status_code == 403
    assert (await api.post(f"{base}/sequences/mine/preview", json={**group, "account_ids": [by_name["Acme Corp"]]}, headers=ada_token)).status_code == 200
    assert (await api.post(f"{base}/sequences/mine/preview", json={**group, "account_ids": [by_name["Globex"]]}, headers=ada_token)).status_code == 403
    assert (await api.post(f"{base}/sequences/mine/preview", json=group, headers=ada_token)).status_code == 403
    assert (await api.post(f"{base}/sequences/mine/preview", json={**group, "account_ids": [by_name["Globex"]]}, headers=sam_token)).status_code == 200
    assert (await api.post(f"{base}/sequences/preview", json=group, headers=mkt)).status_code == 200
    assert await counts(db_session) == before
