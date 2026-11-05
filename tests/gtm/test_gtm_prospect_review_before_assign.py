"""Spec 51: an account gets its ICP verdict before it's prospected, Annie reviews before she assigns, one person decides a
waiting prospect, Retry prospecting by a rep, and Not a fit (with an admin's undo)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.accounts import icp_verdict, not_a_fit
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospect_runs import queueing, results
from gtm.modules.prospects import deciders, more_contacts
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.repo import ProspectFilters, visible
from gtm.modules.sourcing import backlog, qualify
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for

NOW = datetime(2026, 11, 4, 17, 0)


def actor(user_id: uuid.UUID, role: str = "ae", *capabilities: str) -> Actor:
    return Actor(user_id=user_id, email=f"{user_id.hex[:6]}@beacon.test", name="Someone", role=role, capabilities=frozenset(capabilities))


async def annie(session) -> Actor:
    return actor(await make_user(session, role="sdr", name="Annie"), "sdr", "review_sales_sourcing")


async def waiting_ids(session, viewer: Actor) -> set[uuid.UUID]:
    rows = (await session.execute(visible(ProspectFilters(prospect_statuses=("pending_review",), viewer=viewer)).with_only_columns(ProspectRecord.id))).scalars().all()
    return set(rows)


def backlog_row(domain: str, company_id: uuid.UUID, **columns) -> SourcingAccountRecord:
    values = {"company_name": domain.split(".")[0].title(), "research": {}, "research_history": [], "routing_notes": [], "review_loop_state": "none", "backlog_at": NOW - timedelta(days=1), **columns}
    return SourcingAccountRecord(section="sales", motion="M1", domain=domain, status="approved", company_id=company_id, **values)


async def set_slot(session, key: str) -> StudioJobSlotRecord:
    slot = await session.get(StudioJobSlotRecord, key)
    if slot is None:
        slot = StudioJobSlotRecord(key=key, kind="workflow", schedule="")
        session.add(slot)
    slot.enabled, slot.webhook_sealed = True, "sealed"
    await session.flush()
    return slot


# ── 51.2 step 1: the verdict comes first ─────────────────────────────────────


async def test_a_csv_uploaded_account_gets_a_verdict_before_any_of_its_prospects_shows_in_a_queue(db_session):
    reviewer = await annie(db_session)
    uploaded = await make_account(db_session, name="Uploadco", enrichment_sources=json.dumps({"created_from": "prospect_csv_upload", "pending_icp_review": True}))
    person = await make_prospect(db_session, uploaded, prospect_status="pending_review")
    assert await icp_verdict.is_gated(db_session, uploaded)
    assert person not in await waiting_ids(db_session, reviewer)
    slot = await set_slot(db_session, "prospecting")
    assert await queueing.queue_run(db_session, slot, uploaded, "new", NOW, started_by=reviewer.user_id) is None  # not even by hand

    account = await db_session.get(AccountRecord, uploaded)
    await icp_verdict.set_verdict(db_session, account, "Target", motion="M1", tier="A", reason="Fits", by=reviewer.user_id, now=NOW)
    await db_session.flush()
    assert not await icp_verdict.is_gated(db_session, uploaded)
    assert person in await waiting_ids(db_session, reviewer)


async def test_older_accounts_are_grandfathered_and_a_flagged_one_with_a_deal_counts_as_qualified(db_session):
    plain = await make_account(db_session, name="Oldco")
    worked = await make_account(db_session, name="Workedco", enrichment_sources=json.dumps({"pending_icp_review": True}))
    await make_deal(db_session, worked, stage="demo_done")
    assert not await icp_verdict.is_gated(db_session, plain)
    assert not await icp_verdict.is_gated(db_session, worked)


async def test_an_account_a_rep_adds_needs_a_verdict_and_a_sourced_one_doesnt(db_session):
    from gtm.modules.accounts import service as accounts_service

    rep = actor(await make_user(db_session, role="ae"))
    [added] = await accounts_service.create_accounts(db_session, rep, [accounts_service.NewAccount("Repco", "repco.example", "prospecting", {})], batch_label="t")
    [sourced] = await accounts_service.create_accounts(db_session, rep, [accounts_service.NewAccount("Srcco", "srcco.example", "studio_research", {})], batch_label="t", qualified=True)
    assert await icp_verdict.is_gated(db_session, added)
    assert not await icp_verdict.is_gated(db_session, sourced)


async def test_a_non_target_verdict_makes_the_account_not_a_fit_and_rejects_its_prospects_with_the_reason(db_session):
    account_id = await make_account(db_session, name="Bigco", icp_check="needed")
    people = [await make_prospect(db_session, account_id, prospect_status=status) for status in ("pending_review", "ready", None)]
    account = await db_session.get(AccountRecord, account_id)
    rejected = await icp_verdict.set_verdict(db_session, account, "Non-target", motion=None, tier=None, reason="Too big", by=None, now=NOW)
    assert rejected == 3 and account.account_status == "not_a_fit"
    for person in people:
        contact = await db_session.get(ProspectRecord, person)
        assert contact.prospect_status == "rejected" and contact.rejected_reason == "Account not a fit: Non-target: Too big"


async def test_the_qualifier_is_off_until_an_admin_turns_it_on_then_writes_verdicts_and_never_guesses(db_session, monkeypatch):
    # By default the qualifier only takes accounts that came back (sourcing/returning.py), so turning it on doesn't sweep in the
    # upload-gated ones already waiting on a person (CRM Agent, 5 Nov). Here the sweep is switched on, as the original job runs.
    monkeypatch.setattr(qualify, "SWEEP_GATED", True)
    target = await make_account(db_session, name="Fitco", domain="fitco.example", icp_check="needed")
    silent = await make_account(db_session, name="Quietco", domain="quietco.example", icp_check="needed")
    assert await qualify.plan(db_session, NOW, allowed=True) == 0  # seeded off
    await set_slot(db_session, qualify.SLOT)
    assert await qualify.plan(db_session, NOW, allowed=True) == 2
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == qualify.SLOT))
    payload = await qualify.build(db_session, run)
    assert {a["domain"] for a in payload["accounts"]} == {"fitco.example", "quietco.example"}
    await qualify.finish(db_session, run, status="succeeded", output={"accounts": [{"domain": "https://www.fitco.example", "verdict": "target", "motion": "m1", "tier": "B", "reason": "HR SaaS"}]}, error=None, now=NOW)
    fit, quiet = await db_session.get(AccountRecord, target), await db_session.get(AccountRecord, silent)
    assert (fit.icp_check, fit.icp_verdict, fit.icp_motion, fit.icp_verdict_tier) == ("done", "Target", "M1", "B")
    assert quiet.icp_check == "failed" and await icp_verdict.is_gated(db_session, silent)


# ── 51.2 steps 3 and 4, 51.4: who decides ────────────────────────────────────


async def test_annie_decides_before_assign_and_the_ae_after_and_nobody_else_sees_them(db_session):
    reviewer = await annie(db_session)
    ae, sdr = actor(await make_user(db_session, role="ae")), actor(await make_user(db_session, role="sdr"), "sdr")
    account = await make_account(db_session, name="Initech")
    person = await make_prospect(db_session, account, prospect_status="pending_review", sdr_id=sdr.user_id)
    assert person in await waiting_ids(db_session, reviewer)
    assert person not in await waiting_ids(db_session, sdr)  # Jacob's 68: an SDR never sees what only Annie decides

    await db_session.execute(text("UPDATE companies SET assigned_to_id = :ae, sdr_id = :sdr WHERE id = :id"), {"ae": ae.user_id, "sdr": sdr.user_id, "id": account})
    db_session.expire_all()
    assert person in await waiting_ids(db_session, ae)
    assert person not in await waiting_ids(db_session, sdr)
    assert person not in await waiting_ids(db_session, reviewer)
    contact = await db_session.get(ProspectRecord, person)
    company = await db_session.get(AccountRecord, account)
    assert deciders.may_review(ae, contact, company) and not deciders.may_review(sdr, contact, company)


async def test_the_sdr_decides_when_the_account_has_no_ae(db_session):
    sdr = actor(await make_user(db_session, role="sdr"), "sdr")
    account = await make_account(db_session, name="Globex", sdr_id=sdr.user_id)
    person = await make_prospect(db_session, account, prospect_status="pending_review")
    assert person in await waiting_ids(db_session, sdr)


async def test_in_account_backlog_annie_clears_the_waiting_ones_then_assigns_with_none_left(db_session, api):
    reviewer = await make_user(db_session, role="sdr", name="Annie")
    from gtm.platform.identity import UserPermissionRecord

    db_session.add(UserPermissionRecord(user_id=reviewer, capability="review_sales_sourcing", allowed=True))
    ae = await make_user(db_session, role="ae", name="Ada AE")
    account = await make_account(db_session, name="Hooli", domain="hooli.example")
    people = [await make_prospect(db_session, account, prospect_status="pending_review", buying_role="adjacent") for _ in range(3)]
    row = backlog_row("hooli.example", account)
    db_session.add(row)
    await db_session.commit()
    headers = bearer(token_for(reviewer, "sdr"))

    [listed] = (await api.get("/api/v2/sourcing/backlog", params={"section": "sales"}, headers=headers)).json()["items"]
    assert listed["contacts_pending"] == 3
    held = await api.post("/api/v2/sourcing/backlog/assign", json={"ids": [str(row.id)], "ae_id": str(ae)}, headers=headers)
    assert held.status_code == 409 and held.json()["detail"].startswith("3 prospects are still waiting")

    base = f"/api/v2/sourcing/backlog/{row.id}/contacts"
    assert (await api.patch(f"{base}/{people[0]}", json={"decision": "approve", "buying_role": "champion"}, headers=headers)).status_code == 200
    for person in people[1:]:
        assert (await api.patch(f"{base}/{person}", json={"decision": "reject", "reason": "Wrong team"}, headers=headers)).status_code == 200
    [listed] = (await api.get("/api/v2/sourcing/backlog", params={"section": "sales"}, headers=headers)).json()["items"]
    assert listed["contacts_pending"] == 0
    assigned = await api.post("/api/v2/sourcing/backlog/assign", json={"ids": [str(row.id)], "ae_id": str(ae)}, headers=headers)
    assert assigned.status_code == 200 and assigned.json()["changed"] == 1
    db_session.expire_all()
    first, second = await db_session.get(ProspectRecord, people[0]), await db_session.get(ProspectRecord, people[1])
    assert (first.prospect_status, first.buying_role) == ("ready", "champion")
    assert (second.prospect_status, second.rejected_reason) == ("rejected", "Wrong team")


async def test_assign_anyway_leaves_the_waiting_ones_to_the_ae(db_session):
    reviewer = await annie(db_session)
    ae = actor(await make_user(db_session, role="ae"))
    account = await make_account(db_session, name="Umbrella", domain="umbrella.example")
    person = await make_prospect(db_session, account, prospect_status="pending_review")
    row = backlog_row("umbrella.example", account)
    db_session.add(row)
    await db_session.flush()
    with pytest.raises(Conflict, match="1 prospect is still waiting"):
        await backlog.assign(db_session, reviewer, {"sales"}, [row.id], ae.user_id, NOW)
    outcome = await backlog.assign(db_session, reviewer, {"sales"}, [row.id], ae.user_id, NOW, anyway=True)
    assert outcome.changed == 1
    await db_session.execute(text("UPDATE companies SET assigned_to_id = :ae WHERE id = :id"), {"ae": ae.user_id, "id": account})  # what the sync writes
    db_session.expire_all()
    assert person in await waiting_ids(db_session, ae) and person not in await waiting_ids(db_session, reviewer)


# ── 51.3: Retry prospecting ──────────────────────────────────────────────────


async def test_a_reps_retry_finds_people_that_wait_for_that_rep_only_and_a_second_retry_is_blocked(db_session):
    reviewer = await annie(db_session)
    ae, sdr = actor(await make_user(db_session, role="ae")), actor(await make_user(db_session, role="sdr"), "sdr")
    account_id = await make_account(db_session, name="Vandelay", domain="vandelay.example", assigned_to_id=ae.user_id, sdr_id=sdr.user_id)
    already = await make_prospect(db_session, account_id, prospect_status="rejected", rejected_reason="No", first_name="Old", last_name="Reject", linkedin_url="https://linkedin.com/in/old-reject")
    await set_slot(db_session, "prospecting")
    await db_session.commit()

    started = await more_contacts.ask(db_session, sdr, account_id, NOW)
    assert started.queued
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.request["company_id"].astext == str(account_id)))
    assert run.request["retry_by"] == str(sdr.user_id)
    company = await db_session.get(AccountRecord, account_id)
    output = {"contacts": [
        {"first_name": "New", "last_name": "Core", "title": "VP Professional Services", "buying_role": "champion", "persona_match": "core", "linkedin_url": "https://linkedin.com/in/new-core", "action": "add"},
        {"first_name": "Old", "last_name": "Reject", "linkedin_url": "https://linkedin.com/in/old-reject", "action": "keep"},
    ]}  # fmt: skip
    await results.apply(db_session, run, company, output, NOW)
    await db_session.flush()
    found = await db_session.scalar(select(ProspectRecord).where(ProspectRecord.company_id == account_id, ProspectRecord.first_name == "New"))
    assert found.prospect_status == "pending_review" and found.review_owner_id == sdr.user_id  # core, but the rep who asked decides
    assert found.id in await waiting_ids(db_session, sdr)
    assert found.id not in await waiting_ids(db_session, ae) and found.id not in await waiting_ids(db_session, reviewer)
    assert (await db_session.get(ProspectRecord, already)).prospect_status == "rejected"

    company.prospected_at = NOW - timedelta(days=2)
    await db_session.commit()
    second = await more_contacts.state(db_session, sdr, account_id, NOW)
    assert not second.may and "used your retry" in second.reason
    with pytest.raises(Conflict, match="used your retry"):
        await more_contacts.ask(db_session, sdr, account_id, NOW)
    admin = actor(await make_user(db_session, role="admin"), "admin")
    allowed = await more_contacts.allow_more(db_session, admin, account_id, sdr.user_id, NOW)
    assert allowed.may and allowed.allowed == 2


async def test_only_the_accounts_ae_or_sdr_or_an_admin_can_retry(db_session):
    stranger = actor(await make_user(db_session, role="ae"))
    account_id = await make_account(db_session, name="Pendant", domain="pendant.example")
    with pytest.raises(Forbidden):
        await more_contacts.ask(db_session, stranger, account_id, NOW)


async def test_the_credit_budgets_stop_a_retry(db_session, monkeypatch):
    from gtm.modules.migration import guards
    from gtm.modules.migration.models import MigrationSettingsRecord

    ae = actor(await make_user(db_session, role="ae"))
    account_id = await make_account(db_session, name="Kramerica", domain="kramerica.example", assigned_to_id=ae.user_id)
    if await db_session.get(MigrationSettingsRecord, 1) is None:
        db_session.add(MigrationSettingsRecord(id=1))
    await set_slot(db_session, "prospecting")
    await db_session.commit()

    async def full(*_args, **_kwargs):
        return "This week's MoltSets budget is used up."

    monkeypatch.setattr(guards, "out_of_room", full)
    with pytest.raises(Conflict, match="budget"):
        await more_contacts.ask(db_session, ae, account_id, NOW)


# ── 51.5: Not a fit ──────────────────────────────────────────────────────────


async def test_not_a_fit_rejects_its_prospects_takes_them_out_of_every_queue_and_an_admin_undoes_exactly_that(db_session, api):
    admin = await make_user(db_session, role="admin")
    reviewer = await make_user(db_session, role="sdr")
    rep = await make_user(db_session, role="ae")
    from gtm.platform.identity import UserPermissionRecord

    db_session.add(UserPermissionRecord(user_id=reviewer, capability="review_sales_sourcing", allowed=True))
    account = await make_account(db_session, name="HPE", domain="hpe.example")
    waiting = await make_prospect(db_session, account, prospect_status="pending_review")
    ready = await make_prospect(db_session, account, prospect_status="ready")
    theirs = await make_prospect(db_session, account, prospect_status="rejected", rejected_reason="Left the company")
    live = await make_account(db_session, name="Livedeal", domain="livedeal.example")
    await make_deal(db_session, live, stage="demo_done")
    row = backlog_row("hpe.example", account)
    db_session.add(row)
    await db_session.commit()

    refused = await api.post("/api/v2/accounts/not-a-fit", json={"ids": [str(account)], "reason": "Too big for us"}, headers=bearer(token_for(rep, "ae")))
    assert refused.status_code == 403
    done = await api.post("/api/v2/accounts/not-a-fit", json={"ids": [str(account), str(live)], "reason": "Too big for us"}, headers=bearer(token_for(reviewer, "sdr")))
    assert done.status_code == 200
    body = done.json()
    assert (body["changed"], body["prospects_rejected"]) == (1, 2) and body["skipped"][0]["company"] == "Livedeal"
    db_session.expire_all()
    assert (await db_session.get(ProspectRecord, waiting)).rejected_reason == "Account not a fit: Too big for us"
    assert (await backlog.list_backlog(db_session, "sales", "unassigned", "rank", None, 50, 0, NOW.date()))[1] == 0
    assert (await backlog.overview(db_session, "sales", NOW.date())).unassigned == 0
    icp = (await api.get(f"/api/v2/accounts/{account}/icp", headers=bearer(token_for(rep, "ae")))).json()
    assert icp["not_a_fit"] and icp["not_a_fit_reason"] == "Too big for us"

    assert (await api.post(f"/api/v2/accounts/{account}/not-a-fit/undo", headers=bearer(token_for(reviewer, "sdr")))).status_code == 403
    undone = await api.post(f"/api/v2/accounts/{account}/not-a-fit/undo", headers=bearer(token_for(admin, "admin")))
    assert undone.status_code == 200 and undone.json() == {"prospects_restored": 2}
    db_session.expire_all()
    assert (await db_session.get(ProspectRecord, waiting)).prospect_status == "pending_review"
    assert (await db_session.get(ProspectRecord, ready)).prospect_status == "ready"
    still = await db_session.get(ProspectRecord, theirs)
    assert (still.prospect_status, still.rejected_reason) == ("rejected", "Left the company")
    assert (await db_session.get(AccountRecord, account)).account_status is None
    assert await not_a_fit.open_record(db_session, account) is None


async def test_an_admin_or_annie_sets_the_verdict_by_hand(db_session, api):
    rep = await make_user(db_session, role="ae")
    admin = await make_user(db_session, role="admin")
    account = await make_account(db_session, name="Newco", icp_check="needed")
    await db_session.commit()
    body = {"verdict": "Needs review", "motion": "M2", "tier": "C", "reason": "Borderline"}
    assert (await api.post(f"/api/v2/accounts/{account}/icp", json=body, headers=bearer(token_for(rep, "ae")))).status_code == 403
    done = await api.post(f"/api/v2/accounts/{account}/icp", json=body, headers=bearer(token_for(admin, "admin")))
    assert done.status_code == 200 and done.json()["gated"] is False and done.json()["verdict"] == "Needs review"
