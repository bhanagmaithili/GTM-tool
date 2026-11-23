"""The Lead Inbox's four tabs, the Assigned tags and filter, who is shown, approval from the inbox, Closed, and first touch (Rakesh, 24 Nov 2026).

Statuses in inbound_leads.status are untouched; tabs and tags are derived. Dates are fixed, so nothing depends on the UTC day vs the IST day.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import select

from gtm.modules.intake import activity, follow_up, tabs
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord as Event
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sourcing.models import SourcingAccountRecord as Row
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.test_gtm_lead_accept_guard import _fit_lead, _settle
from tests.gtm.test_gtm_lead_automation import NOW, _team
from tests.gtm.test_gtm_lead_sequence_start import NOW as SEQ_NOW
from tests.gtm.test_gtm_lead_sequence_start import _world

pytestmark = __import__("pytest").mark.asyncio
ATTRIBUTION = {"campaign": "Q4 Webinar", "asset": "AI Guide", "utm_source": "linkedin", "utm_medium": "paid", "utm_campaign": "q4-webinar"}
RECEIVED = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)


async def _lead(db_session, domain: str, *, status="marketing_lead", sdr=None, side=None, test=False, decided_by=None, reason=None, attribution=None, email=None) -> Lead:
    lead = Lead(source="api", email=email or f"cy@{domain}", first_name="Cy", last_name="Foe", company_name=domain.split(".")[0].title(), domain=domain, title="CFO", country="United States", status=status, raw={}, received_at=RECEIVED,
                assigned_to_id=sdr, side=side, is_test=test, decided_by_id=decided_by, reason=reason, attribution=attribution, motion="M1" if side != "partnership" else "M3")  # fmt: skip
    db_session.add(lead)
    await db_session.flush()
    activity.add(db_session, lead.id, "arrived", "Arrived")
    await db_session.commit()
    return lead


async def _slot(db_session) -> None:
    from gtm.modules.prospect_runs.vocabulary import SLOT
    from gtm.modules.sourcing.models import StudioJobSlotRecord

    slot = await db_session.get(StudioJobSlotRecord, SLOT) or StudioJobSlotRecord(key=SLOT, kind="workflow", schedule="")
    slot.enabled, slot.webhook_sealed = True, "sealed"
    db_session.add(slot)
    await db_session.flush()


async def _get(api, token, query: str) -> dict:
    got = await api.get(f"/api/v2/intake/leads?{query}", headers=bearer(token))
    assert got.status_code == 200, got.text
    return got.json()


async def _grant(db_session, user, *caps):
    from sqlalchemy import text

    for cap in caps:
        await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, :c, true)"), {"u": user, "c": cap})
    await db_session.commit()


async def test_four_tabs_map_the_stored_statuses_and_tests_are_a_filter(api, db_session):
    admin, token, team = await _team(api, db_session)
    made = {s: await _lead(db_session, f"{s}.example", status=s, sdr=team["us1"] if s in tabs.STATUSES["assigned"] else None) for status in tabs.STATUSES.values() for s in status}
    await _lead(db_session, "test.example", status="marketing_lead", test=True, sdr=team["us1"])
    for tab, statuses in tabs.STATUSES.items():
        body = await _get(api, token, f"tab={tab}")
        assert {i["id"] for i in body["items"]} == {str(made[s].id) for s in statuses}, tab
        assert body["total"] == len(statuses) and body["tab_counts"][tab] == len(statuses)
    only = await _get(api, token, "tab=assigned&tests=only")
    assert [i["is_test"] for i in only["items"]] == [True] and only["tab_counts"]["tests"] == 1
    both = await _get(api, token, "tab=assigned&tests=include")
    assert both["total"] == 4 and len(both["items"]) == 4
    assert (await _get(api, token, "status=pending"))["total"] == 1  # the stored statuses still answer as before
    assert {s: (await db_session.get(Lead, made[s].id)).status for s in made} == {s: s for s in made}


async def test_every_viewer_sees_who_it_is_assigned_to_but_only_approvers_get_the_state(api, db_session):
    admin, token, team = await _team(api, db_session)
    owner = await make_user(db_session, role="ae", name="Olive Owner")
    await make_account(db_session, name="Owned Co", domain="owned.example", assigned_to_id=owner)
    await _lead(db_session, "owned.example", sdr=team["us1"])
    sdr_token = token_for(team["us2"], "sdr")
    for who in (token, sdr_token):
        item = (await _get(api, who, "tab=assigned"))["items"][0]
        assert item["assigned_to"]["name"] == "Mahesh" and item["ae"]["name"] == "Olive Owner"
    assert (await _get(api, sdr_token, "tab=assigned"))["can_approve"] is False


async def test_tags_pending_for_a_new_account_and_active_for_deal_owner_approved_or_converted(api, db_session):
    admin, token, team = await _team(api, db_session)
    sdr, owner = team["us1"], await make_user(db_session, role="ae", name="Olive Owner")
    new = await _lead(db_session, "brandnew.example", sdr=sdr)
    await follow_up.add_to_research(db_session, new, NOW)  # the research row Annie reviews
    with_deal = await make_account(db_session, name="Deal Co", domain="deal.example")
    await make_deal(db_session, with_deal, stage="demo_done", assigned_to_id=owner)
    deal = await _lead(db_session, "deal.example", sdr=sdr, status="accepted")
    approved = await _lead(db_session, "approved.example", sdr=sdr)
    await follow_up.add_to_research(db_session, approved, NOW)
    (await db_session.scalar(select(Row).where(Row.domain == "approved.example"))).status = "approved"
    converted = await _lead(db_session, "converted.example", sdr=sdr, status="converted")
    other_people = await make_account(db_session, name="Busy Co", domain="busy.example")
    await make_prospect(db_session, other_people, email="old@busy.example")
    busy = await _lead(db_session, "busy.example", sdr=sdr)
    await db_session.commit()
    body = await _get(api, token, "tab=assigned")
    tag = {i["id"]: i["tag"] for i in body["items"]}
    assert tag == {str(new.id): "pending", str(deal.id): "active", str(approved.id): "active", str(converted.id): "active", str(busy.id): "active"}
    assert body["tag_counts"] == {"pending": 1, "active": 4}
    pending = await _get(api, token, "tab=assigned&tag=pending")
    assert [i["id"] for i in pending["items"]] == [str(new.id)] and pending["total"] == 1 and pending["tag_counts"] == {"pending": 1, "active": 4}
    active = await _get(api, token, "tab=assigned&tag=active&limit=2&offset=2")
    assert active["total"] == 4 and len(active["items"]) == 2
    assert next(i for i in body["items"] if i["id"] == str(deal.id))["ae"]["name"] == "Olive Owner"


async def test_annie_approves_a_pending_account_through_account_research_and_it_turns_active(api, db_session):
    admin, token, team = await _team(api, db_session)
    lead = await _lead(db_session, "brandnew.example", sdr=team["us1"])
    await follow_up.add_to_research(db_session, lead, NOW)
    await db_session.commit()
    item = (await _get(api, token, "tab=assigned"))["items"][0]
    assert item["tag"] == "pending" and item["can_activate"] is True and item["activation_section"] == "sales"
    plain = token_for(team["us2"], "sdr")
    assert (await _get(api, plain, "tab=assigned"))["items"][0]["can_activate"] is False  # sees the tag, cannot approve
    assert (await api.post(f"/api/v2/intake/leads/{lead.id}/activate", headers=bearer(plain))).status_code == 403
    done = await api.post(f"/api/v2/intake/leads/{lead.id}/activate", headers=bearer(token))
    assert done.status_code == 200 and done.json()["approved"] is True
    row = await db_session.scalar(select(Row).where(Row.domain == "brandnew.example"))
    await db_session.refresh(row)
    assert row.status == "approved" and row.backlog_at is not None and row.reviewed_by_id == admin  # the same state Account Research's Approve leaves
    after = (await _get(api, token, "tab=assigned"))["items"][0]
    assert after["tag"] == "active" and after["can_activate"] is False
    again = await api.post(f"/api/v2/intake/leads/{lead.id}/activate", headers=bearer(token))
    assert again.status_code == 200 and again.json()["approved"] is False  # active rows never need approval: a second call is a no-op


async def test_a_pending_lead_with_no_queue_row_is_approved_by_making_the_row_once(api, db_session):
    admin, token, team = await _team(api, db_session)
    lead = await _lead(db_session, "norow.example", sdr=team["us1"])
    item = (await _get(api, token, "tab=assigned"))["items"][0]
    assert item["tag"] == "pending" and item["can_activate"] is True and item["activation_section"] == "sales"
    done = await api.post(f"/api/v2/intake/leads/{lead.id}/activate", headers=bearer(token))
    assert done.status_code == 200 and done.json()["approved"] is True
    rows = (await db_session.scalars(select(Row).where(Row.domain == "norow.example"))).all()
    assert [(r.section, r.status, r.channel, r.source_id) for r in rows] == [("sales", "approved", "marketing", f"lead:{lead.id}")] and rows[0].backlog_at is not None
    assert (await _get(api, token, "tab=assigned"))["items"][0]["tag"] == "active"
    assert (await api.post(f"/api/v2/intake/leads/{lead.id}/activate", headers=bearer(token))).json()["approved"] is False
    assert len((await db_session.scalars(select(Row).where(Row.domain == "norow.example"))).all()) == 1
    from gtm.modules.prospect_runs import planning

    await _slot(db_session)
    assert await planning.plan_backlogged(db_session, NOW, allowed=True) == 1  # the new account is made once and its prospecting queued, as for an approved run-sourced row
    assert len((await db_session.scalars(select(AccountRecord).where(AccountRecord.domain == "norow.example"))).all()) == 1


async def test_a_lead_with_no_web_address_or_a_test_lead_has_nothing_to_approve(api, db_session):
    admin, token, team = await _team(api, db_session)
    nodomain = await _lead(db_session, "x.example", sdr=team["us1"], email="a@gmail.example")
    nodomain.domain = None
    test = await _lead(db_session, "t.example", sdr=team["us1"], test=True)
    await db_session.commit()
    for lead in (nodomain, test):
        assert (await api.post(f"/api/v2/intake/leads/{lead.id}/activate", headers=bearer(token))).status_code == 422
    assert not (await db_session.scalars(select(Row))).all()


async def test_partner_lead_accepted_by_hand_is_approved_by_its_partner_reviewer_through_the_normal_flow(api, db_session):
    from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
    from gtm.modules.prospect_runs import planning

    admin, token, team = await _team(api, db_session)
    lead = await _lead(db_session, "partnerco.example", status="pending", side="partnership")
    await _lead(db_session, "salesco.example", sdr=team["us1"])
    sales_reviewer, partner_reviewer = await make_user(db_session, role="ae", name="Sales Reviewer"), await make_user(db_session, role="ae", name="Partner Reviewer")
    await _grant(db_session, sales_reviewer, "review_sales_sourcing")
    await _grant(db_session, partner_reviewer, "review_partner_sourcing", "partner_workspace")
    body = {"status": "accepted", "assignee_id": str(team["us1"]), "routing_reason": "chosen"}
    assert (await api.post(f"/api/v2/intake/leads/{lead.id}/decision", json=body, headers=bearer(token))).status_code == 204  # accept_partner: the company and its Partnerships row, no research row
    assert not (await db_session.scalars(select(Row))).all()
    seen = await _get(api, token, "tab=assigned&side=partnership")
    assert [(i["tag"], i["activation_section"]) for i in seen["items"]] == [("pending", "partner")] and seen["items"][0]["assigned_to"]["name"] == "Mahesh"
    sales, partner = bearer(token_for(sales_reviewer, "ae")), bearer(token_for(partner_reviewer, "ae"))
    assert (await _get(api, token_for(sales_reviewer, "ae"), "tab=assigned&side=partnership"))["items"][0]["can_activate"] is False
    assert (await api.post(f"/api/v2/intake/leads/{lead.id}/activate", headers=sales)).status_code == 403
    assert not (await db_session.scalars(select(Row))).all()  # a refused approval makes nothing
    assert (await _get(api, token_for(partner_reviewer, "ae"), "tab=assigned&side=partnership"))["items"][0]["can_activate"] is True
    done = await api.post(f"/api/v2/intake/leads/{lead.id}/activate", headers=partner)
    assert done.status_code == 200 and done.json() == {"approved": True, "company": "Partnerco", "note": None}
    row = (await db_session.scalars(select(Row))).one()
    assert (row.section, row.motion, row.status, row.reviewed_by_id, row.channel) == ("partner", "M3", "approved", partner_reviewer, "marketing") and row.backlog_at is not None and row.company_id is not None
    companies = (await db_session.scalars(select(AccountRecord).where(AccountRecord.domain == "partnerco.example"))).all()
    assert [c.id for c in companies] == [row.company_id]  # the account exists once, the one accepting made
    assert (await db_session.scalars(select(W).where(W.company_id == row.company_id, W.workspace == "partner"))).one().status == "new"
    await _slot(db_session)
    await planning.plan_backlogged(db_session, NOW, allowed=True)  # the backlog tick takes it up like any approved row; a partner account's people wait for Partnerships' own workflow, as for a run-sourced one
    await db_session.refresh(row)
    assert row.prospect_requested_at is not None
    await db_session.commit()
    assert (await _get(api, token, "tab=assigned&side=partnership"))["items"][0]["tag"] == "active"
    again = await api.post(f"/api/v2/intake/leads/{lead.id}/activate", headers=partner)
    assert again.status_code == 200 and again.json()["approved"] is False
    assert len((await db_session.scalars(select(Row))).all()) == 1 and len((await db_session.scalars(select(AccountRecord).where(AccountRecord.domain == "partnerco.example"))).all()) == 1


async def test_closed_shows_who_closed_it_and_why_and_reopen_returns_it_to_new(api, db_session):
    admin, token, team = await _team(api, db_session)
    agent = await _lead(db_session, "agent.example", status="not_a_fit", reason="Not a target account")
    person = await _lead(db_session, "person.example", status="rejected", decided_by=admin, reason="Competitor")
    body = await _get(api, token, "tab=closed")
    seen = {i["id"]: (i["closed_by"], i["reason"]) for i in body["items"]}
    assert seen == {str(agent.id): ("agent", "Not a target account"), str(person.id): ("person", "Competitor")}
    assert (await api.post(f"/api/v2/intake/leads/{person.id}/decision", json={"status": "pending"}, headers=bearer(token))).status_code == 204
    assert (await api.post(f"/api/v2/intake/leads/{agent.id}/overturn", headers=bearer(token))).status_code == 200
    assert {i["id"] for i in (await _get(api, token, "tab=new"))["items"]} == {str(person.id), str(agent.id)}
    assert (await _get(api, token, "tab=closed"))["items"] == []


async def test_closing_a_lead_never_ends_pauses_or_stops_its_campaign(api, db_session):
    lead, sdr, cfg, account, seq = await _world(api, db_session)
    from gtm.modules.intake import sequence_start

    assert await sequence_start.start(db_session, lead, sdr, cfg, SEQ_NOW) in ("enrolled", "queued")
    await db_session.commit()
    before = [(e.id, e.status, e.current_step) for e in (await db_session.scalars(select(EnrollmentRecord))).all()]
    assert before and before[0][1] in ("active", "queued")
    lead_id = lead.id
    admin = await make_user(db_session, role="admin", name="Annie")
    head = bearer(token_for(admin, "admin"))
    for status in ("rejected", "pending", "rejected"):  # close, reopen, close again
        assert (await api.post(f"/api/v2/intake/leads/{lead.id}/decision", json={"status": status, "reason": "x"}, headers=head)).status_code == 204
    lead.status = "not_a_fit"
    await db_session.commit()
    db_session.expire_all()
    after = [(e.id, e.status, e.current_step) for e in (await db_session.scalars(select(EnrollmentRecord))).all()]
    assert after == before
    assert not [e for e in (await db_session.scalars(select(Event).where(Event.lead_id == lead_id))).all() if "paus" in e.summary.lower() or "stopp" in e.summary.lower() or "ended" in e.summary.lower()]


async def test_accepting_by_hand_writes_the_first_touch_and_never_overwrites_one(api, db_session):
    admin, token, team = await _team(api, db_session)
    account = await make_account(db_session, name="Fresh Co", domain="fresh.example")
    person = await make_prospect(db_session, account, email="cy@fresh.example")
    taken = await make_account(db_session, name="Taken Co", domain="taken.example", marketing_attribution=json.dumps({"campaign": "Earlier"}))
    kept = await make_prospect(db_session, taken, email="cy@taken.example", marketing_attribution={"asset": "Earlier asset"})
    a = await _lead(db_session, "fresh.example", status="pending", attribution=ATTRIBUTION)
    b = await _lead(db_session, "taken.example", status="pending", attribution=ATTRIBUTION)
    a_id = a.id
    for lead, acct, who in ((a, account, person), (b, taken, kept)):
        body = {"status": "accepted", "account_id": str(acct), "prospect_id": str(who), "assignee_id": str(team["us1"]), "routing_reason": "chosen"}
        assert (await api.post(f"/api/v2/intake/leads/{lead.id}/decision", json=body, headers=bearer(token))).status_code == 204
    db_session.expire_all()
    assert (await db_session.get(AccountRecord, account)).marketing_attribution == ATTRIBUTION
    assert (await db_session.get(ProspectRecord, person)).marketing_attribution == ATTRIBUTION
    assert (await db_session.get(AccountRecord, taken)).marketing_attribution == {"campaign": "Earlier"}
    assert (await db_session.get(ProspectRecord, kept)).marketing_attribution == {"asset": "Earlier asset"}
    assert any("First touch written on the account and prospect" in e.summary for e in (await db_session.scalars(select(Event).where(Event.lead_id == a_id))).all())


async def test_the_rotation_writes_the_first_touch_and_a_test_lead_writes_none(api, db_session):
    admin, token, team = await _team(api, db_session)
    account = await make_account(db_session, name="Clean Co", domain="clean.example")
    person = await make_prospect(db_session, account, email="a@clean.example")
    lead = await _fit_lead(db_session, "a@clean.example", "clean.example")
    lead.attribution = ATTRIBUTION
    await db_session.commit()
    out, lead, _ = await _settle(db_session, lead)
    assert out == "assigned"
    db_session.expire_all()
    assert (await db_session.get(AccountRecord, account)).marketing_attribution == ATTRIBUTION
    assert (await db_session.get(ProspectRecord, person)).marketing_attribution == ATTRIBUTION
    other = await make_account(db_session, name="Test Co", domain="testco.example")
    test = await _lead(db_session, "testco.example", status="pending", attribution=ATTRIBUTION, test=True)
    from gtm.modules.intake import first_touch

    assert await first_touch.apply(db_session, test, account_id=other) == {"account": False, "prospect": False}
    await db_session.refresh(await db_session.get(AccountRecord, other))
    assert (await db_session.get(AccountRecord, other)).marketing_attribution is None
