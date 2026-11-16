"""The event spend view (finance approvals, phase 4): per event and per category, one line per currency, never converted, nothing paid."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from gtm.modules.events import approvals as rules
from gtm.modules.events.logistics_models import EventBoothItemRecord, EventGoodiesAllocRecord, EventShipmentRecord, EventTravellerRecord, GoodiesInventoryRecord
from gtm.modules.events.models import EventApprovalRecord, EventRecord
from gtm.modules.sourcing.settings import load as load_settings
from tests.gtm.factories import bearer, make_user, token_for

NOW = datetime(2026, 11, 16, 9, 0)
URL = "/api/v2/events/spend"


async def an_event(session, name, currency="USD", expected=None, year=2026, status="Proposed") -> EventRecord:
    row = EventRecord(id=uuid.uuid4(), name=name, date_start=date(2026, 12, 1), edition_year=year, currency=currency, expected_cost_cents=expected, status=status)
    session.add(row)
    await session.flush()
    return row


def ask(session, event, status, cents, currency, kind="expense"):
    session.add(EventApprovalRecord(id=uuid.uuid4(), event_id=event.id, kind=kind, status=status, amount_cents=cents, currency=currency, created_at=NOW))


async def tokens(session):
    out = {}
    for role in ("admin", "marketing", "finance", "ae", "sdr"):
        out[role] = bearer(token_for(await make_user(session, role=role), role=role))
    await session.commit()
    return out


def by_currency(lines):
    return {x["currency"]: x["amount_cents"] for x in lines}


async def test_two_currencies_give_two_lines_and_are_never_summed(api, db_session):
    head = await tokens(db_session)
    us, uk = await an_event(db_session, "US Summit", "USD", 1_000_000), await an_event(db_session, "UK Summit", "GBP", 500_000)
    ask(db_session, us, rules.APPROVED, 200_000, "USD")
    ask(db_session, uk, rules.APPROVED, 300_000, "GBP")
    ask(db_session, uk, rules.APPROVED, 100_000, "USD")  # a request may name another currency than the event's
    await db_session.commit()
    body = (await api.get(URL, headers=head["marketing"])).json()
    rows = {e["name"]: e for e in body["events"]}
    assert by_currency(rows["US Summit"]["expected_cost"]) == {"USD": 1_000_000} and by_currency(rows["UK Summit"]["expected_cost"]) == {"GBP": 500_000}
    assert by_currency(body["totals"]["expected_cost"]) == {"GBP": 500_000, "USD": 1_000_000}
    assert by_currency(body["totals"]["approved"]) == {"GBP": 300_000, "USD": 300_000}
    assert len(body["totals"]["expected_cost"]) == 2 and body["currencies"] == ["GBP", "USD"]


async def test_only_approved_counts_as_approved_waiting_is_pending_and_rejected_is_neither(api, db_session):
    head = await tokens(db_session)
    event = await an_event(db_session, "Summit")
    for status, amount in ((rules.APPROVED, 100), (rules.WAITING, 20), (rules.MORE_INFO, 5), (rules.REJECTED, 7000), (rules.WITHDRAWN, 9000)):
        ask(db_session, event, status, amount, "USD")
    ask(db_session, event, rules.APPROVED, None, "USD", kind="qualification")  # no amount: nothing to count
    await db_session.commit()
    row = next(e for e in (await api.get(URL, headers=head["admin"])).json()["events"] if e["name"] == "Summit")
    assert by_currency(row["approved"]) == {"USD": 100} and by_currency(row["pending"]) == {"USD": 25}


async def test_logistics_costs_are_summed_by_category_in_their_own_currency(api, db_session):
    head = await tokens(db_session)
    event = await an_event(db_session, "Summit", "GBP")
    other = await an_event(db_session, "Elsewhere")
    traveller = await make_user(db_session, role="ae")
    db_session.add_all([
        EventTravellerRecord(id=uuid.uuid4(), event_id=event.id, user_id=traveller, items={"flights": {"status": "done", "amount": "412.50", "currency": "USD"}, "hotel": {"status": "pending", "amount": "300", "currency": "GBP"}, "visa": {"status": "not_needed", "amount": "99", "currency": "GBP"}}),
        EventBoothItemRecord(id=uuid.uuid4(), event_id=event.id, group="Structure", name="Frame", status="to_buy", amount=Decimal("1128.00"), currency="GBP"),
        EventBoothItemRecord(id=uuid.uuid4(), event_id=event.id, group="Furniture", name="Table", status="have", amount=Decimal("100.10"), currency="GBP"),
        EventBoothItemRecord(id=uuid.uuid4(), event_id=event.id, group="Structure", name="Banner", status="covered_by_package", amount=Decimal("500"), currency="GBP"),
        EventBoothItemRecord(id=uuid.uuid4(), event_id=event.id, group="Organiser services", name="Electricity", status="to_buy", amount=Decimal("80"), currency=None),
        EventShipmentRecord(id=uuid.uuid4(), event_id=event.id, amount=Decimal("60"), currency="GBP"),
        EventShipmentRecord(id=uuid.uuid4(), event_id=event.id, amount=Decimal("15"), currency="USD"),
    ])
    stock = GoodiesInventoryRecord(id=uuid.uuid4(), item="Mug", location="sf_office", quantity=100, unit_amount=Decimal("2.50"), currency="USD")
    db_session.add(stock)
    await db_session.flush()
    db_session.add(EventGoodiesAllocRecord(id=uuid.uuid4(), event_id=event.id, item_id=stock.id, qty=40))
    await db_session.commit()
    body = (await api.get(URL, headers=head["marketing"])).json()
    row = next(e for e in body["events"] if e["name"] == "Summit")
    cats = {c["category"]: by_currency(c["amounts"]) for c in row["logistics"]}
    assert cats == {"travel": {"GBP": 30_000, "USD": 41_250}, "booth": {"GBP": 122_810}, "goodies": {"USD": 10_000}, "shipping": {"GBP": 6_000, "USD": 1_500}, "other": {"GBP": 8_000}}
    assert all(not c["amounts"] for c in next(e for e in body["events"] if e["name"] == "Elsewhere")["logistics"])
    assert by_currency(next(c for c in body["totals"]["logistics"] if c["category"] == "shipping")["amounts"]) == {"GBP": 6_000, "USD": 1_500}
    assert other.id


async def test_an_empty_event_shows_zeros_and_there_is_no_paid_figure(api, db_session):
    head = await tokens(db_session)
    await an_event(db_session, "Quiet")
    await db_session.commit()
    body = (await api.get(URL, headers=head["admin"])).json()
    row = next(e for e in body["events"] if e["name"] == "Quiet")
    assert row["expected_cost"] == [] and row["approved"] == [] and row["pending"] == [] and [c["category"] for c in row["logistics"]] == ["travel", "booth", "goodies", "shipping", "other"]
    assert body["totals"]["approved"] == []
    assert "paid" not in str(body).lower() and "payable" not in str(body).lower()
    empty = (await api.get(URL + "?year=1999", headers=head["admin"])).json()
    assert empty["events"] == [] and empty["totals"]["expected_cost"] == []


async def test_filters_by_year_and_status(api, db_session):
    head = await tokens(db_session)
    await an_event(db_session, "Old", year=2025, status="Done")
    await an_event(db_session, "New", year=2026, status="Confirmed")
    await db_session.commit()
    names = lambda r: [e["name"] for e in r.json()["events"] if e["name"] in ("Old", "New")]  # noqa: E731
    assert sorted(names(await api.get(URL, headers=head["admin"]))) == ["New", "Old"]
    assert names(await api.get(URL + "?year=2025", headers=head["admin"])) == ["Old"]
    assert names(await api.get(URL + "?status=Confirmed", headers=head["admin"])) == ["New"]
    assert (await api.get(URL + "?status=Nonsense", headers=head["admin"])).status_code == 422
    assert (await api.get(URL, headers=head["admin"])).json()["years"][:2] == [2026, 2025]


async def test_who_may_read_it(api, db_session):
    head = await tokens(db_session)
    for role, code in (("admin", 200), ("marketing", 200), ("finance", 200), ("ae", 403), ("sdr", 403)):
        assert (await api.get(URL, headers=head[role])).status_code == code, role
    assert (await api.get(URL)).status_code == 401
    assert (await api.post(URL, headers=head["admin"], json={})).status_code == 405


async def test_the_approval_settings_default_off_and_only_an_admin_saves_them(api, db_session):
    head = await tokens(db_session)
    cfg = (await api.get("/api/v2/events/config", headers=head["admin"])).json()
    assert cfg["approval_email_enabled"] is False and cfg["approval_email_cc"] == [] and cfg["approval_chain"] == {}
    assert (await api.put("/api/v2/events/config", headers=head["marketing"], json={"approval_email_enabled": True})).status_code == 403
    assert (await api.put("/api/v2/events/config", headers=head["finance"], json={"approval_mode": {"expense": "all"}})).status_code == 403
    assert (await load_settings(db_session)).event_sweeps in (None, {}) or not (await load_settings(db_session)).event_sweeps.get("approval_email_enabled")
    mate = await make_user(db_session, role="marketing")
    await db_session.commit()
    saved = await api.put("/api/v2/events/config", headers=head["admin"], json={"approval_mode": {"expense": "all"}, "approval_chain": {"expense": [{"user_id": str(mate)}, {"role": "admin"}]}, "approval_email_cc": [str(mate)]})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["approval_mode"] == {"expense": "all"} and body["approval_email_enabled"] is False and body["approval_email_cc"] == [str(mate)]
    assert body["approval_chain"]["expense"] == [{"user_id": str(mate), "role": None}, {"user_id": None, "role": "admin"}] or len(body["approval_chain"]["expense"]) == 2
    assert (await api.get("/api/v2/events/config", headers=head["marketing"])).json()["approval_mode"] == {"expense": "all"}
