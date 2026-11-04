"""Restore on a rejected prospect (admins), and the one-off tool that applies Rakesh's 3 Nov verdict sheet with it."""
from __future__ import annotations

import contextlib
import dataclasses
import json
import uuid
from datetime import date, datetime

import pytest
from sqlalchemy import select, text

from gtm.modules.accounts import not_a_fit
from gtm.modules.accounts.models import AccountRecord, CompanyWorkspaceRecord
from gtm.modules.intent.models import IntentWatchRecord
from gtm.modules.prospects import restore
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioRunRecord
from gtm.platform import workspace
from gtm.platform.errors import Forbidden
from gtm.tools import apply_verdict_sheet as tool
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.test_gtm_prospect_review_before_assign import actor, waiting_ids

NOW = datetime(2026, 11, 4, 17, 0)
REJECTED = {"prospect_status": "rejected", "rejected_reason": "Rakesh verdict (3 Nov): Reject", "prospect_suppressed_until": date(2027, 5, 3)}


async def _admin(session):
    return actor(await make_user(session, role="admin", name="Rakesh"), "admin")


async def _person(session, prospect_id) -> ProspectRecord:
    return await session.get(ProspectRecord, prospect_id, populate_existing=True)


async def _notes(session, prospect_id) -> list[str]:
    return list((await session.execute(text("SELECT content FROM activities WHERE contact_id = :id AND type = 'note' AND source = 'prospect_review'"), {"id": prospect_id})).scalars())


# ── Restore ───────────────────────────────────────────────────────────────────


async def test_restore_puts_them_back_to_waiting_for_their_decider_and_keeps_the_rejection_as_a_note(db_session):
    admin = await _admin(db_session)
    ae = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Ligentia", assigned_to_id=ae)
    person = await make_prospect(db_session, account, **REJECTED)
    result = await restore.restore(db_session, admin, [person], NOW, "Rakesh kept the account")
    assert result.restored == 1 and result.skipped == [] and result.waiting_on_verdict == []
    back = await _person(db_session, person)
    assert (back.prospect_status, back.rejected_reason, back.prospect_suppressed_until) == ("pending_review", None, None)
    assert person in await waiting_ids(db_session, actor(ae))  # spec 51: the account's AE decides them
    [note] = await _notes(db_session, person)
    assert "Rakesh verdict (3 Nov): Reject" in note and "Rakesh kept the account" in note


async def test_a_restored_prospect_found_by_a_retry_stays_with_the_rep_who_asked(db_session):
    admin = await _admin(db_session)
    ae, retrier = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Bmc", assigned_to_id=ae)
    person = await make_prospect(db_session, account, review_owner_id=retrier, **REJECTED)
    await restore.restore(db_session, admin, [person], NOW)
    assert person in await waiting_ids(db_session, actor(retrier, "sdr"))
    assert person not in await waiting_ids(db_session, actor(ae))


async def test_only_admins_restore_and_not_while_viewing_as_someone(db_session, api):
    ae = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Payfit", assigned_to_id=ae)
    person = await make_prospect(db_session, account, **REJECTED)
    with pytest.raises(Forbidden):
        await restore.restore(db_session, actor(ae), [person], NOW)
    viewing = actor(await make_user(db_session, role="admin"), "admin")
    with pytest.raises(Forbidden):
        await restore.restore(db_session, dataclasses.replace(viewing, impersonated_by=uuid.uuid4()), [person], NOW)
    refused = await api.post("/api/v2/prospects/restore", json={"ids": [str(person)]}, headers=bearer(token_for(ae, "ae")))
    assert refused.status_code == 403
    admin = await make_user(db_session, role="admin")
    done = await api.post("/api/v2/prospects/restore", json={"ids": [str(person)], "note": "Kept"}, headers=bearer(token_for(admin, "admin")))
    assert done.status_code == 200 and done.json()["restored"] == 1
    assert (await _person(db_session, person)).prospect_status == "pending_review"


async def test_restore_names_whoever_cant_come_back_and_why(db_session):
    admin = await _admin(db_session)
    account = await make_account(db_session, name="Adherent")
    waiting = await make_prospect(db_session, account, prospect_status="pending_review")
    opted_out = await make_prospect(db_session, account, do_not_contact=True, **REJECTED)
    parked = await make_account(db_session, name="Sky")
    parked_person = await make_prospect(db_session, parked, prospect_status="pending_review")
    await not_a_fit.mark(db_session, await db_session.get(AccountRecord, parked), "Too big", admin.user_id, NOW)
    result = await restore.restore(db_session, admin, [waiting, opted_out, parked_person, uuid.uuid4()], NOW)
    assert result.restored == 0
    reasons = [skip.reason for skip in result.skipped]
    assert reasons[0] == "Already waiting for review." and "not to be contacted" in reasons[1] and "Not a fit" in reasons[2] and "don't exist" in reasons[3]
    assert (await _person(db_session, parked_person)).prospect_status == "rejected"  # undoing Not a fit brings them back, not this


async def test_restore_says_when_the_account_still_waits_for_its_icp_verdict(db_session):
    admin = await _admin(db_session)
    account = await make_account(db_session, name="Gated", icp_check="needed")
    person = await make_prospect(db_session, account, **REJECTED)
    result = await restore.restore(db_session, admin, [person], NOW)
    assert result.restored == 1 and result.waiting_on_verdict == ["Pat Lee"]


# ── The verdict sheet tool ─────────────────────────────────────────────────────


def test_the_committed_sheet_reads_as_rakeshs_verdict():
    rows, unknown = tool.read_sheet(tool.SHEET)
    assert unknown == []
    kinds = {kind: [row for row in rows if row.kind == kind] for kind in (tool.REP, tool.MOVE, tool.PARTNER_RESEARCH, tool.ANNIE, tool.NOT_A_FIT, tool.LEAVE)}
    assert sum(map(len, kinds.values())) == len(rows)
    assert {row.domain for row in kinds[tool.MOVE]} == {
        "cdw.com", "citiustech.com", "coupa.com", "movate.com", "truperformance.us", "yash.com", "aptitudesoftware.com", "burroughs.com", "esgsuccess.com", "riveron.com", "teamsystem.com", "wigmoreit.com", "wissend.com",
    }  # fmt: skip
    assert {row.domain for row in kinds[tool.PARTNER_RESEARCH]} == {"computacenter.com", "swishdata.com"}
    assert {row.domain for row in kinds[tool.ANNIE]} == {"smigov.com", "arburgpincus.com"}
    assert [row.domain for row in kinds[tool.LEAVE]] == ["clear.co"]
    assert "clear.co" not in {row.domain for row in kinds[tool.NOT_A_FIT]} and len(kinds[tool.NOT_A_FIT]) == 50
    [myob] = [row for row in rows if row.domain == "myob.com"]
    assert myob.kind == tool.REP and len(myob.ids) == 9  # Keep and M1 (Rakesh, 20:40)
    assert sum(len(row.ids) for row in rows) == 68  # MYOB's 9 included
    assert {row.domain for row in rows if row.intent} == {"smigov.com", "arburgpincus.com", "computacenter.com", "swishdata.com"}


def _row(kind: str, domain: str, ids=(), intent="", destination="") -> tool.Row:
    return tool.Row("1", domain.split(".")[0].title(), domain, kind, destination or kind, tuple(str(value) for value in ids), intent)


async def _setup(session):
    admin = await _admin(session)
    owner = await make_user(session, role="ae", name="Shahrukh", email="shahruk@beacon.li")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": owner})
    return admin, await tool._partner_owner(session, "shahruk@beacon.li")


async def test_a_rep_queue_row_restores_its_listed_prospects_and_names_what_it_cant(db_session):
    admin, owner = await _setup(db_session)
    account = await make_account(db_session, name="Dfin", domain="dfinsolutions.com")
    other = await make_account(db_session, name="Elsewhere", domain="elsewhere.com")
    mine, theirs = await make_prospect(db_session, account, **REJECTED), await make_prospect(db_session, other, **REJECTED)
    report = tool.Report()
    await tool.apply_row(db_session, _row(tool.REP, "dfinsolutions.com", [mine, theirs, "not-an-id"]), admin, owner, NOW, intent=False, report=report)
    assert report.counts["restored"] == 1 and (await _person(db_session, mine)).prospect_status == "pending_review"
    assert (await _person(db_session, theirs)).prospect_status == "rejected"
    assert any("another account" in line for line in report.problems) and any("not-an-id" in line for line in report.problems)
    again = tool.Report()
    await tool.apply_row(db_session, _row(tool.REP, "dfinsolutions.com", [mine]), admin, owner, NOW, intent=False, report=again)
    assert again.counts == {"restore: already waiting": 1} and again.problems == []  # running it twice changes nothing


async def test_a_keep_m3_row_restores_then_moves_the_account_and_its_people_to_partnerships(db_session):
    admin, owner = await _setup(db_session)
    sales_ae = await make_user(db_session, role="ae", name="Sales AE")
    account = await make_account(db_session, name="Movate", domain="movate.com", assigned_to_id=sales_ae)
    rejected, waiting = await make_prospect(db_session, account, **REJECTED), await make_prospect(db_session, account, prospect_status="pending_review")
    report = tool.Report()
    await tool.apply_row(db_session, _row(tool.MOVE, "movate.com", [rejected]), admin, owner, NOW, intent=False, report=report)
    row = await db_session.scalar(select(CompanyWorkspaceRecord).where(CompanyWorkspaceRecord.company_id == account))
    assert row.workspace == workspace.PARTNER and row.ae_id == owner.id and row.motion == "M3"
    moved = await db_session.get(AccountRecord, account, populate_existing=True)
    assert moved.assigned_to_id is None and moved.sdr_id is None  # only Partnerships works it now
    for person in (rejected, waiting):
        found = await _person(db_session, person)
        assert found.prospect_status == "pending_review" and found.review_owner_id == owner.id
    assert report.counts["moved to Partnerships"] == 1 and report.counts["restored"] == 1
    again = tool.Report()
    await tool.apply_row(db_session, _row(tool.MOVE, "movate.com", [rejected]), admin, owner, NOW, intent=False, report=again)
    assert again.counts["already in Partnerships"] == 1 and "moved to Partnerships" not in again.counts


async def test_a_keep_m3_account_with_a_live_sales_deal_isnt_moved(db_session):
    admin, owner = await _setup(db_session)
    account = await make_account(db_session, name="Cdw", domain="cdw.com")
    await make_deal(db_session, account, stage="demo_done")
    report = tool.Report()
    await tool.apply_row(db_session, _row(tool.MOVE, "cdw.com"), admin, owner, NOW, intent=False, report=report)
    assert await db_session.scalar(select(CompanyWorkspaceRecord).where(CompanyWorkspaceRecord.company_id == account)) is None
    assert any("live sales deal" in line for line in report.problems)


async def test_research_rows_go_to_the_right_queue_reopening_a_closed_row_and_flagging_superlogica(db_session):
    admin, owner = await _setup(db_session)
    smi = await make_account(db_session, name="SMI", domain="smigov.com")
    db_session.add(SourcingAccountRecord(section="sales", motion="M2", domain="smigov.com", company_name="SMI", company_id=smi, status="ignored", ignore_reason="not_a_fit", research={}, research_history=[], routing_notes=[], review_loop_state="none"))
    await db_session.flush()
    report = tool.Report()
    for row in (_row(tool.ANNIE, "smigov.com"), _row(tool.ANNIE, "arburgpincus.com"), _row(tool.PARTNER_RESEARCH, "swishdata.com")):
        await tool.apply_row(db_session, row, admin, owner, NOW, intent=False, report=report)
    rows = {(found.section, found.domain): found for found in (await db_session.scalars(select(SourcingAccountRecord).where(SourcingAccountRecord.domain.in_(("smigov.com", "arburgpincus.com", "swishdata.com"))))).all()}
    assert rows[("sales", "smigov.com")].status == "pending_review" and rows[("sales", "smigov.com")].ignore_reason is None and rows[("sales", "smigov.com")].motion == "M2"
    assert rows[("sales", "arburgpincus.com")].status == "pending_review"
    assert rows[("partner", "swishdata.com")].status == "pending_review" and rows[("partner", "swishdata.com")].motion == "M3"
    assert any("arburgpincus.com" in line and "looks wrong" in line for line in report.problems)
    again = tool.Report()
    await tool.apply_row(db_session, _row(tool.PARTNER_RESEARCH, "swishdata.com"), admin, owner, NOW, intent=False, report=again)
    assert again.counts == {"Partner account research: already waiting": 1}


async def test_reject_rows_are_not_a_fit_with_rakeshs_reason_except_a_live_deal_and_clearco_is_left_alone(db_session):
    admin, owner = await _setup(db_session)
    sky = await make_account(db_session, name="Sky", domain="sky.uk")
    person = await make_prospect(db_session, sky, prospect_status="pending_review")
    busy = await make_account(db_session, name="Gong", domain="gong.io")
    await make_deal(db_session, busy, stage="demo_done")
    clear = await make_account(db_session, name="ClearCo", domain="clear.co")
    report = tool.Report()
    for row in (_row(tool.NOT_A_FIT, "sky.uk"), _row(tool.NOT_A_FIT, "gong.io"), _row(tool.LEAVE, "clear.co")):
        await tool.apply_row(db_session, row, admin, owner, NOW, intent=False, report=report)
    parked = await db_session.get(AccountRecord, sky, populate_existing=True)
    assert parked.account_status == not_a_fit.STATUS and parked.account_status_reason == "Rakesh verdict (3 Nov): Reject"
    assert (await _person(db_session, person)).rejected_reason == not_a_fit.prospect_reason("Rakesh verdict (3 Nov): Reject")
    assert (await db_session.get(AccountRecord, busy, populate_existing=True)).account_status != not_a_fit.STATUS
    assert (await db_session.get(AccountRecord, clear, populate_existing=True)).account_status != not_a_fit.STATUS
    assert any("Gong" in line and "live deal" in line for line in report.problems)
    assert report.counts["Not a fit"] == 1 and report.counts["left alone"] == 1


async def test_intent_checks_start_only_when_asked_and_the_partner_ones_are_skipped(db_session):
    admin, owner = await _setup(db_session)
    await make_account(db_session, name="SMI", domain="smigov.com")
    await make_account(db_session, name="Computacenter", domain="computacenter.com")
    smi, partner = _row(tool.ANNIE, "smigov.com", intent="Yes"), _row(tool.PARTNER_RESEARCH, "computacenter.com", intent="Yes (partner intent)")
    report = tool.Report()
    await tool.apply_row(db_session, smi, admin, owner, NOW, intent=False, report=report)
    assert report.counts["intent checks to start (needs --apply --intent)"] == 1
    assert await db_session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.domain == "smigov.com")) is None
    for row in (smi, partner):
        await tool.apply_row(db_session, row, admin, owner, NOW, intent=True, report=report)
    watch = await db_session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.domain == "smigov.com"))
    sourcing = await db_session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.domain == "smigov.com", SourcingAccountRecord.section == "sales"))
    assert watch.trigger_reason == "manual" and watch.sourcing_account_id == sourcing.id
    assert (await db_session.get(StudioRunRecord, watch.queued_run_id)).status == "queued"
    # Rakesh, 4 Nov: no partner check, though the account still goes to partner account research.
    assert await db_session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.domain == "computacenter.com")) is None
    assert await db_session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.domain == "computacenter.com", SourcingAccountRecord.section == "partner")) is not None
    assert report.counts["intent checks started"] == 1 and report.counts["partner intent skipped"] == 1
    assert any(tool.PARTNER_INTENT_SKIPPED in line for line in report.lines)


async def test_the_dry_run_changes_nothing_and_apply_does_it(db_session, tmp_path):
    await _setup(db_session)
    await make_user(db_session, role="admin", email="boss@beacon.test")
    account = await make_account(db_session, name="Ligentia", domain="ligentia.com")
    person = await make_prospect(db_session, account, **REJECTED)
    await db_session.commit()  # so the dry run's rollback undoes only what it did
    sheet = tmp_path / "sheet.json"
    sheet.write_text(json.dumps({"values": [["#"], ["16", "Ligentia", "ligentia.com", "Keep", "", "Rep queue awaiting review", "0", "1", "", str(person)], ["99", "Nobody", "nobody.example", "Keep", "", "Somewhere new"]]}))
    rows, unknown = tool.read_sheet(sheet)
    assert len(rows) == 1 and unknown == ["Row 99 Nobody: no action for the destination 'Somewhere new'"]

    @contextlib.asynccontextmanager
    async def same_session():
        yield db_session

    dry = await tool.run(same_session, rows, "boss@beacon.test", "shahruk@beacon.li", apply=False, intent=False)
    assert dry.counts["restored"] == 1 and (await _person(db_session, person)).prospect_status == "rejected"
    done = await tool.run(same_session, rows, "boss@beacon.test", "shahruk@beacon.li", apply=True, intent=False)
    assert done.counts["restored"] == 1 and (await _person(db_session, person)).prospect_status == "pending_review"
    assert "Dry run, nothing changed" in tool.render(dry, apply=False, intent=False, unknown=unknown)
    with pytest.raises(SystemExit, match="isn't an admin"):
        await tool.run(same_session, rows, "shahruk@beacon.li", "shahruk@beacon.li", apply=False, intent=False)


async def test_skip_not_a_fit_applies_the_rest_and_a_later_run_without_it_does_only_the_not_a_fit(db_session):
    await _setup(db_session)
    await make_user(db_session, role="admin", email="boss@beacon.test")
    kept = await make_account(db_session, name="Ligentia", domain="ligentia.com")
    person = await make_prospect(db_session, kept, **REJECTED)
    sky = await make_account(db_session, name="Sky", domain="sky.uk")
    await db_session.commit()
    rows = [_row(tool.REP, "ligentia.com", [person]), _row(tool.NOT_A_FIT, "sky.uk"), _row(tool.LEAVE, "clear.co")]

    @contextlib.asynccontextmanager
    async def same_session():
        yield db_session

    first = await tool.run(same_session, rows, "boss@beacon.test", "shahruk@beacon.li", apply=True, intent=False, skip_not_a_fit=True)
    assert first.counts["restored"] == 1 and first.counts["Not a fit: held for a later run (--skip-not-a-fit)"] == 1 and "Not a fit" not in first.counts
    assert (await db_session.get(AccountRecord, sky, populate_existing=True)).account_status != not_a_fit.STATUS
    later = await tool.run(same_session, rows, "boss@beacon.test", "shahruk@beacon.li", apply=True, intent=False)
    assert later.counts["Not a fit"] == 1 and later.counts["restore: already waiting"] == 1 and "restored" not in later.counts
    assert (await db_session.get(AccountRecord, sky, populate_existing=True)).account_status == not_a_fit.STATUS


async def test_intent_only_starts_just_the_listed_domains(db_session):
    await _setup(db_session)
    await make_user(db_session, role="admin", email="boss@beacon.test")
    await make_account(db_session, name="SMI", domain="smigov.com")
    await make_account(db_session, name="Superlogica", domain="arburgpincus.com")
    await db_session.commit()
    rows = [_row(tool.ANNIE, "smigov.com", intent="Yes"), _row(tool.ANNIE, "arburgpincus.com", intent="Yes")]

    @contextlib.asynccontextmanager
    async def same_session():
        yield db_session

    report = await tool.run(same_session, rows, "boss@beacon.test", "shahruk@beacon.li", apply=True, intent=True, intent_only=frozenset({"smigov.com", "typo.example"}))
    watched = set((await db_session.scalars(select(IntentWatchRecord.domain).where(IntentWatchRecord.domain.in_(("smigov.com", "arburgpincus.com"))))).all())
    assert watched == {"smigov.com"}
    assert report.counts["intent checks started"] == 1 and report.counts["intent checks held (not in --intent-only)"] == 1
    assert report.counts["to Annie's account research"] == 2  # the queue move doesn't wait for the domain fix
    assert any("typo.example" in line for line in report.problems)
    assert tool.domains(" SMIGOV.com, ") == frozenset({"smigov.com"})
