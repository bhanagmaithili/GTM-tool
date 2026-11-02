"""A person's status is worked out unless someone decided it, and the list's filters read what really happened."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, text

from app.models.contact import Contact
from app.services.disposition_effects import apply_call_disposition_effects
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.vocabulary import CALL_OUTCOMES
from gtm.modules.sequences import rules
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, make_account, make_deal, make_prospect, make_user, token_for


async def meeting(session, *, at: datetime, emails: list[str], status: str = "scheduled", internal: bool = False) -> None:
    now = utc_now_naive()
    await session.execute(
        text("INSERT INTO meetings (id, title, scheduled_at, status, meeting_type, is_internal, manually_linked, attendees, created_at, updated_at) "
             "VALUES (:id, 'Call', :at, :status, 'discovery', :internal, false, CAST(:attendees AS jsonb), :now, :now)"),
        {"id": uuid.uuid4(), "at": at, "status": status, "internal": internal, "now": now, "attendees": json.dumps([{"email": email, "contact_id": None} for email in emails])},
    )  # fmt: skip


async def listed(api, token: str, **params: Any) -> dict[str, str | None]:
    response = await api.get("/api/v2/prospects", params={"limit": 200, "origin": "all", "tz": "UTC", **params}, headers=bearer(token))
    assert response.status_code == 200, response.text
    return {item["first_name"] if "first_name" in item else item["name"].split()[0]: item["status"] for item in response.json()["items"]}


async def test_status_is_worked_out_in_order_and_a_persons_decision_comes_first(api, db_session):
    admin = await make_user(db_session, role="admin")
    token = token_for(admin)
    soon, ago = utc_now_naive() + timedelta(days=2), utc_now_naive() - timedelta(days=5)

    async def at(name: str, stage: str | None = None) -> uuid.UUID:
        account = await make_account(db_session, name=name, domain=f"{name.lower()}.com")
        if stage:
            await make_deal(db_session, account, name=name, stage=stage)
        return account

    await make_prospect(db_session, await at("Won", "closed_won"), first_name="Customer", email="customer@won.com", account_status="in_pipeline")
    await make_prospect(db_session, await at("Open", "demo_done"), first_name="Decided", email="decided@open.com", account_status="dnd")
    await make_prospect(db_session, await at("Marketing", "new_stage_18"), first_name="Lead", email="lead@marketing.com")
    await make_prospect(db_session, await at("Later", "reprospect"), first_name="Parked", email="parked@later.com", account_status="in_pipeline")
    booked_at = await at("Booked", "demo_scheduled")
    await make_prospect(db_session, booked_at, first_name="Booked", email="booked@booked.com")
    await make_prospect(db_session, booked_at, first_name="Colleague", email="colleague@booked.com")
    plain = await at("Plain")
    await make_prospect(db_session, plain, first_name="Held", email="held@plain.com", account_status="meeting_booked")
    await make_prospect(db_session, plain, first_name="Unlogged", email="unlogged@plain.com")
    await make_prospect(db_session, plain, first_name="Internal", email="internal@plain.com")
    await make_prospect(db_session, plain, first_name="Cold", email="cold@plain.com", account_status="cold")
    recent = await make_prospect(db_session, plain, first_name="Recent", email="recent@plain.com")
    old = await make_prospect(db_session, plain, first_name="Old", email="old@plain.com", account_status="in_progress")
    await add_activity(db_session, type="email", contact_id=recent, created_at=utc_now_naive() - timedelta(days=30))
    await add_activity(db_session, type="email", contact_id=old, created_at=utc_now_naive() - timedelta(days=120))
    await meeting(db_session, at=soon, emails=["BOOKED@booked.com"])
    await meeting(db_session, at=ago, emails=["held@plain.com"], status="completed")
    await meeting(db_session, at=ago, emails=["unlogged@plain.com"])
    await meeting(db_session, at=soon, emails=["internal@plain.com"], internal=True)
    await db_session.commit()

    statuses = await listed(api, token)
    assert statuses == {
        "Customer": "customer",
        "Decided": "dnd",
        "Lead": "in_pipeline",
        "Parked": None,
        "Booked": "meeting_booked",
        "Colleague": "in_pipeline",
        "Held": "meeting_done",
        "Unlogged": None,
        "Internal": None,
        "Cold": "cold",
        "Recent": "in_progress",
        "Old": None,
    }
    # The filter reads the same answer.
    assert set(await listed(api, token, status="in_pipeline")) == {"Lead", "Colleague"}
    assert set(await listed(api, token, status="unset")) == {"Parked", "Unlogged", "Internal", "Old"}
    assert set(await listed(api, token, status=["customer", "meeting_done"])) == {"Customer", "Held"}
    # And a person's own page.
    detail = await api.get(f"/api/v2/prospects/{recent}", headers=bearer(token))
    assert detail.json()["status"] == "in_progress"


async def test_reach_out_later_from_an_unanswered_call_is_not_a_decision_but_a_reason_keeps_it(api, db_session):
    admin = await make_user(db_session, role="admin")
    account = await make_account(db_session, name="Open", domain="open.com")
    await make_deal(db_session, account, name="Open", stage="demo_done")
    await make_prospect(db_session, account, first_name="Unanswered", email="a@open.com", account_status="reach_out_later", call_disposition="no_answer_busy_signal")
    await make_prospect(db_session, account, first_name="Reason", email="b@open.com", account_status="reach_out_later", call_disposition="no_answer_busy_signal", account_status_reason="Back from leave in March")
    await make_prospect(db_session, account, first_name="Callback", email="c@open.com", account_status="reach_out_later", call_disposition="call_back_later_rescheduled")
    await make_prospect(db_session, account, first_name="Uncalled", email="d@open.com", account_status="reach_out_later")
    await db_session.commit()

    assert await listed(api, token_for(admin)) == {"Unanswered": "in_pipeline", "Reason": "reach_out_later", "Callback": "reach_out_later", "Uncalled": "reach_out_later"}


async def test_working_the_status_out_leaves_what_stops_a_campaign_alone(db_session):
    account = await make_account(db_session, name="Open", domain="open.com")
    await make_deal(db_session, account, name="Open", stage="demo_done")
    on_deal = await make_prospect(db_session, account, first_name="Deal", email="deal@open.com")
    stored = await make_prospect(db_session, account, first_name="Stored", email="stored@open.com", account_status="meeting_booked")
    await db_session.commit()

    assert rules.contact_stop(await db_session.get(ProspectRecord, on_deal)) is None, "reading In Pipeline must not stop their campaign"
    assert rules.contact_stop(await db_session.get(ProspectRecord, stored)) == "meeting_booked", "what was logged still does"
    assert (await db_session.get(ProspectRecord, on_deal)).account_status is None


async def test_meetings_and_at_my_deals_read_what_really_happened(api, db_session):
    admin = await make_user(db_session, role="admin")
    token = token_for(admin)
    account = await make_account(db_session, name="Open", domain="open.com", account_status="in_pipeline")
    await make_deal(db_session, account, name="Open", stage="qualified_lead")
    tagged = await make_account(db_session, name="Tagged", domain="tagged.com", account_status="in_pipeline")
    await make_deal(db_session, tagged, name="Tagged", stage="reprospect")
    await make_prospect(db_session, account, first_name="Soon", email="soon@open.com")
    await make_prospect(db_session, tagged, first_name="Done", email="done@tagged.com")
    await make_prospect(db_session, tagged, first_name="Old", email="old@tagged.com", sequence_status="meeting_booked")
    await make_prospect(db_session, tagged, first_name="Past", email="past@tagged.com")
    await meeting(db_session, at=utc_now_naive() + timedelta(days=1), emails=["soon@open.com"])
    await meeting(db_session, at=utc_now_naive() - timedelta(days=1), emails=["done@tagged.com"], status="completed")
    await meeting(db_session, at=utc_now_naive() - timedelta(days=1), emails=["past@tagged.com"])
    await db_session.commit()

    assert set(await listed(api, token, meetings_booked=True)) == {"Soon", "Done"}
    assert set(await listed(api, token, open_deal=True)) == {"Soon"}
    summary = (await api.get("/api/v2/prospects/summary", params={"origin": "all", "tz": "UTC"}, headers=bearer(token))).json()
    assert summary["meetings_booked"] == 2


async def test_an_accounts_status_on_prospects_is_the_one_worked_out_on_accounts(api, db_session):
    token = token_for(await make_user(db_session, role="admin"))
    won = await make_account(db_session, name="Won", domain="won.com")
    stale = await make_account(db_session, name="Stale", domain="stale.com", account_status="meeting_booked")
    await make_deal(db_session, won, stage="closed_won")
    customer = await make_prospect(db_session, won, first_name="Cora", email="cora@won.com")
    await make_prospect(db_session, stale, first_name="Sam", email="sam@stale.com")
    await db_session.commit()

    assert set(await listed(api, token, account_status="customer")) == {"Cora"}
    assert not await listed(api, token, account_status="meeting_booked")
    items = (await api.get("/api/v2/prospects", params={"limit": 200, "origin": "all", "tz": "UTC", "account_status": "customer"}, headers=bearer(token))).json()["items"]
    assert items[0]["account"]["status"] == "customer"
    detail = (await api.get(f"/api/v2/prospects/{customer}", headers=bearer(token))).json()
    assert detail["account"]["status"] == "customer"


async def test_never_called_means_nobody_ever_and_a_new_sdr_has_their_own_filter(api, db_session):
    admin = await make_user(db_session, role="admin")
    token = token_for(admin)
    account = await make_account(db_session, name="Calls", domain="calls.com")
    handed_at = utc_now_naive() - timedelta(days=2)
    await make_prospect(db_session, account, first_name="Nobody", email="nobody@calls.com")
    earlier = await make_prospect(db_session, account, first_name="Earlier", email="earlier@calls.com", sdr_assigned_at=handed_at)
    current = await make_prospect(db_session, account, first_name="Current", email="current@calls.com", sdr_assigned_at=handed_at)
    await add_activity(db_session, type="call", contact_id=earlier, created_at=handed_at - timedelta(days=3))
    await add_activity(db_session, type="call", contact_id=current, created_at=utc_now_naive())
    await db_session.commit()

    assert set(await listed(api, token, calls="never")) == {"Nobody"}
    assert set(await listed(api, token, calls="not_since_sdr")) == {"Earlier"}
    summary = (await api.get("/api/v2/prospects/summary", params={"origin": "all", "tz": "UTC"}, headers=bearer(token))).json()
    assert summary["never_called"] == 1


def test_an_unanswered_call_or_a_wrong_number_sets_no_status():
    flags = {option.value: option.flags for option in CALL_OUTCOMES}
    for outcome in ("no_answer_busy_signal", "invalid_number_wrong_number"):
        assert not [flag for flag in flags[outcome] if flag.startswith("status_")], outcome
    assert flags["do_not_contact_dnc"]["status_dnd"] and flags["call_back_later_rescheduled"]["status_reach_out_later"]


async def test_a_wrong_number_marks_the_phone_not_the_person_and_a_new_number_clears_it(api, db_session):
    rep = await make_user(db_session, role="sdr")
    token = token_for(rep, "sdr")
    account = await make_account(db_session, name="Phones", domain="phones.com")
    wrong = await make_prospect(db_session, account, first_name="Wrong", email="wrong@phones.com", phone="+1 202 555 0100", sdr_id=rep)
    await make_prospect(db_session, account, first_name="Fine", email="fine@phones.com", phone="+1 202 555 0101", sdr_id=rep)
    await make_prospect(db_session, account, first_name="None", email="none@phones.com", sdr_id=rep)
    await db_session.commit()

    await apply_call_disposition_effects(db_session, await db_session.get(Contact, wrong), disposition="invalid_number_wrong_number", refresh_tasks=False)
    await db_session.commit()

    row = (await db_session.execute(select(ProspectRecord.phone_status, ProspectRecord.account_status, ProspectRecord.do_not_contact).where(ProspectRecord.id == wrong))).one()
    assert row.phone_status == "invalid" and row.account_status is None and not row.do_not_contact
    assert set(await listed(api, token, phone="has")) == {"Fine"}
    assert set(await listed(api, token, phone="missing")) == {"Wrong", "None"}

    version = (await api.get(f"/api/v2/prospects/{wrong}", headers=bearer(token))).json()["version"]
    fixed = await api.patch(f"/api/v2/prospects/{wrong}", json={"version": version, "phone": "+1 202 555 0199"}, headers=bearer(token))
    assert fixed.status_code == 200, fixed.text
    assert fixed.json()["phone_status"] == "unknown"
    assert set(await listed(api, token, phone="has")) == {"Fine", "Wrong"}


async def test_a_title_fills_an_empty_role_but_never_replaces_one(api, db_session):
    rep = await make_user(db_session, role="sdr")
    token = token_for(rep, "sdr")
    account = await make_account(db_session, name="Roles", domain="roles.com")
    empty = await make_prospect(db_session, account, first_name="Empty", email="empty@roles.com", sdr_id=rep)
    set_by_hand = await make_prospect(db_session, account, first_name="Set", email="set@roles.com", sdr_id=rep, buying_role="champion")
    await db_session.commit()

    filled = await api.patch(f"/api/v2/prospects/{empty}", json={"version": 1, "title": "Chief Financial Officer"}, headers=bearer(token))
    assert filled.status_code == 200, filled.text
    assert filled.json()["buying_role"] and filled.json()["provenance"]["buying_role"]["source"] == "title_rule"

    kept = await api.patch(f"/api/v2/prospects/{set_by_hand}", json={"version": 1, "title": "Chief Financial Officer"}, headers=bearer(token))
    assert kept.json()["buying_role"] == "champion"
