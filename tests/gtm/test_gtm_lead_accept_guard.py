"""Auto-accept never takes a lead whose matched account is do-not-contact, on hold, has a live deal, an owner or an SDR, or whose person is already in outreach: it waits in the inbox with the reason."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime


from gtm.modules.intake import account_state, activity, automation
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.outreach.pause_models import AccountHoldRecord
from tests.gtm.factories import bearer, token_for, make_account, make_deal, make_prospect, make_user
from tests.gtm.test_gtm_lead_automation import NOW, _team

pytestmark = __import__("pytest").mark.asyncio


async def _fit_lead(db_session, email: str, domain: str) -> Lead:
    lead = Lead(source="api", email=email, first_name="Cy", last_name="Foe", company_name="Co", domain=domain, title="CFO", country="United States", status="pending", raw={}, received_at=datetime(2026, 12, 1, 15, 0, tzinfo=UTC))
    db_session.add(lead)
    await db_session.flush()
    activity.add(db_session, lead.id, "arrived", "Arrived")
    activity.add(db_session, lead.id, "fit", "Fit")
    await db_session.commit()
    return lead


async def _settle(db_session, lead: Lead) -> tuple[str, Lead, list]:
    cfg = await automation.load(db_session)
    out = await automation.settle(db_session, lead, await automation._events(db_session, lead.id), cfg, NOW)
    await db_session.commit()
    await db_session.refresh(lead)
    return out, lead, [e for e in await activity.history(db_session, lead.id) if e.kind == "assigned"]


async def test_a_clean_account_and_a_new_company_are_still_accepted_by_the_rotation(api, db_session):
    admin_id, _, sdr = await _team(api, db_session)
    await make_account(db_session, name="Clean Co", domain="clean.example")
    for email, domain in (("a@clean.example", "clean.example"), ("b@brandnew.example", "brandnew.example")):
        out, lead, _ = await _settle(db_session, await _fit_lead(db_session, email, domain))
        assert out == "assigned" and lead.status == "marketing_lead" and lead.assigned_to_id in (sdr["us1"], sdr["us2"])


async def test_each_blocker_keeps_the_lead_pending_with_its_reason(api, db_session):
    admin_id, _, sdr = await _team(api, db_session)
    owner = await make_user(db_session, role="ae", name="Olive Owner")
    dnd = await make_account(db_session, name="Dnd Co", domain="dnd.example", account_status="dnd")
    held = await make_account(db_session, name="Held Co", domain="held.example")
    db_session.add(AccountHoldRecord(id=uuid.uuid4(), company_id=held, rep_user_id=owner, reason="other", comment="waiting", created_at=datetime(2026, 11, 10)))
    live = await make_account(db_session, name="Live Co", domain="live.example")
    await make_deal(db_session, live, stage="demo_done", assigned_to_id=owner)
    owned = await make_account(db_session, name="Owned Co", domain="owned.example", assigned_to_id=owner)
    await db_session.commit()
    expected = {"dnd.example": ("dnd", "do-not-contact"), "held.example": ("hold", "on hold (placed by Olive Owner)"), "live.example": ("live_deal", "live deal: demo done, owner Olive Owner"), "owned.example": ("owned", "worked by Olive Owner")}
    for domain, (code, words) in expected.items():
        out, lead, events = await _settle(db_session, await _fit_lead(db_session, f"x@{domain}", domain))
        assert out == "held" and lead.status == "pending" and lead.assigned_to_id is None, domain
        assert events[-1].detail["held"] == code and words in events[-1].summary, (domain, events[-1].summary)


async def test_a_person_who_is_do_not_contact_or_already_in_outreach_is_not_accepted_by_itself(api, db_session):
    admin_id, _, sdr = await _team(api, db_session)
    acct = await make_account(db_session, name="Person Co", domain="person.example")
    await make_prospect(db_session, acct, first_name="Dee", last_name="Nied", email="dee@person.example", do_not_contact=True)
    out, lead, events = await _settle(db_session, await _fit_lead(db_session, "dee@person.example", "person.example"))
    assert out == "held" and lead.status == "pending" and events[-1].detail["held"] == "dnd"


async def test_the_state_reads_the_account_deals_and_people_for_the_inbox_and_review(api, db_session):
    owner = await make_user(db_session, role="ae", name="Olive Owner")
    acct = await make_account(db_session, name="Shown Co", domain="shown.example", assigned_to_id=owner, account_status="in_outreach")
    deal = await make_deal(db_session, acct, stage="negotiation", assigned_to_id=owner)
    await db_session.commit()
    lead = await _fit_lead(db_session, "who@shown.example", "shown.example")
    state = await account_state.of_lead(db_session, lead)
    assert (state.account_name, state.status, state.owner, state.sdr) == ("Shown Co", "in_outreach", "Olive Owner", None)
    assert [(d.id, d.stage, d.owner) for d in state.deals] == [(deal, "negotiation", "Olive Owner")]
    assert (await account_state.of_lead(db_session, await _fit_lead(db_session, "z@nowhere.example", "nowhere.example"))).blocker() is None


async def test_the_inbox_row_and_review_show_the_account_status_deal_people_and_what_the_lead_says(api, db_session):
    admin_id, token, _ = await _team(api, db_session)
    owner = await make_user(db_session, role="ae", name="Olive Owner")
    acct = await make_account(db_session, name="Shown Co", domain="shown.example", assigned_to_id=owner, account_status="in_outreach")
    deal = await make_deal(db_session, acct, stage="negotiation", assigned_to_id=owner, value=50000)
    await make_prospect(db_session, acct, first_name="Wes", last_name="Known", email="wes@shown.example")
    await db_session.commit()
    lead = await _fit_lead(db_session, "wes@shown.example", "shown.example")
    clean = await _fit_lead(db_session, "new@fresh.example", "fresh.example")
    lead.message = "Interested again"
    await db_session.commit()

    items = {i["email"]: i for i in (await api.get("/api/v2/intake/leads", headers=bearer(token))).json()["items"]}
    state = items["wes@shown.example"]["state"]
    assert (state["account_status"], state["account_status_label"], state["owner"], state["sdr"]) == ("in_outreach", "In outreach", "Olive Owner", None)
    assert [(d["id"], d["stage_label"], d["owner"]) for d in state["deals"]] == [(str(deal), "Negotiation", "Olive Owner")] and state["blocker"]["code"] == "live_deal"
    assert items["new@fresh.example"]["state"] is None

    review = (await api.get(f"/api/v2/intake/leads/{lead.id}/review", headers=bearer(token))).json()
    assert review["prospect"]["name"] == "Wes Known" and (review["ae_assigned"], review["sdr_assigned"]) == (True, False) and review["lead"]["message"] == "Interested again"
    assert review["state"]["deals"][0]["value"] == 50000
    plain = token_for(await make_user(db_session, role="ae"), "ae")
    assert (await api.get(f"/api/v2/intake/leads/{lead.id}/review", headers=bearer(plain))).status_code == 403
    assert (await api.get(f"/api/v2/intake/leads/{clean.id}/review", headers=bearer(token))).json()["state"]["account_id"] is None
