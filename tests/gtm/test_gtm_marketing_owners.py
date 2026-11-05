"""Who works Marketing Inbound's accounts (main's rules, October 2026).

Assigning from Marketing Inbound writes a shared account's marketing pair and moves only its marketing prospects;
the marketing role edits marketing records and nothing else; the report and the pickup rule follow the marketing
pair and only the marketing prospects.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks
from sqlalchemy import text

from gtm.modules.accounts import service as accounts
from gtm.modules.intake import pickup
from gtm.modules.intake.hours import Schedule
from gtm.platform.auth import Actor
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, link_stakeholder, make_account, make_deal, make_prospect, make_user, token_for

NOW = utc_now_naive()


def _ist(day: int, hour: int, minute: int = 0, month: int = 10) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=ZoneInfo("Asia/Kolkata")).astimezone(UTC).replace(tzinfo=None)


async def _sdr_owners(db_session, account_id: uuid.UUID) -> dict[uuid.UUID, uuid.UUID | None]:
    rows = await db_session.execute(text("SELECT id, sdr_id FROM contacts WHERE company_id = :a"), {"a": account_id})
    return {row.id: row.sdr_id for row in rows}


async def test_assigning_from_marketing_inbound_writes_the_marketing_pair_and_moves_only_marketing_prospects(api, db_session):
    # The rebuilt screens assign through the classic endpoints, with origin=marketing from Marketing Inbound.
    from app.api.v1.endpoints.assignments import AssignRequest, BulkAssignRequest, assign_company, bulk_assign_companies
    from app.models.user import User

    admin_id = await make_user(db_session, role="admin")
    sourcing_sdr, old, new, third = [await make_user(db_session, role="sdr", name=name) for name in ("Sourcing SDR", "Old SDR", "New SDR", "Third SDR")]
    m_ae = await make_user(db_session, role="ae", name="Marketing AE")
    shared = await make_account(db_session, name="Shared Co", sdr_id=sourcing_sdr, marketing_shared_at=NOW, marketing_sdr_id=old)
    sourcing = await make_prospect(db_session, shared, sdr_id=sourcing_sdr)
    follows = await make_prospect(db_session, shared, lead_origin="marketing", sdr_id=old)
    unowned = await make_prospect(db_session, shared, lead_origin="marketing")
    kept = await make_prospect(db_session, shared, lead_origin="marketing", sdr_id=third)
    actor = await db_session.get(User, admin_id)

    await assign_company(company_id=shared, body=AssignRequest(user_id=new, role="sdr"), session=db_session, actor=actor,
                         background_tasks=BackgroundTasks(), origin="marketing")  # fmt: skip
    await bulk_assign_companies(body=BulkAssignRequest(ids=[shared], user_id=m_ae, role="ae"), session=db_session, actor=actor,
                                background_tasks=BackgroundTasks(), origin="marketing")  # fmt: skip

    token = token_for(admin_id, "admin")
    record = (await api.get(f"/api/v2/accounts/{shared}", headers=bearer(token))).json()
    assert (record["owner"], record["sdr"]["name"]) == (None, "Sourcing SDR")
    assert (record["marketing_owner"]["name"], record["marketing_sdr"]["name"]) == ("Marketing AE", "New SDR")
    [row] = (await api.get("/api/v2/accounts", params={"origin": "marketing"}, headers=bearer(token))).json()["items"]
    assert (row["owner"]["name"], row["sdr"]["name"]) == ("Marketing AE", "New SDR")
    # Every marketing prospect follows, a third rep's too (Rakesh, 4 Nov: the account's owners are always theirs); the sourcing prospect keeps the sales SDR.
    assert await _sdr_owners(db_session, shared) == {sourcing: sourcing_sdr, follows: new, unowned: new, kept: new}
    # The no-touch reminder clock follows the marketing pair.
    queued = await db_session.execute(text("SELECT user_id, role FROM marketing_assignment_reminders WHERE company_id = :a ORDER BY role"), {"a": shared})
    assert [(r.user_id, r.role) for r in queued] == [(m_ae, "ae"), (new, "sdr")]

    # Assigning from Accounts writes the sourcing pair, and its cascade leaves the marketing prospects alone.
    await assign_company(company_id=shared, body=AssignRequest(user_id=third, role="sdr"), session=db_session, actor=actor,
                         background_tasks=BackgroundTasks(), origin=None)  # fmt: skip
    assert await _sdr_owners(db_session, shared) == {sourcing: third, follows: new, unowned: new, kept: new}
    db_session.expire_all()
    record = (await api.get(f"/api/v2/accounts/{shared}", headers=bearer(token))).json()
    assert (record["sdr"]["name"], record["marketing_sdr"]["name"]) == ("Third SDR", "New SDR")


async def test_the_marketing_role_edits_marketing_records_and_nothing_else(api, db_session):
    marketer_id = await make_user(db_session, role="marketing")
    marketer = token_for(marketer_id, "marketing")
    m_sdr = await make_user(db_session, role="sdr")
    inbound = await make_account(db_session, name="Inbound Co", lead_origin="marketing")
    shared = await make_account(db_session, name="Shared Co", marketing_shared_at=NOW)
    regular = await make_account(db_session, name="Sales Co")
    staffed = await make_account(db_session, name="Staffed Co", marketing_shared_at=NOW, marketing_sdr_id=m_sdr)
    lead = await make_prospect(db_session, shared, lead_origin="marketing")
    sourcing = await make_prospect(db_session, shared)

    async def edit(kind: str, record_id: uuid.UUID, token: str) -> int:
        field = {"industry": "Payroll"} if kind == "accounts" else {"title": "VP Finance"}
        return (await api.patch(f"/api/v2/{kind}/{record_id}", json={"version": 1, **field}, headers=bearer(token))).status_code

    assert [await edit("accounts", record, marketer) for record in (inbound, shared, regular)] == [200, 200, 403]
    assert [await edit("prospects", record, marketer) for record in (lead, sourcing)] == [200, 403]
    # A shared account's marketing SDR works it too; another SDR doesn't, and has no marketing rights.
    stranger = token_for(await make_user(db_session, role="sdr"), "sdr")
    assert [await edit("accounts", staffed, stranger), await edit("accounts", staffed, token_for(m_sdr, "sdr"))] == [403, 200]
    assert await edit("prospects", await make_prospect(db_session, inbound, lead_origin="marketing"), stranger) == 403

    actor = Actor(user_id=marketer_id, email="m@beacon.test", name="Marketer", role="marketing")
    assert await accounts.editable_ids(db_session, actor, [regular, inbound, shared]) == [inbound, shared]


async def _milestone(db_session, account, deal, key, at):
    await insert_row(db_session, "company_stage_milestones", company_id=account, deal_id=deal, milestone_key=key, first_reached_at=at, created_at=at, updated_at=at)


async def test_the_report_counts_a_shared_account_with_its_marketing_pair_and_marketing_people(api, db_session):
    m_sdr = await make_user(db_session, role="sdr", name="Marketing SDR")
    sourcing_sdr = await make_user(db_session, role="sdr", name="Sourcing SDR")
    shared = await make_account(db_session, name="Shared Co", sdr_id=sourcing_sdr, marketing_shared_at=NOW - timedelta(days=2),
                                marketing_added_at=NOW - timedelta(days=2), marketing_sdr_id=m_sdr, marketing_channel="google_ads")  # fmt: skip
    regular = await make_account(db_session, name="Sales Co", sdr_id=sourcing_sdr)
    sourcing = await make_prospect(db_session, shared, sdr_id=sourcing_sdr)
    lead = await make_prospect(db_session, shared, lead_origin="marketing", sdr_id=m_sdr)
    # The sourcing SDR calling their own prospect isn't marketing's lead being picked up.
    await add_activity(db_session, type="call", contact_id=sourcing, created_by_id=sourcing_sdr, created_at=NOW - timedelta(days=1))
    token = token_for(m_sdr, "sdr")

    async def leads(**params):
        return (await api.get("/api/v2/marketing/accounts", params={"days": 30, **params}, headers=bearer(token))).json()

    body = (await api.get("/api/v2/marketing/summary", params={"days": 30}, headers=bearer(token))).json()
    assert {step["key"]: step["count"] for step in body["funnel"]} == {"added": 1, "assigned": 1, "touched": 0, "demo_scheduled": 0, "demo_done": 0, "closed_won": 0}
    [row] = await leads()
    assert (row["name"], row["sdr"]["name"], row["shared"], row["first_touch_at"]) == ("Shared Co", "Marketing SDR", True, None)
    await add_activity(db_session, type="call", contact_id=lead, created_by_id=m_sdr, created_at=NOW - timedelta(hours=12))
    assert [r["name"] for r in await leads(reached="touched")] == ["Shared Co"]

    # Overall Performance: a shared account's deal counts only when it's tied to a marketing prospect.
    sourcing_deal = await make_deal(db_session, shared, name="Sourcing deal")
    await link_stakeholder(db_session, sourcing_deal, sourcing)
    other_shared = await make_account(db_session, name="Other Shared Co", marketing_shared_at=NOW)
    marketing_deal = await make_deal(db_session, other_shared, name="Marketing deal")
    await link_stakeholder(db_session, marketing_deal, await make_prospect(db_session, other_shared, lead_origin="marketing"))
    flagged = await make_deal(db_session, regular, name="Flagged deal", is_marketing_lead=True)
    other_regular = await make_account(db_session, name="Other Sales Co")
    plain = await make_deal(db_session, other_regular, name="Plain deal")
    # One milestone per account and stage (the first deal to reach it), as Sales Analytics keeps them.
    for account, deal in ((shared, sourcing_deal), (other_shared, marketing_deal), (regular, flagged), (other_regular, plain)):
        await _milestone(db_session, account, deal, "demo_done", NOW - timedelta(days=1))
    deals = (await api.get("/api/v2/marketing/deals", params={"milestone": "demo_done"}, headers=bearer(token))).json()
    assert sorted(d["name"] for d in deals) == ["Flagged deal", "Marketing deal"]


async def test_the_funnel_credits_a_shared_account_only_with_marketings_deals_since_the_lead_came_in(api, db_session):
    m_sdr = await make_user(db_session, role="sdr", name="Marketing SDR")
    added = NOW - timedelta(days=2)
    # Sales demoed this account two months ago; marketing's lead only came in this week.
    sold = await make_account(db_session, name="Sold Co", marketing_shared_at=added, marketing_added_at=added)
    await _milestone(db_session, sold, await make_deal(db_session, sold, name="Sourcing deal"), "demo_done", NOW - timedelta(days=60))
    # The new marketing prospect joined an old deal: the stages it reached before still aren't marketing's.
    joined = await make_account(db_session, name="Joined Co", marketing_shared_at=added, marketing_added_at=added)
    old = await make_deal(db_session, joined, name="Old deal")
    await link_stakeholder(db_session, old, await make_prospect(db_session, joined, lead_origin="marketing"))
    await _milestone(db_session, joined, old, "demo_scheduled", NOW - timedelta(days=40))
    # The sourcing team's own deal moving on since then is still theirs.
    busy = await make_account(db_session, name="Busy Co", marketing_shared_at=added, marketing_added_at=added)
    await _milestone(db_session, busy, await make_deal(db_session, busy, name="Their deal"), "demo_scheduled", NOW - timedelta(days=1))
    # Marketing's own deal on a shared account, won since the lead came in, counts all the way.
    won = await make_account(db_session, name="Won Co", marketing_shared_at=added, marketing_added_at=added)
    theirs = await make_deal(db_session, won, name="Marketing deal")
    await link_stakeholder(db_session, theirs, await make_prospect(db_session, won, lead_origin="marketing"))
    await _milestone(db_session, won, theirs, "closed_won", NOW - timedelta(days=1))
    # A marketing account's stages all count, even one backfilled with a date before the account was added.
    inbound = await make_account(db_session, name="Inbound Co", lead_origin="marketing", marketing_added_at=added)
    await _milestone(db_session, inbound, await make_deal(db_session, inbound, name="Inbound deal"), "demo_scheduled", added - timedelta(days=3))

    body = (await api.get("/api/v2/marketing/summary", params={"days": 30}, headers=bearer(token_for(m_sdr, "sdr")))).json()
    steps = {step["key"]: step["count"] for step in body["funnel"]}
    assert (steps["added"], steps["demo_scheduled"], steps["demo_done"], steps["closed_won"]) == (5, 2, 1, 1)


async def test_the_pickup_rule_follows_a_shared_accounts_marketing_pair_and_people(db_session):
    rule = pickup.Rules(pickup_hours=4, escalate_hours=1, approver_ids=(), default=Schedule())
    rep = await make_user(db_session, role="sdr", name="Priya", email="priya@beacon.test")
    sourcing_sdr = await make_user(db_session, role="sdr")
    assigned, late = _ist(30, 16), _ist(2, 11, 30, month=11)  # Friday 16:00; Monday 11:30 is past the 4 working hours
    shared = await make_account(db_session, name="Shared Co", sdr_id=sourcing_sdr, marketing_shared_at=assigned, marketing_sdr_id=rep)
    sourcing = await make_prospect(db_session, shared)
    lead = await make_prospect(db_session, shared, lead_origin="marketing")
    regular = await make_account(db_session, name="Sales Co", sdr_id=rep)
    for account in (shared, regular):
        await insert_row(db_session, "marketing_assignment_reminders", company_id=account, user_id=rep, role="sdr", assigned_at=assigned,
                         remind_at=assigned + timedelta(hours=24), status="pending", created_at=assigned)  # fmt: skip

    async def verdicts() -> list[tuple[str, str | None, str | None]]:
        return sorted((action.kind, action.reason, action.account) for action in await pickup.plan(db_session, rule, late))

    # Calling the sourcing team's prospect isn't the pickup; a regular account was never marketing's.
    await add_activity(db_session, contact_id=sourcing, type="call", created_by_id=rep, created_at=assigned + timedelta(hours=1))
    assert await verdicts() == [("cancel", "not_marketing", None), ("remind_rep", None, "Shared Co")]
    await add_activity(db_session, contact_id=lead, type="call", created_by_id=rep, created_at=assigned + timedelta(hours=2))
    assert await verdicts() == [("cancel", "not_marketing", None), ("cancel", "picked_up", None)]
    # Handing the marketing SDR slot to someone else stops the rep's clock, whatever the sourcing SDR does.
    await db_session.execute(text("UPDATE companies SET marketing_sdr_id = :s, sdr_id = :r WHERE id = :a"), {"s": sourcing_sdr, "r": rep, "a": shared})
    db_session.expire_all()
    assert await verdicts() == [("cancel", "not_marketing", None), ("cancel", "reassigned", None)]


async def test_the_marketing_role_never_sets_a_shared_accounts_sourcing_pair(api, db_session):
    from fastapi import HTTPException

    from app.api.v1.endpoints.assignments import AssignRequest, BulkAssignRequest, assign_company, bulk_assign_companies
    from app.api.v1.endpoints.companies import patch_company
    from app.models.company import CompanyUpdate
    from app.models.user import User

    marketer_id = await make_user(db_session, role="marketing")
    sourcing_sdr, m_sdr = [await make_user(db_session, role="sdr", name=name) for name in ("Sourcing SDR", "Marketing SDR")]
    # An AE, as the bulk below makes them the marketing AE, and an SDR can only be an SDR (spec 45.5).
    other = await make_user(db_session, role="ae", name="Other AE")
    shared = await make_account(db_session, name="Shared Co", sdr_id=sourcing_sdr, marketing_shared_at=NOW)
    sourcing = await make_prospect(db_session, shared, sdr_id=sourcing_sdr)
    lead = await make_prospect(db_session, shared, lead_origin="marketing")
    # An account the marketer happens to own is still Accounts' to assign.
    owned = await make_account(db_session, name="Owned Co", assigned_to_id=marketer_id)
    actor = await db_session.get(User, marketer_id)

    async def status_of(call) -> int:
        try:
            await call
        except HTTPException as exc:
            return exc.status_code
        return 200

    # Without origin=marketing the endpoint writes the sourcing pair: refused, and nobody moves.
    no_origin = assign_company(company_id=shared, body=AssignRequest(user_id=other, role="sdr"), session=db_session, actor=actor,
                               background_tasks=BackgroundTasks(), origin=None)  # fmt: skip
    assert await status_of(no_origin) == 403
    assert await status_of(patch_company(shared, CompanyUpdate(sdr_id=other), db_session, actor)) == 403
    assert await _sdr_owners(db_session, shared) == {sourcing: sourcing_sdr, lead: None}
    # From Marketing Inbound it sets the marketing pair, and only the marketing lead follows.
    await assign_company(company_id=shared, body=AssignRequest(user_id=m_sdr, role="sdr"), session=db_session, actor=actor,
                         background_tasks=BackgroundTasks(), origin="marketing")  # fmt: skip
    assert await _sdr_owners(db_session, shared) == {sourcing: sourcing_sdr, lead: m_sdr}
    bulk = await bulk_assign_companies(body=BulkAssignRequest(ids=[shared, owned], user_id=other, role="ae"), session=db_session, actor=actor,
                                       background_tasks=BackgroundTasks(), origin="marketing")  # fmt: skip
    assert (bulk["updated"], bulk["skipped"]) == (1, 1)
    pair = (await db_session.execute(text("SELECT assigned_to_id, sdr_id, marketing_ae_id, marketing_sdr_id FROM companies WHERE id = :a"), {"a": shared})).one()
    assert tuple(pair) == (None, sourcing_sdr, other, m_sdr)
    assert await db_session.scalar(text("SELECT assigned_to_id FROM companies WHERE id = :a"), {"a": owned}) == marketer_id


async def test_a_shared_leads_first_touch_counts_only_marketing_deals(api, db_session):
    m_sdr = await make_user(db_session, role="sdr", name="Marketing SDR")
    sourcing_ae = await make_user(db_session, role="ae", name="Sourcing AE")
    shared = await make_account(db_session, name="Shared Co", assigned_to_id=sourcing_ae, marketing_shared_at=NOW - timedelta(days=3),
                                marketing_added_at=NOW - timedelta(days=3), marketing_sdr_id=m_sdr)  # fmt: skip
    sourcing_deal = await make_deal(db_session, shared, name="Sourcing deal")
    await link_stakeholder(db_session, sourcing_deal, await make_prospect(db_session, shared))
    marketing_deal = await make_deal(db_session, shared, name="Marketing deal")
    await link_stakeholder(db_session, marketing_deal, await make_prospect(db_session, shared, lead_origin="marketing"))
    token = token_for(m_sdr, "sdr")

    async def first_touch() -> str | None:
        [row] = (await api.get("/api/v2/marketing/accounts", params={"days": 30}, headers=bearer(token))).json()
        return row["first_touch_at"]

    # The sourcing AE working the sourcing deal isn't marketing's lead being picked up.
    await add_activity(db_session, type="call", deal_id=sourcing_deal, created_by_id=sourcing_ae, created_at=NOW - timedelta(days=2))
    assert await first_touch() is None
    await add_activity(db_session, type="email", deal_id=marketing_deal, created_by_id=m_sdr, created_at=NOW - timedelta(days=1))
    assert (await first_touch() or "").startswith((NOW - timedelta(days=1)).date().isoformat())
