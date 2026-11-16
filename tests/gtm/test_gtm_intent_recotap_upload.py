"""Ask 18: Recotap engaged and visiting accounts from a CSV become marketing signals on the account: off by default, once per row, dry run writes nothing."""
from __future__ import annotations

from sqlalchemy import func, select

from gtm.modules.intent.models import IntentAlertRecord, IntentSignalRecord
from tests.gtm.factories import bearer, make_account, make_user, token_for

URL = "/api/v2/intent/marketing-signals/recotap-upload"
CSV = (
    "Account Name,Domain,Activity Type,Last Activity Date,Campaign,Account Score,Journey Stage\n"
    "Acme,https://www.acme.com/,Ad click,2026-11-10,Q4 ABM,72,Engaged\n"
    "Acme,acme.com,Website visit,2026-11-11,,72,Engaged\n"
    "Nobody Ltd,nobody.io,Ad impression,2026-11-12,Q4 ABM,10,Aware\n"
    "No domain,,Ad click,2026-11-12,,,\n"
    "Bad date,acme.com,Ad click,someday,,,\n"
)


async def _users(db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    mkt = token_for(await make_user(db_session, role="marketing"), "marketing")
    return admin, mkt


def _file(body=CSV):
    return {"file": ("recotap.csv", body, "text/csv")}


async def _on(api, admin):
    assert (await api.put("/api/v2/intent/settings", json={"marketing_signals_enabled": True}, headers=bearer(admin))).status_code == 200


async def test_off_by_default_keeps_nothing(api, db_session):
    admin, mkt = await _users(db_session)
    sent = await api.post(URL, files=_file(), headers=bearer(mkt))
    assert sent.status_code == 200 and sent.json()["disabled"] is True and sent.json()["stored"] == 0
    assert await db_session.scalar(select(func.count()).select_from(IntentSignalRecord)) == 0


async def test_rows_become_signals_on_the_account_once_and_a_dry_run_writes_nothing(api, db_session):
    admin, mkt = await _users(db_session)
    await _on(api, admin)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    await db_session.commit()

    dry = await api.post(URL + "?dry_run=true", files=_file(), headers=bearer(mkt))
    assert (dry.json()["stored"], dry.json()["dry_run"]) == (3, True)
    assert await db_session.scalar(select(func.count()).select_from(IntentSignalRecord)) == 0

    real = (await api.post(URL, files=_file(), headers=bearer(mkt))).json()
    assert (real["rows"], real["stored"], real["on_account"], real["unmatched"], real["bad"], real["duplicates"]) == (5, 3, 2, 1, 2, 0)
    assert [n["row"] for n in real["notes"]] == [5, 6]
    db_session.expire_all()
    rows = (await db_session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.source == "marketing"))).all()
    by = {(r.domain, r.type): r for r in rows}
    assert set(by) == {("acme.com", "ad_engagement"), ("acme.com", "high_intent_page_visit"), ("nobody.io", "ad_engagement")}
    assert by[("acme.com", "ad_engagement")].company_id == company and by[("acme.com", "ad_engagement")].strength == "weak"
    assert "Recotap score 72" in by[("acme.com", "ad_engagement")].detail and by[("acme.com", "high_intent_page_visit")].strength == "medium"
    assert by[("nobody.io", "ad_engagement")].triage == "unmatched"
    assert await db_session.scalar(select(func.count()).select_from(IntentAlertRecord)) == 0  # no alert, nothing sent

    again = (await api.post(URL, files=_file(), headers=bearer(mkt))).json()
    assert (again["stored"], again["duplicates"]) == (0, 3)


async def test_default_kind_a_domain_column_and_roles(api, db_session):
    admin, mkt = await _users(db_session)
    await _on(api, admin)
    visit = await api.post(URL + "?kind=high_intent_page_visit", files=_file("Domain,Date\nacme.com,2026-11-10\n"), headers=bearer(mkt))
    assert visit.json()["stored"] == 1
    assert (await db_session.scalar(select(IntentSignalRecord.type).where(IntentSignalRecord.domain == "acme.com"))) == "high_intent_page_visit"
    assert (await api.post(URL, files=_file("a,b\n1,2\n"), headers=bearer(mkt))).status_code == 422
    for role in ("ae", "sdr", "finance"):
        tok = token_for(await make_user(db_session, role=role), role)
        assert (await api.post(URL, files=_file(), headers=bearer(tok))).status_code == 403
    assert (await api.post(URL, files=_file())).status_code == 401


async def test_one_uploaded_row_and_one_posted_signal_show_on_the_account_timeline(api, db_session):
    admin, mkt = await _users(db_session)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    await db_session.commit()
    off = await api.get(f"/api/v2/timeline/accounts/{company}", headers=bearer(mkt))
    assert off.status_code == 200 and [i for i in off.json()["items"] if i["kind"] == "marketing_signal"] == []

    await _on(api, admin)
    assert (await api.post(URL, files=_file("Domain,Type,Date,Campaign\nacme.com,Ad click,2026-11-10,Q4 ABM\n"), headers=bearer(mkt))).json()["stored"] == 1
    made = await api.post("/api/v2/intake/keys", json={"name": "Visitor tool", "channel": "other:Website"}, headers=bearer(admin))
    one = await api.post("/api/v2/intent/marketing-signals", json={"events": [{"event_id": "visit-1", "type": "high_intent_page_visit", "company": {"domain": "acme.com"}, "url": "https://beacon.li/pricing", "occurred_at": "2026-11-12T09:00:00Z"}]}, headers={"X-Beacon-Key": made.json()["key"]})
    assert one.status_code == 202 and one.json()["stored"] == 1

    items = [i for i in (await api.get(f"/api/v2/timeline/accounts/{company}", headers=bearer(mkt))).json()["items"] if i["kind"] == "marketing_signal"]
    assert [(i["title"], i["details"].get("campaign")) for i in items] == [("Visited the site", None), ("Engaged with an ad", "Q4 ABM")]
    assert items[0]["details"]["strength"] == "strong"  # a pricing page visit
