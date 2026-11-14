"""Partnerships batch 2 (A5, A6): a partner account's status, what it stops, its people and activity, and the bulk change."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.outreach import fit_hold
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_prospect, make_user, token_for

pytestmark = pytest.mark.asyncio

NOW = utc_now_naive()


async def _partner(session, name: str, owner, **fields) -> uuid.UUID:
    company = await make_account(session, name=name, domain=f"{name.lower().replace(' ', '')}.example")
    await insert_row(session, "company_workspace", id=uuid.uuid4(), company_id=company, workspace="partner", ae_id=owner, created_at=NOW, updated_at=NOW, **fields)
    return company


async def _team(session):
    shahruk, anandraj = await make_user(session, role="ae", name="Shahruk"), await make_user(session, role="ae", name="Anandraj")
    for who in (shahruk, anandraj):
        await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": who})
    return shahruk, anandraj


def _headers(user) -> dict:
    return {**bearer(token_for(user, "ae")), workspace.HEADER: "partner"}


async def test_not_a_fit_and_do_not_contact_need_a_reason_and_leave_the_working_list_but_can_be_asked_for(api, db_session):
    shahruk, _ = await _team(db_session)
    active, fit = await _partner(db_session, "Devsinc", shahruk), await _partner(db_session, "Mako", shahruk)
    await db_session.commit()
    headers = _headers(shahruk)

    refused = await api.patch(f"/api/v2/partner-accounts/{fit}", headers=headers, json={"status": "not_a_fit"})
    assert refused.status_code == 422 and "why" in refused.json()["detail"].lower()
    assert (await api.patch(f"/api/v2/partner-accounts/{fit}", headers=headers, json={"status": "bogus", "status_reason": "whatever it is"})).status_code == 422
    done = await api.patch(f"/api/v2/partner-accounts/{fit}", headers=headers, json={"status": "not_a_fit", "status_reason": "Delivers no implementation work"})
    assert (done.status_code, done.json()["status"], done.json()["status_reason"]) == (200, "not_a_fit", "Delivers no implementation work")

    names = lambda body: sorted(row["name"] for row in body["items"])  # noqa: E731
    assert names((await api.get("/api/v2/partner-accounts", headers=headers)).json()) == ["Devsinc"]  # the working list leaves it out
    assert names((await api.get("/api/v2/partner-accounts", params={"status": "not_a_fit"}, headers=headers)).json()) == ["Mako"]
    assert names((await api.get("/api/v2/partner-accounts", params={"status": ["active", "not_a_fit"]}, headers=headers)).json()) == ["Devsinc", "Mako"]
    back = await api.patch(f"/api/v2/partner-accounts/{fit}", headers=headers, json={"status": "active"})
    assert (back.json()["status"], back.json()["status_reason"]) == (None, None) and (await api.get(f"/api/v2/partner-accounts/{active}", headers=headers)).status_code == 200


async def test_a_partner_campaign_to_someone_at_a_stopped_account_is_held_but_a_sales_campaign_never_is(db_session):
    from tests.gtm.test_gtm_outreach import enrolled, person, rep_actor, sequence_with, connect_step

    rep = await rep_actor(db_session)
    sequence = await sequence_with(db_session, rep, [connect_step()], name="Partner campaign")
    company = await _partner(db_session, "Devsinc", rep.user_id)
    contact = await person(db_session, rep, company, "Dana")
    enrollment = await enrolled(db_session, rep, sequence, contact)
    assert await fit_hold.note_of(db_session, enrollment.id) is None

    enrollment.workspace = "partner"
    await db_session.execute(text("UPDATE company_workspace SET status = 'dnd', status_reason = 'Asked us to stop' WHERE company_id = :c"), {"c": company})
    await db_session.flush()
    held = await fit_hold.note_of(db_session, enrollment.id)
    assert held is not None and "Do not contact in Partnerships" in held and held.startswith("Not sent: ")

    enrollment.workspace = "sales"  # the same status on a Sales campaign changes nothing: it's a partner-only rule
    await db_session.flush()
    assert await fit_hold.note_of(db_session, enrollment.id) is None
    enrollment.workspace = "partner"
    await db_session.execute(text("UPDATE company_workspace SET status = NULL WHERE company_id = :c"), {"c": company})
    await db_session.flush()
    assert await fit_hold.note_of(db_session, enrollment.id) is None  # active again: it can go


async def test_a_stopped_account_is_off_the_partner_owners_my_day_follow_ups(api, db_session):
    shahruk, _ = await _team(db_session)
    live, stopped = await _partner(db_session, "Devsinc", shahruk), await _partner(db_session, "Mako", shahruk, status="not_a_fit")
    due = NOW.replace(hour=12)
    await make_prospect(db_session, live, first_name="Priya", next_followup_at=due)
    await make_prospect(db_session, stopped, first_name="Omar", next_followup_at=due)
    await db_session.commit()

    body = (await api.get("/api/v2/my-day", headers=_headers(shahruk))).json()

    assert [row["prospect"]["name"] for row in body["followups"]] == ["Priya Lee"]


async def test_the_record_lists_its_people_and_the_latest_touches_with_them(api, db_session):
    shahruk, _ = await _team(db_session)
    company = await _partner(db_session, "Devsinc", shahruk)
    priya = await make_prospect(db_session, company, first_name="Priya", title="Head of SAP practice")
    await insert_row(db_session, "activities", id=uuid.uuid4(), type="linkedin", medium="linkedin", source="campaign", content="Sent a LinkedIn connection request " + "x" * 400, created_at=NOW - timedelta(days=1), created_by_id=shahruk, contact_id=priya)
    await insert_row(db_session, "activities", id=uuid.uuid4(), type="email", medium="email", source="campaign", content="Intro email", created_at=NOW - timedelta(days=2), created_by_id=shahruk, contact_id=priya)
    await db_session.commit()
    headers = _headers(shahruk)

    people = (await api.get(f"/api/v2/partner-accounts/{company}/people", headers=headers)).json()
    touches = (await api.get(f"/api/v2/partner-accounts/{company}/activity", headers=headers)).json()

    assert [(row["name"], row["title"]) for row in people] == [("Priya Lee", "Head of SAP practice")]
    assert {"linkedin_url", "email", "email_sendable", "phone", "do_not_contact"} <= people[0].keys()
    assert [row["kind"] for row in touches] == ["linkedin", "email"] and len(touches[0]["summary"]) <= 241 and touches[0]["person"] == "Priya Lee"
    other = await make_user(db_session, role="ae", name="Sales")
    await db_session.commit()
    assert (await api.get(f"/api/v2/partner-accounts/{company}/people", headers={**bearer(token_for(other, "ae")), workspace.HEADER: "partner"})).status_code == 403


async def test_bulk_owner_and_status_changes_go_through_and_one_that_cant_is_named(api, db_session):
    shahruk, anandraj = await _team(db_session)
    sales_rep = await make_user(db_session, role="ae", name="Sales Rep")
    one, two, stranger = await _partner(db_session, "Devsinc", shahruk), await _partner(db_session, "Mako", shahruk), await make_account(db_session, name="Acme", domain="acme.example")
    await db_session.commit()
    headers = _headers(shahruk)

    bad_owner = await api.post("/api/v2/partner-accounts/bulk", headers=headers, json={"company_ids": [str(one)], "ae_id": str(sales_rep)})
    assert (bad_owner.json()["changed"], len(bad_owner.json()["failed"])) == (0, 1)  # a sales rep can't own a partner account
    done = await api.post("/api/v2/partner-accounts/bulk", headers=headers, json={"company_ids": [str(one), str(two), str(stranger)], "ae_id": str(anandraj)})
    assert (done.json()["changed"], len(done.json()["failed"])) == (2, 1)  # the company with no partner row is named, the rest go through
    owners = {row["name"]: row["ae"]["name"] for row in (await api.get("/api/v2/partner-accounts", headers=headers)).json()["items"]}
    assert owners == {"Devsinc": "Anandraj", "Mako": "Anandraj"}
    stopped = await api.post("/api/v2/partner-accounts/bulk", headers=headers, json={"company_ids": [str(one), str(two)], "status": "dnd", "status_reason": "Asked us to stop"})
    assert stopped.json()["changed"] == 2 and (await api.get("/api/v2/partner-accounts", headers=headers)).json()["items"] == []


async def test_the_partner_people_card_carries_the_linkedin_link_and_contact_details(api, db_session):
    shahruk, _ = await _team(db_session)
    company = await _partner(db_session, "Devsinc", shahruk)
    await make_prospect(db_session, company, first_name="Priya", linkedin_url="https://www.linkedin.com/in/priya", email="priya@devsinc.example", phone="+15550100", email_grade="A")
    await make_prospect(db_session, company, first_name="Omar", do_not_contact=True, email="omar@devsinc.example")
    await db_session.commit()

    people = {row["name"]: row for row in (await api.get(f"/api/v2/partner-accounts/{company}/people", headers=_headers(shahruk))).json()}

    assert people["Priya Lee"]["linkedin_url"] == "https://www.linkedin.com/in/priya" and people["Priya Lee"]["email"] == "priya@devsinc.example" and people["Priya Lee"]["phone"] == "+15550100"
    assert people["Priya Lee"]["email_sendable"] is True and people["Priya Lee"]["do_not_contact"] is False
    assert people["Omar Lee"]["do_not_contact"] is True and people["Omar Lee"]["email_sendable"] is False
