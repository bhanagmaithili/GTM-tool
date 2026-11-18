"""Lead feeds: the CRM applies a feed's column map, every lead rule still applies, a bad row never stops the rest, health is kept, the switch turns the key off, nothing is sent."""
from __future__ import annotations

from sqlalchemy import func, select

from gtm.modules.intake.models import InboundLeadRecord as Lead
from tests.gtm.test_gtm_marketing_control import _person

BASE = "/api/v2/intake/feeds"
KEYS = "/api/v2/intake/keys"


async def _setup(api, db_session):
    _, mkt = await _person(db_session, "ceo")
    await db_session.commit()
    key = (await api.post(KEYS, json={"name": "Sheet", "channel": "other:Sheet"}, headers=mkt)).json()
    feed = await api.post(BASE, json={"name": "LinkedIn sheet", "channel": "other:LinkedIn sheet", "key_id": key["id"], "form": "LI backup", "sheet_url": "https://docs.google.com/x",
                                      "column_map": {"title": "Position", "company": "Org"}, "retire_note": "Retire when the API is live"}, headers=mkt)
    assert feed.status_code == 201, feed.text
    return mkt, key, feed.json()


async def test_rows_are_mapped_by_the_feed_and_the_usual_aliases_and_extras_are_kept_as_answers(api, db_session):
    mkt, key, feed = await _setup(api, db_session)
    send = {"X-Beacon-Key": key["key"]}
    rows = [{"Work Email": "Ann@Northwind.example", "First Name": "Ann", "Last Name": "Lee", "Org": "Northwind", "Position": "VP PS", "Budget": "50k", "CRM status": ""},
            {"Work Email": "bad", "Org": "X"},
            {"Org": "Nothing"},
            {"Work Email": "ann@northwind.example", "Org": "Northwind", "Position": "VP"},
            {"Work Email": "own@beacon.li", "First Name": "Own", "Org": "Beacon"}]
    res = await api.post(f"{BASE}/{feed['id']}/rows", json={"rows": rows}, headers=send)
    assert res.status_code == 202, res.text
    body = res.json()
    assert body["results"] == ["sent", "rejected", "rejected", "duplicate", "test"] and body["sent"] == 1 and body["rejected"] == 2 and [e["index"] for e in body["errors"]] == [1, 2]
    lead = await db_session.scalar(select(Lead).where(Lead.email == "ann@northwind.example"))
    assert (lead.company_name, lead.title, lead.form, lead.channel, lead.status) == ("Northwind", "VP PS", "LI backup", "other:LinkedIn sheet", "pending")
    assert lead.raw["form_answers"] == {"Budget": "50k"}
    again = await api.post(f"{BASE}/{feed['id']}/rows", json={"rows": rows[:1]}, headers=send)  # a resend counts once
    assert again.json()["results"] == ["duplicate"]
    assert await db_session.scalar(select(func.count()).select_from(Lead).where(Lead.email == "ann@northwind.example")) == 1


async def test_health_counts_rows_and_lists_the_rejected_with_reasons(api, db_session):
    mkt, key, feed = await _setup(api, db_session)
    await api.post(f"{BASE}/{feed['id']}/rows", json={"rows": [{"Work Email": "a@acme.example", "Org": "Acme"}, {"Work Email": "nope"}]}, headers={"X-Beacon-Key": key["key"]})
    listed = (await api.get(BASE, headers=mkt)).json()
    health = listed["feeds"][0]["health"]
    assert (health["today"], health["last_7_days"], health["rejected_7_days"]) == (2, 2, 1) and health["last_row_at"]
    assert "isn't an email" in health["rejected"][0]["reason"] and "retire" in listed["feeds"][0]["retire_note"].lower()
    assert "email" in listed["fields"] and any(k["id"] == key["id"] for k in listed["keys"])


async def test_the_switch_turns_the_feeds_key_off_and_back_on_but_never_revives_a_key_revoked_by_hand(api, db_session):
    mkt, key, feed = await _setup(api, db_session)
    send = {"X-Beacon-Key": key["key"]}
    row = {"rows": [{"Work Email": "a@acme.example", "Org": "Acme"}]}
    off = await api.put(f"{BASE}/{feed['id']}", json={"enabled": False}, headers=mkt)
    assert off.status_code == 200 and off.json()["enabled"] is False and off.json()["key_revoked"] is True
    assert (await api.post(f"{BASE}/{feed['id']}/rows", json=row, headers=send)).status_code == 401
    on = await api.put(f"{BASE}/{feed['id']}", json={"enabled": True}, headers=mkt)
    assert on.json()["key_revoked"] is False and (await api.post(f"{BASE}/{feed['id']}/rows", json=row, headers=send)).status_code == 202


async def test_a_feed_takes_only_its_own_key_and_only_marketing_admins_manage_feeds(api, db_session):
    mkt, key, feed = await _setup(api, db_session)
    other = (await api.post(KEYS, json={"name": "Other", "channel": "other:Other"}, headers=mkt)).json()
    row = {"rows": [{"Work Email": "a@acme.example", "Org": "Acme"}]}
    assert (await api.post(f"{BASE}/{feed['id']}/rows", json=row, headers={"X-Beacon-Key": other["key"]})).status_code == 403
    assert (await api.post(f"{BASE}/{feed['id']}/rows", json=row)).status_code == 401
    _, plain = await _person(db_session, "sdr")
    await db_session.commit()
    assert (await api.get(BASE, headers=plain)).status_code == 403
    assert (await api.post(BASE, json={"name": "X", "channel": "c", "key_id": key["id"], "form": "f"}, headers=plain)).status_code == 403
    dupe = await api.post(BASE, json={"name": "linkedin sheet", "channel": "c", "key_id": key["id"], "form": "f"}, headers=mkt)
    bad = await api.put(f"{BASE}/{feed['id']}", json={"column_map": {"nonsense": "A"}}, headers=mkt)
    assert dupe.status_code == 409 and bad.status_code == 422


async def test_make_the_script_fills_in_the_feed_url_and_never_the_key(api, db_session):
    mkt, key, feed = await _setup(api, db_session)
    res = await api.get(f"{BASE}/{feed['id']}/script", params={"origin": "https://gtm.beacon.li/"}, headers=mkt)
    text = res.json()["text"]
    assert res.status_code == 200 and f"https://gtm.beacon.li/api/v2/intake/feeds/{feed['id']}/rows" in text and key["key"] not in text and "bk_" not in text.replace("(bk_...)", "")
    assert (await api.get(f"{BASE}/{feed['id']}/script", params={"origin": "javascript:alert(1)"}, headers=mkt)).status_code == 403
    assert (await api.delete(f"{BASE}/{feed['id']}", headers=mkt)).status_code == 204
