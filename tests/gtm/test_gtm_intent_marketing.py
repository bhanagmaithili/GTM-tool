"""Marketing engagement as intent signals: off by default, once per event_id, a strong one flags a watched account, nothing alerts."""
from __future__ import annotations

from sqlalchemy import func, select

from gtm.modules.intent.models import IntentAlertRecord, IntentSignalRecord, IntentWatchRecord
from tests.gtm.factories import bearer, make_user, token_for

URL = "/api/v2/intent/marketing-signals"


async def _sender(api, admin: str) -> dict:
    made = await api.post("/api/v2/intake/keys", json={"name": "Marketing", "channel": "other:Website"}, headers=bearer(admin))
    return {"X-Beacon-Key": made.json()["key"]}


def _event(event_id: str, **fields) -> dict:
    return {"event_id": event_id, "type": "lead_form_filled", "company": {"domain": "acme.com"}, **fields}


async def test_off_by_default_stores_nothing(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    sent = await api.post(URL, json={"events": [_event("e1")]}, headers=await _sender(api, admin))
    assert sent.status_code == 202 and sent.json()["disabled"] is True
    assert await db_session.scalar(select(func.count()).select_from(IntentSignalRecord)) == 0
    assert (await api.post(URL, json={"events": [_event("e1")]})).status_code == 401


async def test_once_per_event_flags_strong_only_and_creates_no_alert(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    send = await _sender(api, admin)
    saved = await api.put("/api/v2/intent/settings", json={"marketing_signals_enabled": True}, headers=bearer(admin))
    assert saved.status_code == 200 and saved.json()["settings"]["marketing_signals_enabled"] is True
    db_session.add(IntentWatchRecord(domain="acme.com", company_name="Acme", segment="warm", sweep_state={}))
    await db_session.commit()

    weak = await api.post(URL, json={"events": [_event("ad-1", type="ad_engagement", source="linkedin_ads", campaign="Q4")]}, headers=send)
    assert weak.json()["stored"] == 1 and weak.json()["flagged"] == 0
    strong = await api.post(URL, json={"events": [_event("f-1", asset="Demo form", campaign="Q4"), _event("f-1"), _event("p-1", company={"domain": "nobody.io"}, type="high_intent_page_visit", url="https://beacon.li/pricing")]}, headers=send)
    body = strong.json()
    assert (body["received"], body["stored"], body["duplicates"], body["flagged"], body["unmatched"]) == (3, 2, 1, 1, 1)

    db_session.expire_all()
    watch = await db_session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.domain == "acme.com"))
    assert watch.trigger_reason == "marketing_engagement"
    page = await db_session.scalar(select(IntentSignalRecord).where(IntentSignalRecord.signal_key == "p-1"))
    assert (page.strength, page.triage) == ("strong", "unmatched")
    assert await db_session.scalar(select(func.count()).select_from(IntentAlertRecord)) == 0

    listed = await api.get(f"{URL}?workspace=sales&domain=acme.com", headers=bearer(admin))
    assert {row["event_id"] for row in listed.json()} == {"ad-1", "f-1"}
    assert await api.get(f"{URL}?workspace=partner", headers=bearer(admin)) is not None


async def test_flat_utm_names_win_over_nested(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    send = await _sender(api, admin)
    await api.put("/api/v2/intent/settings", json={"marketing_signals_enabled": True}, headers=bearer(admin))
    sent = await api.post(URL, json={"events": [_event("u-1", utm={"source": "old", "medium": "paid"}, utm_source="linkedin", utm_term="cpq", landing_page_url="https://beacon.li/x")]}, headers=send)
    assert sent.json()["stored"] == 1
    row = (await api.get(f"{URL}?domain=acme.com", headers=bearer(admin))).json()[0]
    assert row["utm"] == {"utm_source": "linkedin", "utm_medium": "paid", "utm_term": "cpq"} and row["landing_page_url"] == "https://beacon.li/x"


async def test_a_logged_reply_becomes_one_signal_and_is_off_with_the_switch(api, db_session):
    from gtm.modules.intent.marketing import Person, record_reply
    from gtm.platform.types import utc_now_naive

    now = utc_now_naive()
    ask = dict(reply_id="r1", domain="acme.com", text="Can we see pricing?", channel="linkedin", person=Person(name="A B"), now=now)
    assert (await record_reply(db_session, **ask)).disabled is True  # switch off: nothing stored
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    await api.put("/api/v2/intent/settings", json={"marketing_signals_enabled": True}, headers=bearer(admin))
    db_session.add(IntentWatchRecord(domain="acme.com", company_name="Acme", segment="warm", sweep_state={}))
    await db_session.commit()
    assert (await record_reply(db_session, **ask)).stored == 1
    assert (await record_reply(db_session, **ask)).duplicates == 1
    await db_session.commit()
    rows = (await db_session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.signal_key == "reply:r1"))).all()
    assert len(rows) == 1 and (rows[0].type, rows[0].source, rows[0].strength) == ("post_reply", "marketing", "medium")
