"""Send to platforms: events are built from the stages a paid person reached (once per person, stage and platform), reviewed and held back by a person, and sent only by a click; with no platform connected a send fails each row and keeps it, and a sent row is never sent twice."""
from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select

from gtm.modules.deals.models import StageHistoryRecord
from gtm.modules.lead_scoring import service as scoring
from gtm.modules.platform_sends import service
from gtm.modules.platform_sends.models import PlatformEventRecord as Event
from gtm.platform import workspace
from tests.gtm.factories import make_deal
from tests.gtm.test_gtm_lead_scoring import NOW, _lead
from tests.gtm.test_gtm_marketing_control import _person

BASE = "/api/v2/platform-sends"
PAID = {"touch_channel": "Google Ads", "touch_group": "Paid", "gclid": "Cj0KCQiAtest-click-id-1234567890"}


async def _paid(db_session, company="Adco", attribution=None, **kw):
    lead = await _lead(db_session, company=company, **kw)
    lead.attribution = attribution if attribution is not None else dict(PAID)
    lead.received_at = NOW - timedelta(days=3)
    await db_session.flush()
    await scoring.score_lead(db_session, lead, NOW)
    return lead


def test_the_platform_click_id_comes_first_then_the_hashed_email_then_nothing():
    class L:  # a stand-in lead
        def __init__(self, attribution, email):
            self.attribution, self.email = attribution, email

    assert service.identifier_for("google_ads", L({"gbraid": "GB1"}, "jo@x.com")) == ("click_id", "GB1")
    kind, value = service.identifier_for("linkedin", L({"gclid": "not linkedin's"}, " Jo@X.com "))
    assert kind == "email_hash" and value == service.hashed("jo@x.com") and len(value) == 64
    assert service.identifier_for("meta", L({}, None)) == (None, None) and service.identifier_for("meta", L({"fbclid": "F", "fbc": "fb.1.1.F"}, None))[1] == "fb.1.1.F"
    assert service.mask("abcdefghijklmnop") == "abcdef…mnop" and service.mask(None) == ""


async def test_a_paid_person_who_became_an_mql_gets_one_row_with_the_fixed_value_and_building_again_adds_none(db_session):
    mql = await _paid(db_session)
    await _paid(db_session, company="Organico", attribution={"touch_channel": "Google", "touch_group": "Organic search"})  # not paid: no platform to tell
    await _paid(db_session, company="Cold", title="Marketing Manager", lead_type="other", employees=20, arr=None)  # paid but never an MQL
    assert await service.build(db_session, NOW) == 1
    rows = list((await db_session.scalars(select(Event))).all())
    assert [(r.lead_id, r.platform, r.stage, r.value, r.status, r.identifier_kind) for r in rows] == [(mql.id, "google_ads", "mql", Decimal("100.00"), "pending", "click_id")]
    assert await service.build(db_session, NOW + timedelta(hours=1)) == 0  # once per person, stage and platform


async def test_deal_stages_are_built_for_the_accounts_first_paid_person_with_the_deals_own_value_and_no_identifier_or_an_old_event_is_skipped(db_session):
    first = await _paid(db_session, company="Dealco")
    other = await _paid(db_session, company="Dealco2", attribution={**PAID, "gclid": "Cj0KCQiAsecond-person-1234567890"})
    other.account_id, other.email = first.account_id, "second@dealco.com"
    deal = await make_deal(db_session, first.account_id, stage="poc_agreed", value=Decimal("40000"))
    for stage, days in (("demo_done", 20), ("poc_agreed", 10)):
        db_session.add(StageHistoryRecord(id=uuid.uuid4(), deal_id=deal, to_stage=stage, changed_at=NOW - timedelta(days=days)))
    nameless = await _paid(db_session, company="Nomatch", attribution={"touch_channel": "OpenAI Ads", "touch_group": "Paid"})
    nameless.email = None
    await db_session.flush()
    await service.build(db_session, NOW)
    got = {(r.lead_id, r.stage): r for r in (await db_session.scalars(select(Event))).all()}
    assert got[(first.id, "sql")].value == Decimal("5000.00") and got[(first.id, "opportunity")].value == Decimal("40000.00")  # SQL is fixed; the opportunity carries the deal's value
    assert (other.id, "sql") not in got and (other.id, "mql") in got  # the account's deal stages are sent once, for its first paid person
    assert got[(nameless.id, "mql")].status == "skipped" and "no identifier" in got[(nameless.id, "mql")].reason
    later = await service.build(db_session, NOW + timedelta(days=100))  # nothing new, but an event that is too old when first built is skipped
    assert later == 0
    old = await _paid(db_session, company="Oldco")
    old.attribution = {"touch_channel": "Meta Ads", "touch_group": "Paid", "fbclid": "abc"}
    await db_session.flush()
    await scoring.score_lead(db_session, old, NOW)
    await service.build(db_session, NOW + timedelta(days=100))
    assert next(r for r in (await db_session.scalars(select(Event))).all() if r.lead_id == old.id).reason.startswith("expired")


async def test_send_without_a_connected_platform_fails_each_row_and_keeps_it_and_a_connected_one_sends_each_row_once(api, db_session):
    ceo, h = await _person(db_session, "ceo")
    sender_id, vinay = await _person(db_session, "marketing", name="Vinay")
    _, harika = await _person(db_session, "marketing", name="Harika")
    lead = await _paid(db_session, company="Sendco")
    await db_session.commit()
    summary = (await api.get(f"{BASE}/summary", headers=harika)).json()
    assert [p["key"] for p in summary["platforms"]] == ["google_ads", "linkedin", "reddit", "meta", "openai"] and summary["can_send"] is False and not any(p["connected"] for p in summary["platforms"])
    assert (await api.post(f"{BASE}/build", headers=vinay)).status_code == 403  # nobody is named for sending yet: admins only
    assert (await api.post(f"{BASE}/build", headers=h)).json() == {"added": 1}
    await api.put("/api/v2/lead-scoring/roles", json={"people": {"send": [str(sender_id)]}}, headers=h)
    listed = (await api.get(f"{BASE}/rows", params={"platform": "google_ads"}, headers=harika)).json()["items"]
    assert len(listed) == 1 and listed[0]["stage_label"] == "MQL" and listed[0]["identifier"] == "Cj0KCQ…7890" and listed[0]["person"] == "Jo Lee"
    row = listed[0]["id"]
    assert (await api.put(f"{BASE}/rows/{row}/hold", json={"held": True}, headers=harika)).status_code == 403
    assert (await api.put(f"{BASE}/rows/{row}/hold", json={"held": True}, headers=vinay)).json()["status"] == "held"
    assert (await api.post(f"{BASE}/platforms/google_ads/send", headers=vinay)).json() == {"platform": "google_ads", "sent": 0, "failed": 0, "skipped": 0, "connected": False}  # held back: not touched
    await api.put(f"{BASE}/rows/{row}/hold", json={"held": False}, headers=vinay)
    failed = (await api.post(f"{BASE}/platforms/google_ads/send", headers=vinay)).json()
    assert failed == {"platform": "google_ads", "sent": 0, "failed": 1, "skipped": 0, "connected": False}
    again = (await api.get(f"{BASE}/rows", params={"platform": "google_ads"}, headers=vinay)).json()["items"][0]
    assert again["status"] == "failed" and again["reason"] == "Platform not connected" and again["attempts"] == 1  # kept, with the reason
    calls: list[int] = []

    async def fake(rows):
        calls.append(len(rows))
        return {r.id: (True, None) for r in rows}

    service.SENDERS["google_ads"] = fake
    try:
        assert (await api.get(f"{BASE}/summary", headers=vinay)).json()["platforms"][0]["connected"] is True
        ok = (await api.post(f"{BASE}/platforms/google_ads/send", headers=vinay)).json()
        assert ok["sent"] == 1 and ok["failed"] == 0
        assert (await api.post(f"{BASE}/platforms/google_ads/send", headers=vinay)).json()["sent"] == 0 and calls == [1]  # a sent row is never sent twice
        assert (await api.put(f"{BASE}/rows/{row}/hold", json={"held": True}, headers=vinay)).status_code == 409
        assert (await api.post(f"{BASE}/platforms/nowhere/send", headers=vinay)).status_code == 422
    finally:
        service.SENDERS.pop("google_ads", None)
    assert lead.id is not None and (await db_session.scalar(select(Event.sent_by_id))) == sender_id


async def test_the_event_mapping_changes_the_value_the_deal_stage_and_the_window_for_rows_built_from_then_on(api, db_session):
    ceo, h = await _person(db_session, "ceo")
    _, harika = await _person(db_session, "marketing", name="Harika")
    got = (await api.get(f"{BASE}/mapping", headers=harika)).json()
    assert got["values"] == {"mql": "100.00", "sql": "5000.00"} and got["deal_stage"]["demo_done"] == "sql" and got["windows"]["google_ads"] == 90 and got["changed"] is False and got["can_edit"] is False
    body = {"values": {"mql": "150", "sql": "7500"}, "deal_stage": {"demo_done": "sql", "poc_done": "opportunity", "closed_won": "closed_won"}, "windows": {"google_ads": 60, "linkedin": 90, "meta": 7, "reddit": 30, "openai": 30}}
    assert (await api.put(f"{BASE}/mapping", json=body, headers=harika)).status_code == 403  # a marketing admin's
    for bad, why in (({**body, "values": {"mql": "0", "sql": "5"}}, "between"), ({**body, "deal_stage": {"nonsense": "sql"}}, "not a deal stage"), ({**body, "deal_stage": {}}, "At least one"), ({**body, "windows": {**body["windows"], "meta": 0}}, "1 to 365")):
        refused = await api.put(f"{BASE}/mapping", json=bad, headers=h)
        assert refused.status_code == 422 and why in str(refused.json()), why
    saved = (await api.put(f"{BASE}/mapping", json=body, headers=h)).json()
    assert saved["values"]["mql"] == "150.00" and saved["changed"] is True and saved["saved_by"] and saved["can_edit"] is True
    first = await _paid(db_session, company="Mapco")
    deal = await make_deal(db_session, first.account_id, stage="poc_done", value=Decimal("55000"))
    for stage, days in (("demo_done", 20), ("poc_agreed", 12), ("poc_done", 5)):
        db_session.add(StageHistoryRecord(id=uuid.uuid4(), deal_id=deal, to_stage=stage, changed_at=NOW - timedelta(days=days)))
    await db_session.flush()
    await service.build(db_session, NOW)
    rows = {r.stage: r for r in (await db_session.scalars(select(Event).where(Event.lead_id == first.id))).all()}
    assert rows["mql"].value == Decimal("150.00") and rows["sql"].value == Decimal("7500.00")  # the new values
    assert rows["opportunity"].value == Decimal("55000.00") and (NOW - rows["opportunity"].event_time).days == 5  # POC done now makes the opportunity, not POC agreed
    workspace.scope(db_session, workspace.MARKETING)  # the test's one session was read as Sales by the build
    reset = (await api.post(f"{BASE}/mapping/reset", headers=h)).json()
    assert reset["values"]["mql"] == "100.00" and reset["changed"] is False
