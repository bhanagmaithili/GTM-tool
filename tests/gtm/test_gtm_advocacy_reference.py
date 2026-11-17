"""The reference program (Marketing, D41): the pool offers only customers with a granted reference permission, a request is ranked (the agent is off here), the reference customer's account owner approves before
anyone is contacted, approval logs an ask for the cool-down and counts the use, and 'call given' is marked from a synced meeting. Nothing is sent."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import text

from gtm.modules.advocacy import reference
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for
from tests.gtm.test_gtm_sales_plan import _meeting

MARKETING = {workspace.HEADER: "marketing"}
BASE = "/api/v2/advocacy/reference"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _customer(session, name="Encore Co", owner=None):
    account = await make_account(session, name=name, assigned_to_id=owner)
    await make_deal(session, account, stage="closed_won")
    return account


async def _grant(api, headers, account):
    body = {"account_id": str(account), "kind": "reference", "status": "granted", "granted_by_name": "Jo Park", "evidence_url": "https://example.com/signoff"}
    response = await api.post("/api/v2/client-permissions", headers=headers, json=body)
    assert response.status_code == 201, response.text


async def _in_pool(api, headers, account, **tags):
    response = await api.post(f"{BASE}/pool", headers=headers, json={"account_id": str(account), "contact_name": "Jo Park", "contact_email": "jo@encore.example", **tags})
    assert response.status_code == 201, response.text
    return response.json()


async def test_only_a_customer_with_a_granted_reference_permission_is_offered(api, db_session):
    _, marketing = await _marketer(db_session)
    owner = await make_user(db_session, role="ae")
    yes, no = await _customer(db_session, "Yes Co", owner), await _customer(db_session, "No Co", owner)
    await _grant(api, marketing, yes)
    entry_yes, entry_no = await _in_pool(api, marketing, yes, industry="Fintech"), await _in_pool(api, marketing, no, industry="Fintech")
    assert entry_yes["usable"] is True and entry_no["usable"] is False and "No reference permission" in entry_no["why_not"]
    again = await api.post(f"{BASE}/pool", headers=marketing, json={"account_id": str(yes)})
    assert again.status_code == 409
    not_a_customer = await make_account(db_session, name="Prospect Co")
    assert (await api.post(f"{BASE}/pool", headers=marketing, json={"account_id": str(not_a_customer)})).status_code == 422
    sales = bearer(token_for(owner, "ae"))
    assert (await api.get(f"{BASE}/pool", headers=sales)).status_code == 403

    request = (await api.post(f"{BASE}/requests", headers=marketing, json={"need": "A bank that moved fast", "industry": "Fintech"})).json()
    assert request["status"] == "proposed" and [c["account"]["name"] for c in request["candidates"]] == ["Yes Co"]
    assert "switched off" in request["agent_message"]


async def test_the_best_tag_match_ranks_first_and_a_used_customer_ranks_lower(api, db_session):
    _, marketing = await _marketer(db_session)
    owner = await make_user(db_session, role="ae")
    close, far = await _customer(db_session, "Close Co", owner), await _customer(db_session, "Far Co", owner)
    for account in (close, far):
        await _grant(api, marketing, account)
    await _in_pool(api, marketing, close, industry="Fintech", region="US", use_cases=["onboarding"])
    await _in_pool(api, marketing, far, industry="Retail", region="EU")
    request = (await api.post(f"{BASE}/requests", headers=marketing, json={"need": "Onboarding at a US fintech", "industry": "Fintech", "region": "US", "use_case": "onboarding"})).json()
    assert [c["account"]["name"] for c in request["candidates"]] == ["Close Co", "Far Co"]
    assert request["candidates"][0]["score"] > request["candidates"][1]["score"] and "same industry" in request["candidates"][0]["why"]


async def test_the_account_owner_approves_before_anything_and_the_use_and_ask_are_logged(api, db_session):
    _, marketing = await _marketer(db_session)
    owner = await make_user(db_session, role="ae")
    owner_headers = bearer(token_for(owner, "ae"))
    stranger = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    customer = await _customer(db_session, "Encore Co", owner)
    await _grant(api, marketing, customer)
    entry = await _in_pool(api, marketing, customer, industry="Fintech")
    request = (await api.post(f"{BASE}/requests", headers=marketing, json={"need": "Fintech reference"})).json()

    chosen = await api.post(f"{BASE}/requests/{request['id']}/choose", headers=marketing, json={"pool_id": entry["id"]})
    assert chosen.status_code == 200 and chosen.json()["status"] == "waiting_owner" and chosen.json()["owner"]["id"] == str(owner)
    bells = (await db_session.execute(text("SELECT count(*) FROM notifications WHERE user_id = :u AND dedup_key = :k"), {"u": owner, "k": f"reference:{request['id']}"})).scalar_one()
    assert bells == 1

    waiting = (await api.get(f"{BASE}/requests?waiting_on_me=true", headers=owner_headers)).json()
    assert [r["id"] for r in waiting] == [request["id"]] and waiting[0]["can_decide"] is True
    assert (await api.get(f"{BASE}/requests/{request['id']}", headers=stranger)).status_code == 403
    assert (await api.post(f"{BASE}/requests/{request['id']}/approve", headers=marketing)).status_code == 403  # the requester doesn't approve their own

    approved = await api.post(f"{BASE}/requests/{request['id']}/approve", headers=owner_headers)
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    kinds = [line["kind"] for line in approved.json()["log"]]
    assert kinds[-2:] == ["chosen", "approved"] and "proposed" in kinds  # the first lines depend on whether the Studio agent was asked
    pool = (await api.get(f"{BASE}/pool", headers=marketing)).json()[0]
    assert pool["times_used"] == 1 and pool["last_used_on"] == utc_now_naive().date().isoformat()
    asks = (await api.get(f"/api/v2/advocacy/asks?account_id={customer}", headers=marketing)).json()
    assert [(a["kind"], a["status"]) for a in asks] == [("reference", "asked")]
    again = await api.post(f"{BASE}/requests", headers=marketing, json={"need": "Another one"})
    assert again.json()["candidates"][0]["pool_id"] == entry["id"]
    blocked = await api.post(f"{BASE}/requests/{again.json()['id']}/choose", headers=marketing, json={"pool_id": entry["id"]})
    assert blocked.status_code == 409 and "90-day" in blocked.json()["detail"]


async def test_the_owner_can_decline_and_a_customer_without_an_owner_cannot_be_chosen(api, db_session):
    _, marketing = await _marketer(db_session)
    owner = await make_user(db_session, role="ae")
    owner_headers = bearer(token_for(owner, "ae"))
    owned, orphan = await _customer(db_session, "Owned Co", owner), await _customer(db_session, "Orphan Co", None)
    for account in (owned, orphan):
        await _grant(api, marketing, account)
    owned_entry, orphan_entry = await _in_pool(api, marketing, owned), await _in_pool(api, marketing, orphan)
    request = (await api.post(f"{BASE}/requests", headers=marketing, json={"need": "Any reference"})).json()
    none = await api.post(f"{BASE}/requests/{request['id']}/choose", headers=marketing, json={"pool_id": orphan_entry["id"]})
    assert none.status_code == 422 and "no owner" in none.json()["detail"]
    assert (await api.post(f"{BASE}/requests/{request['id']}/choose", headers=marketing, json={"pool_id": owned_entry["id"]})).status_code == 200
    declined = await api.post(f"{BASE}/requests/{request['id']}/decline", headers=owner_headers, json={"note": "Mid-renewal"})
    assert declined.status_code == 200 and declined.json()["status"] == "declined" and declined.json()["decision_note"] == "Mid-renewal"
    assert (await api.get(f"/api/v2/advocacy/asks?account_id={owned}", headers=marketing)).json() == []  # nothing logged: nobody was asked
    assert {e["times_used"] for e in (await api.get(f"{BASE}/pool", headers=marketing)).json()} == {0}  # a declined request counts as no use


async def test_a_permission_that_lapses_before_approval_stops_the_use(api, db_session):
    _, marketing = await _marketer(db_session)
    owner = await make_user(db_session, role="ae")
    customer = await _customer(db_session, "Lapsing Co", owner)
    await _grant(api, marketing, customer)
    entry = await _in_pool(api, marketing, customer)
    request = (await api.post(f"{BASE}/requests", headers=marketing, json={"need": "Any"})).json()
    await api.post(f"{BASE}/requests/{request['id']}/choose", headers=marketing, json={"pool_id": entry["id"]})
    await db_session.execute(text("UPDATE client_permissions SET expires_on = :d WHERE account_id = :a"), {"d": utc_now_naive().date() - timedelta(days=1), "a": customer})
    await db_session.commit()
    stopped = await api.post(f"{BASE}/requests/{request['id']}/approve", headers=bearer(token_for(owner, "ae")))
    assert stopped.status_code == 409 and "expired" in stopped.json()["detail"]


async def test_call_given_is_marked_from_a_synced_meeting_with_the_reference_contact(api, db_session):
    _, marketing = await _marketer(db_session)
    owner = await make_user(db_session, role="ae")
    owner_headers = bearer(token_for(owner, "ae"))
    customer = await _customer(db_session, "Encore Co", owner)
    prospect, elsewhere = await make_account(db_session, name="Prospect Co"), await make_account(db_session, name="Elsewhere Co")
    await _grant(api, marketing, customer)
    entry = await _in_pool(api, marketing, customer)
    request = (await api.post(f"{BASE}/requests", headers=marketing, json={"need": "Reference for the prospect", "for_account_id": str(prospect)})).json()
    await api.post(f"{BASE}/requests/{request['id']}/choose", headers=marketing, json={"pool_id": entry["id"]})
    await api.post(f"{BASE}/requests/{request['id']}/approve", headers=owner_headers)
    later = utc_now_naive() + timedelta(minutes=5)
    await db_session.execute(text("UPDATE advocacy_reference_requests SET decided_at = :d WHERE id = :i"), {"d": utc_now_naive() - timedelta(hours=1), "i": request["id"]})
    attendees = text("UPDATE meetings SET attendees = CAST(:a AS jsonb) WHERE id = :m")
    wrong_account = await _meeting(db_session, elsewhere, None, at=utc_now_naive() - timedelta(minutes=30), title="Elsewhere call")
    await db_session.execute(attendees, {"a": '[{"email": "Jo@Encore.example"}]', "m": wrong_account})
    await db_session.commit()
    assert await reference.mark_calls_given(db_session, later) == 0  # a meeting at somebody else's account doesn't count
    held = await _meeting(db_session, prospect, None, at=utc_now_naive() - timedelta(minutes=20), title="Prospect call")
    await db_session.execute(attendees, {"a": '[{"email": "Jo@Encore.example"}, {"email": "buyer@prospect.example"}]', "m": held})
    await db_session.commit()
    assert await reference.mark_calls_given(db_session, later) == 1
    await db_session.commit()
    detail = (await api.get(f"{BASE}/requests/{request['id']}", headers=marketing)).json()
    assert detail["status"] == "call_given" and detail["call_given_on"] and detail["log"][-1]["kind"] == "call_given"
    assert (await api.get(f"{BASE}/tally", headers=marketing)).json() == {"pool": 1, "usable": 1, "requests_open": 0, "calls_given": 1}
    assert await reference.mark_calls_given(db_session, later) == 0  # once only


async def test_the_agent_answer_is_checked_against_the_pool_and_a_failure_falls_back(api, db_session):
    from gtm.modules.advocacy import reference_slot

    _, marketing = await _marketer(db_session)
    owner = await make_user(db_session, role="ae")
    customer = await _customer(db_session, "Encore Co", owner)
    await _grant(api, marketing, customer)
    entry = await _in_pool(api, marketing, customer, industry="Fintech")
    found = reference_slot.candidates_in('{"candidates": [{"pool_id": "%s", "score": 9, "why": "Best fit"}, {"pool_id": "00000000-0000-0000-0000-000000000000", "score": 10}]}' % entry["id"])
    kept = await reference.keep_valid(db_session, found)
    assert [(k["pool_id"], k["why"]) for k in kept] == [(entry["id"], "Best fit")]  # an id that isn't a usable pool entry is dropped
    assert reference_slot.candidates_in("not json") == []


async def test_a_newer_withdrawal_beats_an_older_grant_and_the_customer_is_no_longer_usable(api, db_session):
    _, marketing = await _marketer(db_session)
    owner = await make_user(db_session, role="ae")
    customer = await _customer(db_session, "Withdrawn Co", owner)
    await _grant(api, marketing, customer)
    await _in_pool(api, marketing, customer)
    assert (await api.get(f"{BASE}/tally", headers=marketing)).json()["usable"] == 1
    later = utc_now_naive() + timedelta(minutes=5)
    await db_session.execute(text(
        "INSERT INTO client_permissions (id, account_id, kind, status, created_at, updated_at) VALUES (gen_random_uuid(), :a, 'reference', 'withdrawn', :t, :t)"), {"a": customer, "t": later})
    await db_session.commit()
    assert (await api.get(f"{BASE}/tally", headers=marketing)).json()["usable"] == 0
    perms = await reference.reference_permissions(db_session, {customer})
    assert perms[customer].status == "withdrawn" and reference.why_not(await reference.get_entry(db_session, (await api.get(f"{BASE}/pool", headers=marketing)).json()[0]["id"]), perms[customer])


async def test_a_partner_meeting_and_the_ae_s_own_meeting_at_the_reference_customer_are_not_the_reference_call(api, db_session):
    _, marketing = await _marketer(db_session)
    owner = await make_user(db_session, role="ae")
    owner_headers = bearer(token_for(owner, "ae"))
    customer = await _customer(db_session, "Encore Co", owner)
    await _grant(api, marketing, customer)
    entry = await _in_pool(api, marketing, customer)
    request = (await api.post(f"{BASE}/requests", headers=marketing, json={"need": "Any reference"})).json()  # no prospect account given
    await api.post(f"{BASE}/requests/{request['id']}/choose", headers=marketing, json={"pool_id": entry["id"]})
    await api.post(f"{BASE}/requests/{request['id']}/approve", headers=owner_headers)
    await db_session.execute(text("UPDATE advocacy_reference_requests SET decided_at = :d WHERE id = :i"), {"d": utc_now_naive() - timedelta(hours=1), "i": request["id"]})
    attendees = text("UPDATE meetings SET attendees = CAST(:a AS jsonb) WHERE id = :m")
    qbr = await _meeting(db_session, customer, None, at=utc_now_naive() - timedelta(minutes=30), title="QBR at the reference customer")
    partner = await _meeting(db_session, await make_account(db_session, name="Partner Co"), None, at=utc_now_naive() - timedelta(minutes=20), title="Partner call")
    for meeting in (qbr, partner):
        await db_session.execute(attendees, {"a": '[{"email": "jo@encore.example"}]', "m": meeting})
    await db_session.execute(text("UPDATE meetings SET workspace = 'partner' WHERE id = :m"), {"m": partner})
    await db_session.commit()
    assert await reference.mark_calls_given(db_session, utc_now_naive() + timedelta(minutes=5)) == 0


async def test_a_run_that_never_starts_gives_the_request_the_plain_ranking_at_once(api, db_session):
    from gtm.modules.advocacy import reference_slot
    from gtm.modules.advocacy.reference_models import ReferenceRequestRecord as Request
    from gtm.modules.sourcing import run_failures
    from gtm.modules.sourcing.models import StudioRunRecord

    _, marketing = await _marketer(db_session)
    owner = await make_user(db_session, role="ae")
    customer = await _customer(db_session, "Encore Co", owner)
    await _grant(api, marketing, customer)
    await _in_pool(api, marketing, customer)
    request = (await api.post(f"{BASE}/requests", headers=marketing, json={"need": "Any"})).json()
    row = await db_session.get(Request, request["id"])
    row.status = "asking_agent"
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=reference_slot.SLOT, workflow_id="wf", status="failed", section="sales", is_test=False, queued_at=utc_now_naive(), counts={}, skipped=[],
                          request={"run_type": "reference_pool", "reference_request_id": str(row.id)}, error="Studio is down")
    await run_failures.after_failure(db_session, run, utc_now_naive())
    assert row.status == "proposed" and row.candidates and "couldn't be reached" in row.agent_message


async def test_the_owner_sees_every_request_addressed_to_them_and_the_bell_opens_the_reference_page(api, db_session):
    _, marketing = await _marketer(db_session)
    owner = await make_user(db_session, role="ae")
    owner_headers = bearer(token_for(owner, "ae"))
    stranger = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    customer = await _customer(db_session, "Page Co", owner)
    await _grant(api, marketing, customer)
    entry = await _in_pool(api, marketing, customer)
    request = (await api.post(f"{BASE}/requests", headers=marketing, json={"need": "A reference"})).json()
    await api.post(f"{BASE}/requests/{request['id']}/choose", headers=marketing, json={"pool_id": entry["id"]})
    url = (await db_session.execute(text("SELECT action_payload->>'url' FROM notifications WHERE user_id = :u AND dedup_key = :k"), {"u": owner, "k": f"reference:{request['id']}"})).scalar_one()
    assert url == "/reference-requests"

    await api.post(f"{BASE}/requests/{request['id']}/decline", headers=owner_headers, json={"note": "No"})
    mine = (await api.get(f"{BASE}/requests?addressed_to_me=true", headers=owner_headers)).json()
    assert [(r["id"], r["status"]) for r in mine] == [(request["id"], "declined")]  # answered ones stay as history
    assert (await api.get(f"{BASE}/requests?addressed_to_me=true", headers=stranger)).json() == []  # only the ones addressed to you


async def test_a_test_lead_is_never_offered_as_a_reference_nor_chosen_or_approved(api, db_session):
    from gtm.modules.advocacy import reference as service

    _, marketing = await _marketer(db_session)
    owner = await make_user(db_session, role="ae")
    real = await _customer(db_session, "Real Co", owner)
    fake = await _customer(db_session, "ZZ TEST Co", owner)
    for account in (real, fake):
        await _grant(api, marketing, account)
    await _in_pool(api, marketing, real, industry="Fintech")
    await _in_pool(api, marketing, fake, industry="Fintech", contact_email="marketing+zztest-co@beacon.li")
    offered = {entry.account_id for entry in await service.usable_entries(db_session)}
    assert real in offered and fake not in offered  # the marked test customer is left out of every offer
