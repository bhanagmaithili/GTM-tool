"""Spend lines on an event (Events E2): any currency, never converted, per-currency totals on the event and on the spend page."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import func, select, text

from gtm.modules.events import approvals as rules
from gtm.modules.events.models import EventApprovalRecord, EventRecord
from gtm.modules.events.spend_lines_models import EventSpendLineHistoryRecord, EventSpendLineRecord
from tests.gtm.factories import bearer, make_user, token_for

NOW = datetime(2026, 11, 16, 9, 0)


async def an_event(session, name="Summit", currency="USD") -> EventRecord:
    row = EventRecord(id=uuid.uuid4(), name=name, date_start=date(2026, 12, 1), edition_year=2026, currency=currency, status="Proposed")
    session.add(row)
    await session.flush()
    return row


async def heads(session):
    out = {}
    for role in ("admin", "marketing", "finance", "ae", "sdr"):
        out[role] = bearer(token_for(await make_user(session, role=role), role=role))
    await session.commit()
    return out


def url(event, tail=""):
    return f"/api/v2/events/{event.id}/spend-lines{tail}"


def line(**over):
    return {"description": "Booth frame", "amount": "1200.50", "currency": "USD", **over}


def totals(body):
    return {t["currency"]: t["amount_cents"] for t in body["totals"]}


async def test_a_usd_line_and_a_gbp_line_are_both_held_with_a_total_per_currency(api, db_session):
    head = await heads(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    assert (await api.post(url(event), json=line(), headers=head["marketing"])).status_code == 201
    body = (await api.post(url(event), json=line(description="Hotel", amount="800", currency="gbp", category="Hotel", vendor="Premier Inn", spent_on="2026-12-02"), headers=head["marketing"])).json()
    assert {(x["description"], x["currency"]) for x in body["lines"]} == {("Booth frame", "USD"), ("Hotel", "GBP")}
    assert totals(body) == {"GBP": 80_000, "USD": 120_050}  # kept apart, never converted
    await api.post(url(event), json=line(amount="10"), headers=head["marketing"])
    assert totals((await api.get(url(event), headers=head["ae"])).json()) == {"GBP": 80_000, "USD": 121_050}  # same currency adds, others do not
    assert "Booth" in (await api.get(url(event), headers=head["ae"])).json()["categories"]


async def test_any_three_letter_code_is_kept_and_other_shapes_are_refused(api, db_session):
    head = await heads(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    for code in ("AED", "chf", "XYZ"):
        assert (await api.post(url(event), json=line(currency=code), headers=head["admin"])).status_code == 201, code
    assert set(totals((await api.get(url(event), headers=head["admin"])).json())) == {"AED", "CHF", "XYZ"}
    for bad in ("US", "USDX", "12$", "U1D", ""):
        assert (await api.post(url(event), json=line(currency=bad), headers=head["admin"])).status_code == 422, bad
    for bad in ({"amount": "0"}, {"amount": "-5"}, {"amount": "abc"}, {"description": "  "}):
        assert (await api.post(url(event), json=line(**bad), headers=head["admin"])).status_code == 422, bad


async def test_only_people_who_edit_events_write_and_finance_cannot_even_read_the_lines(api, db_session):
    head = await heads(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    created = (await api.post(url(event), json=line(), headers=head["marketing"])).json()["lines"][0]["id"]
    for role in ("ae", "sdr", "finance"):
        assert (await api.post(url(event), json=line(), headers=head[role])).status_code == 403, role
        assert (await api.patch(url(event, f"/{created}"), json={"amount": "1"}, headers=head[role])).status_code == 403, role
        assert (await api.delete(url(event, f"/{created}"), headers=head[role])).status_code == 403, role
    assert (await api.get(url(event), headers=head["finance"])).status_code == 403  # Finance reads totals on the spend page only
    assert (await api.get(url(event), headers=head["ae"])).json()["can_edit"] is False
    assert (await api.get(url(event), headers=head["marketing"])).json()["can_edit"] is True
    assert await db_session.scalar(select(func.count()).select_from(EventSpendLineRecord)) == 1


async def test_change_and_remove_leave_a_history_row_each(api, db_session):
    head = await heads(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    first = (await api.post(url(event), json=line(vendor="Acme", category="Booth"), headers=head["marketing"])).json()["lines"][0]["id"]
    body = (await api.patch(url(event, f"/{first}"), json={"amount": "900", "currency": "GBP", "vendor": None}, headers=head["marketing"])).json()
    assert body["lines"][0]["currency"] == "GBP" and body["lines"][0]["vendor"] is None and body["lines"][0]["category"] == "Booth"
    assert totals(body) == {"GBP": 90_000}
    assert (await api.patch(url(event, f"/{first}"), json={"amount": None, "description": None}, headers=head["marketing"])).status_code == 200  # cannot be emptied
    after = (await api.delete(url(event, f"/{first}"), headers=head["marketing"])).json()
    assert after["lines"] == [] and after["totals"] == []
    assert [h["kind"] for h in after["history"]] == ["removed", "changed", "added"] or sorted(h["kind"] for h in after["history"]) == ["added", "changed", "removed"]
    assert all(h["by"] for h in after["history"]) and "GBP 900.00" in " ".join(h["text"] for h in after["history"])
    assert (await api.delete(url(event, f"/{first}"), headers=head["marketing"])).status_code == 404


async def test_a_line_may_point_only_at_this_events_approval_request(api, db_session):
    head = await heads(db_session)
    event, other = await an_event(db_session), await an_event(db_session, "Other")
    mine, theirs = uuid.uuid4(), uuid.uuid4()
    db_session.add_all([
        EventApprovalRecord(id=mine, event_id=event.id, kind="expense", status=rules.APPROVED, amount_cents=50_000, currency="GBP", description="Stand", created_at=NOW),
        EventApprovalRecord(id=theirs, event_id=other.id, kind="expense", status=rules.WAITING, amount_cents=1, currency="USD", created_at=NOW),
    ])
    await db_session.commit()
    assert (await api.post(url(event), json=line(approval_id=str(theirs)), headers=head["admin"])).status_code == 422
    assert (await api.post(url(event), json=line(approval_id=str(uuid.uuid4())), headers=head["admin"])).status_code == 422
    body = (await api.post(url(event), json=line(currency="GBP", approval_id=str(mine)), headers=head["admin"])).json()
    assert body["lines"][0]["approval_id"] == str(mine) and "approved" in body["lines"][0]["approval_label"] and [a["id"] for a in body["approvals"]] == [str(mine)]
    lid = body["lines"][0]["id"]
    assert (await api.patch(url(event, f"/{lid}"), json={"approval_id": str(theirs)}, headers=head["admin"])).status_code == 422
    assert (await api.patch(url(event, f"/{lid}"), json={"approval_id": None}, headers=head["admin"])).json()["lines"][0]["approval_id"] is None
    assert (await db_session.get(EventApprovalRecord, mine)).status == rules.APPROVED  # the request is never touched


async def test_another_events_line_cannot_be_changed_through_this_event(api, db_session):
    head = await heads(db_session)
    event, other = await an_event(db_session), await an_event(db_session, "Other")
    await db_session.commit()
    lid = (await api.post(url(other), json=line(), headers=head["admin"])).json()["lines"][0]["id"]
    assert (await api.patch(url(event, f"/{lid}"), json={"amount": "1"}, headers=head["admin"])).status_code == 404
    assert (await api.delete(url(event, f"/{lid}"), headers=head["admin"])).status_code == 404
    assert (await api.get(url(type("E", (), {"id": uuid.uuid4()})), headers=head["admin"])).status_code == 404


async def test_the_spend_page_reads_the_lines_per_currency_and_keeps_approved_apart(api, db_session):
    head = await heads(db_session)
    event, quiet = await an_event(db_session), await an_event(db_session, "Quiet", "GBP")
    db_session.add(EventApprovalRecord(id=uuid.uuid4(), event_id=event.id, kind="expense", status=rules.APPROVED, amount_cents=70_000, currency="USD", created_at=NOW))
    await db_session.commit()
    await api.post(url(event), json=line(amount="100"), headers=head["admin"])
    await api.post(url(event), json=line(amount="50", currency="GBP"), headers=head["admin"])
    await api.post(url(quiet), json=line(amount="25", currency="GBP"), headers=head["admin"])
    for role in ("finance", "marketing"):
        body = (await api.get("/api/v2/events/spend", headers=head[role])).json()
        rows = {e["name"]: e for e in body["events"]}
        assert {x["currency"]: x["amount_cents"] for x in rows["Summit"]["spend_lines"]} == {"GBP": 5_000, "USD": 10_000}
        assert {x["currency"]: x["amount_cents"] for x in rows["Summit"]["approved"]} == {"USD": 70_000}  # lines never become approved spend
        assert {x["currency"]: x["amount_cents"] for x in body["totals"]["spend_lines"]} == {"GBP": 7_500, "USD": 10_000}
        assert body["currencies"] == ["GBP", "USD"]
    assert quiet.id


async def test_the_tables_carry_a_workspace_and_the_removed_line_keeps_its_history(api, db_session):
    for table in ("event_spend_lines", "event_spend_line_history"):
        found = (await db_session.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"), {"t": table})).scalars().all()
        assert "workspace" in found, table
    head = await heads(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    lid = (await api.post(url(event), json=line(), headers=head["admin"])).json()["lines"][0]["id"]
    await api.delete(url(event, f"/{lid}"), headers=head["admin"])
    assert await db_session.scalar(select(func.count()).select_from(EventSpendLineHistoryRecord).where(EventSpendLineHistoryRecord.line_id == uuid.UUID(lid))) == 2
