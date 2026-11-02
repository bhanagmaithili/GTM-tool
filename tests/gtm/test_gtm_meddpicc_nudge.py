"""MEDDPICC that's fallen behind its deal: My day's row and the alert (owner's ask, 2026-11-02)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from gtm.modules.alerts.engine import due_alerts
from gtm.modules.deals.models import DealRecord
from gtm.modules.deals.vocabulary import MEDDPICC_FIELDS
from tests.gtm.factories import add_activity, bearer, make_account, make_deal, make_user, token_for


def ago(**delta) -> datetime:
    return datetime.now(UTC).replace(tzinfo=None) - timedelta(**delta)


async def _their_email(session, deal_id, **delta) -> None:
    await add_activity(session, deal_id=deal_id, type="email", source="gmail", email_from="dana@buyer.example", email_to="ada@beacon.li", created_at=ago(**delta))


async def _scene(session):
    ae, sdr = await make_user(session, role="ae", name="Ada"), await make_user(session, role="sdr", name="Sam")
    account = await make_account(session, name="Acme", domain="acme.example", assigned_to_id=ae)
    return ae, sdr, account


async def _mine(api, user, role="ae") -> list[dict]:
    response = await api.get("/api/v2/deal-cycle/mine", headers=bearer(token_for(user, role)))
    assert response.status_code == 200
    return response.json()["meddpicc"]


async def test_my_day_asks_the_ae_for_what_the_stage_needs_first_and_leaves_the_sdr_out_of_it(api, db_session):
    ae, sdr, account = await _scene(db_session)
    written = {"meddpicc": {"metrics": 2}, "meddpicc_details": {"metrics": {"notes": "A 40% cut in onboarding time", "updated_at": ago(days=10).isoformat()}}}
    deal = await make_deal(db_session, account, stage="qualified_lead", assigned_to_id=ae, sdr_id=sdr, stage_entered_at=ago(days=20), qualification=written)
    too_early = await make_deal(db_session, account, name="Early", stage="demo_scheduled", assigned_to_id=ae, stage_entered_at=ago(days=20))
    prospecting = await make_deal(db_session, account, name="Parked", stage="reprospect", assigned_to_id=ae, stage_entered_at=ago(days=20))
    closed = await make_deal(db_session, account, name="Won", stage="closed_won", assigned_to_id=ae, stage_entered_at=ago(days=20))
    for each in (deal, too_early, prospecting, closed):
        await _their_email(db_session, each, hours=2)

    rows = await _mine(api, ae)
    assert [row["deal_id"] for row in rows] == [str(deal)]
    assert rows[0]["happened"] == "Email from them" and rows[0]["looked_at"] is not None
    # Qualified lead asks for pain and competition; then what's not started; what's only unconfirmed comes last.
    assert rows[0]["gaps"][:2] == ["Identified Pain", "Competition"] and rows[0]["gaps"][-1] == "Metrics"
    assert await _mine(api, sdr, "sdr") == []


async def test_it_goes_when_someone_looks_and_comes_back_when_more_happens(api, db_session):
    ae, _, account = await _scene(db_session)
    deal_id = await make_deal(db_session, account, stage="demo_done", assigned_to_id=ae, stage_entered_at=ago(days=20))
    await _their_email(db_session, deal_id, hours=5)
    assert len(await _mine(api, ae)) == 1

    deal = await db_session.get(DealRecord, deal_id)
    deal.qualification = {"meddpicc": {"champion": 1}, "meddpicc_reviewed_at": ago(hours=1).isoformat() + "Z"}  # a level changed, or "Nothing new"
    await db_session.commit()
    assert await _mine(api, ae) == []

    await _their_email(db_session, deal_id, minutes=5)
    assert len(await _mine(api, ae)) == 1

    deal.qualification = {"meddpicc_details": {"champion": {"notes": "Dana is selling it internally", "updated_at": datetime.now(UTC).isoformat()}}}  # evidence written
    await db_session.commit()
    assert await _mine(api, ae) == []


async def test_a_stage_move_counts_and_a_finished_or_long_quiet_deal_doesnt(api, db_session):
    ae, _, account = await _scene(db_session)
    moved = await make_deal(db_session, account, name="Moved", stage="poc_agreed", assigned_to_id=ae, stage_entered_at=ago(hours=1))
    fresh = ago(days=1).isoformat()
    every_green = {"meddpicc": dict.fromkeys(MEDDPICC_FIELDS, 3), "meddpicc_details": {name: {"notes": "Confirmed", "updated_at": fresh} for name in MEDDPICC_FIELDS}}
    await make_deal(db_session, account, name="All green", stage="poc_agreed", assigned_to_id=ae, stage_entered_at=ago(hours=1), qualification=every_green)
    await make_deal(db_session, account, name="Long quiet", stage="poc_agreed", assigned_to_id=ae, stage_entered_at=ago(days=40))

    rows = await _mine(api, ae)
    assert [row["deal_id"] for row in rows] == [str(moved)]
    assert rows[0]["happened"] == "Moved to POC AGREED" and rows[0]["looked_at"] is None
    assert {"Metrics", "Champion", "Identified Pain", "Competition"} == set(rows[0]["gaps"][:4])


async def test_the_alert_starts_on_waits_a_day_and_says_it_once_a_week(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae, _, account = await _scene(db_session)
    due = await make_deal(db_session, account, name="Acme - Beacon", stage="demo_done", assigned_to_id=ae, stage_entered_at=ago(days=20))
    just_now = await make_deal(db_session, account, name="Just now", stage="demo_done", assigned_to_id=ae, stage_entered_at=ago(days=20))
    backlog = await make_deal(db_session, account, name="Backlog", stage="demo_done", assigned_to_id=ae, stage_entered_at=ago(days=20))
    await _their_email(db_session, due, hours=30)
    await _their_email(db_session, just_now, hours=2)
    await _their_email(db_session, backlog, days=10)

    alerts = [alert for alert in await due_alerts(db_session) if alert.kind == "meddpicc_behind"]
    assert [(alert.user_id, alert.payload) for alert in alerts] == [(ae, {"deal_id": str(due)})]
    alert = alerts[0]
    assert alert.title == "Update MEDDPICC on Acme - Beacon"
    assert alert.body.startswith("Email from them on ") and "hasn't been filled in yet. Still open: " in alert.body and alert.body.endswith("and 5 more.")
    # One key per deal per week, however many emails come in that week.
    await _their_email(db_session, due, hours=26)
    assert [a.dedup_key for a in await due_alerts(db_session) if a.kind == "meddpicc_behind"] == [alert.dedup_key]

    assert (await api.put("/api/v2/alerts/rules/meddpicc_behind", json={"enabled": False, "settings": {}}, headers=bearer(admin))).status_code == 200
    assert not [a for a in await due_alerts(db_session) if a.kind == "meddpicc_behind"]
