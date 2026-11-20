"""R24 part A: an account's motion has one writer (accounts/motion.set_motion), a person's change stays, and the backfill follows one rule."""
from __future__ import annotations

import uuid
from datetime import datetime

import pytest
from sqlalchemy import select

from gtm.modules.accounts import motion as account_motion
from gtm.modules.accounts import service as accounts_service
from gtm.modules.accounts.models import AccountMotionChange, AccountRecord, CompanyWorkspaceRecord
from gtm.modules.sourcing import review
from gtm.modules.sourcing.models import ReviewCommentRecord, SourcingAccountRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.tools import backfill_account_motion as backfill
from tests.gtm.factories import make_account, make_user

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 11, 15, 10, 0)


async def company(session, **columns) -> AccountRecord:
    account_id = await make_account(session, **columns)
    await session.flush()
    found = await session.get(AccountRecord, account_id, populate_existing=True)
    assert found is not None
    return found


async def partner_row(session, account: AccountRecord, motion: str | None = None) -> CompanyWorkspaceRecord:
    row = CompanyWorkspaceRecord(id=uuid.uuid4(), company_id=account.id, workspace="partner", motion=motion, partner_types=[], platforms=[], created_at=NOW, updated_at=NOW)
    session.add(row)
    await session.flush()
    return row


def sourcing_row(account: AccountRecord, *, motion: str = "M2", section: str = "sales", status: str = "pending_review", **columns) -> SourcingAccountRecord:
    return SourcingAccountRecord(section=section, motion=motion, domain=account.domain, company_name=account.name, status=status, company_id=account.id, research={}, research_history=[], routing_notes=[], review_loop_state="none", **columns)


async def history(session, account: AccountRecord) -> list[AccountMotionChange]:
    return list((await session.scalars(select(AccountMotionChange).where(AccountMotionChange.company_id == account.id).order_by(AccountMotionChange.changed_at))).all())


async def test_a_person_sets_a_sales_motion_with_history_and_it_is_theirs(db_session):
    ana = await make_user(db_session)
    account = await company(db_session)
    result = await account_motion.set_motion(db_session, account, "sales", "M1", ana, "AE call", now=NOW)
    assert (result.outcome, result.before, result.after) == ("set", None, "M1")
    assert (account.motion, account.motion_set_by_id, account.icp_motion) == ("M1", ana, None)
    [line] = await history(db_session, account)
    assert (line.workspace, line.from_motion, line.to_motion, line.changed_by_id, line.reason) == ("sales", None, "M1", ana, "AE call")
    assert account_motion.effective(account, "sales") == "M1"


async def test_a_motion_must_belong_to_the_workspace_for_a_person(db_session):
    ana = await make_user(db_session)
    account = await company(db_session)
    await partner_row(db_session, account)
    with pytest.raises(Unprocessable):
        await account_motion.set_motion(db_session, account, "sales", "M3", ana, None)
    with pytest.raises(Unprocessable):
        await account_motion.set_motion(db_session, account, "partner", "M1", ana, None)
    assert account.motion is None and await history(db_session, account) == []


async def test_a_company_in_both_workspaces_has_a_motion_in_each(db_session):
    ana = await make_user(db_session)
    account = await company(db_session)
    row = await partner_row(db_session, account)
    await account_motion.set_motion(db_session, account, "sales", "M2", ana, None, now=NOW)
    await account_motion.set_motion(db_session, account, "partner", "M5", ana, None, now=NOW)
    assert (account_motion.effective(account, "sales"), account_motion.effective(account, "partner", row)) == ("M2", "M5")
    assert {line.workspace for line in await history(db_session, account)} == {"sales", "partner"}


async def test_a_machine_fills_an_empty_motion_and_follows_an_earlier_machine(db_session):
    ana = await make_user(db_session)
    account = await company(db_session)
    assert (await account_motion.set_motion(db_session, account, "sales", "M1", ana, "Approve", machine=True, now=NOW)).outcome == "set"
    assert account.motion_set_by_id is None
    assert (await account_motion.set_motion(db_session, account, "sales", "M2", ana, "Approve again", machine=True, now=NOW)).outcome == "set"
    assert (await account_motion.set_motion(db_session, account, "sales", "M2", ana, "Approve again", machine=True, now=NOW)).outcome == "unchanged"
    assert [(line.from_motion, line.to_motion, line.changed_by_id) for line in await history(db_session, account)] == [(None, "M1", None), ("M1", "M2", None)]


async def test_a_persons_change_stays_and_the_machine_leaves_a_note_on_the_sourcing_row(db_session):
    ana = await make_user(db_session)
    account = await company(db_session)
    row = sourcing_row(account, motion="M4")
    db_session.add(row)
    await db_session.flush()
    await account_motion.set_motion(db_session, account, "sales", "M1", ana, "AE call", now=NOW)
    result = await account_motion.set_motion(db_session, account, "sales", "M4", ana, "Approve", machine=True, note_on=row, now=NOW)
    assert (result.outcome, account.motion, account.motion_set_by_id) == ("kept", "M1", ana)
    [note] = (await db_session.scalars(select(ReviewCommentRecord).where(ReviewCommentRecord.sourcing_account_id == row.id))).all()
    assert note.purpose == "note" and "M1 Enterprise" in (note.text or "") and "M4 Support automation" in (note.text or "")
    assert len(await history(db_session, account)) == 1


async def test_a_machine_never_fails_on_a_motion_the_workspace_does_not_take(db_session):
    account = await company(db_session)
    assert (await account_motion.set_motion(db_session, account, "sales", "M3", None, None, machine=True)).outcome == "invalid"
    assert (await account_motion.set_motion(db_session, account, "partner", "M3", None, None, machine=True)).outcome == "invalid"  # no partner row
    assert account.motion is None and await history(db_session, account) == []


async def test_a_partner_motion_a_person_set_stays_too(db_session):
    ana = await make_user(db_session)
    account = await company(db_session)
    row = await partner_row(db_session, account)
    await account_motion.set_motion(db_session, account, "partner", "M5", ana, None, now=NOW)
    assert (await account_motion.set_motion(db_session, account, "partner", "M3", None, None, machine=True)).outcome == "kept"
    assert row.motion == "M5"


async def test_approve_carries_the_rows_motion_to_the_account_unless_a_person_set_one(db_session):
    reviewer = await make_user(db_session, role="admin")
    ana = await make_user(db_session)
    fresh, decided = await company(db_session, name="Fresh"), await company(db_session, name="Decided")
    one, two = sourcing_row(fresh, motion="M2"), sourcing_row(decided, motion="M4")
    db_session.add_all([one, two])
    await db_session.flush()
    await account_motion.set_motion(db_session, decided, "sales", "M1", ana, None, now=NOW)
    outcome = await review.approve(db_session, reviewer, {"sales"}, [one.id, two.id], NOW)
    assert outcome.changed == 2
    await db_session.refresh(fresh)
    await db_session.refresh(decided)
    assert (fresh.motion, fresh.motion_set_by_id, decided.motion) == ("M2", None, "M1")


async def test_only_an_admin_or_the_accounts_ae_changes_its_motion(db_session):
    ae, other = await make_user(db_session), await make_user(db_session)
    admin = await make_user(db_session, role="admin")
    account = await company(db_session, assigned_to_id=ae)
    as_user = lambda user_id, role: Actor(user_id=user_id, email="x@beacon.test", name="X", role=role)  # noqa: E731
    with pytest.raises(Forbidden):
        await accounts_service.change_motion(db_session, as_user(other, "ae"), account.id, "M2", None)
    detail = await accounts_service.change_motion(db_session, as_user(ae, "ae"), account.id, "M2", "mine")
    assert (detail.motion, detail.motion_label) == ("M2", "M2 Mid-market & SMB")
    assert (await accounts_service.change_motion(db_session, as_user(admin, "admin"), account.id, "M1", None)).motion == "M1"


def facts(workspace: str = "sales", **values) -> backfill.Facts:
    return backfill.Facts(company_id="c", name="Acme", domain="acme.example", workspace=workspace, **values)


async def test_the_backfill_rule_first_valid_answer_wins():
    assert backfill.decide(facts(sourcing_row="M2", companies_motion="M1", icp_motion="M4")).rule == "sourcing_row"
    got = backfill.decide(facts(sourcing_row="M3", companies_motion="M1", icp_motion="M4"))  # a partner motion on the sales side isn't valid
    assert (got.motion, got.rule, got.conflicts) == ("M1", "companies_motion", ["icp_motion says M4"])
    assert backfill.decide(facts(icp_motion="M2")).rule == "icp_motion"
    assert backfill.decide(facts(icp_motion="M1", workspace="partner")).motion is None  # M1 is no partner motion: stays unset, listed
    assert backfill.decide(facts(workspace="partner", partner_row="M5")).rule == "partner_row"
    assert (backfill.decide(facts()).motion, backfill.decide(facts()).rule) == (None, "unset")


async def test_the_backfill_reads_the_database_writes_a_sheet_and_the_apply_keeps_a_persons_value(db_session, tmp_path):
    ana = await make_user(db_session)
    approved, icp_only, nothing, decided = [await company(db_session, name=n) for n in ("Approved", "IcpOnly", "Nothing", "Decided")]
    icp_only.icp_motion = "M4"
    db_session.add_all([sourcing_row(approved, motion="M2", status="approved"), sourcing_row(decided, motion="M4", status="assigned"), sourcing_row(nothing, motion="M1", status="pending_review"), sourcing_row(nothing, motion="M1", status="approved", is_test=True)])
    await db_session.flush()
    await account_motion.set_motion(db_session, decided, "sales", "M1", ana, None, now=NOW)
    decisions = {d.facts.name: d for d in map(backfill.decide, await backfill.gather(db_session)) if d.facts.name in {"Approved", "IcpOnly", "Nothing", "Decided"}}
    assert [(name, d.motion, d.rule) for name, d in sorted(decisions.items())] == [("Approved", "M2", "sourcing_row"), ("Decided", "M4", "sourcing_row"), ("IcpOnly", "M4", "icp_motion"), ("Nothing", None, "unset")]
    assert any("a person set M1" in c for c in decisions["Decided"].conflicts)
    path = tmp_path / "dry.xlsx"
    backfill.write_sheet(list(decisions.values()), str(path))
    assert path.exists()
    done = await backfill.apply(db_session, list(decisions.values()))
    assert (done["set"], done["kept"]) == (2, 1)
    for item in (approved, icp_only, decided):
        await db_session.refresh(item)
    assert (approved.motion, icp_only.motion, decided.motion, icp_only.icp_motion) == ("M2", "M4", "M1", "M4")


async def test_the_backfill_apply_is_refused_without_rakeshs_word(tmp_path):
    with pytest.raises(SystemExit):
        backfill.parse(["--out", str(tmp_path / "x.xlsx"), "--apply"])
    assert backfill.parse(["--out", "x.xlsx"]).apply is False
    assert backfill.parse(["--out", "x.xlsx", "--apply", "--i-have-rakeshs-word"]).apply is True


async def test_the_numbers_rule_gives_m1_or_m2_from_what_the_crm_knows_and_never_m4():
    big = backfill.decide(facts(employees=800, revenue_usd=120_000_000))
    assert (big.motion, big.rule) == ("M1", "numbers")
    assert backfill.decide(facts(employees=800, funding_usd=60_000_000)).motion == "M1"  # the money bar is revenue or funding
    assert backfill.decide(facts(employees=120, revenue_usd=900_000_000)).motion == "M2"  # under 500 employees
    assert backfill.decide(facts(employees=800, revenue_usd=20_000_000)).motion == "M2"  # revenue known and under the bar
    assert backfill.decide(facts(employees=120)).motion == "M2"
    # A figure that is missing is a reason, not a guess.
    no_staff = backfill.decide(facts(revenue_usd=120_000_000))
    assert (no_staff.motion, no_staff.rule) == (None, "unset") and "employee count" in no_staff.reason
    no_money = backfill.decide(facts(employees=800))
    assert no_money.motion is None and "no revenue or funding" in no_money.reason
    # A partner motion on the sales side is listed with that reason; the numbers rule only fills when nothing valid says a motion.
    told = backfill.decide(facts(icp_motion="M3"))
    assert told.motion is None and "icp_motion is M3, a partner motion" in told.reason
    assert backfill.decide(facts(icp_motion="M4", employees=800, revenue_usd=120_000_000)).rule == "icp_motion"
    assert backfill.decide(facts(workspace="partner", employees=800, revenue_usd=120_000_000)).motion is None  # Partnerships never takes it from numbers


async def test_accepting_gives_an_account_with_no_motion_the_respective_one_and_never_overwrites(db_session):
    ana = await make_user(db_session)
    # In order: the offered one (the sourcing row's or the lead's), the verdict's, then the numbers; each as a machine's value with history.
    offered = await company(db_session, name="Offered", icp_motion="M4", employee_count=900)
    got, note = await account_motion.fill_if_empty(db_session, offered, offered="M2", by=ana, why="market research", now=NOW)
    assert (got.outcome, offered.motion, offered.motion_set_by_id, note) == ("set", "M2", None, "")
    assert (await history(db_session, offered))[-1].reason == "Accepted from market research: the sourcing result"
    verdict = await company(db_session, name="Verdict", icp_motion="M4")
    assert (await account_motion.fill_if_empty(db_session, verdict, offered=None, by=ana, why="a marketing lead", now=NOW))[0].after == "M4"
    big = await company(db_session, name="Big", employee_count=900, arr_estimate=120_000_000)
    assert (await account_motion.fill_if_empty(db_session, big, offered=None, by=ana, why="a marketing lead", now=NOW))[0].after == "M1"
    small = await company(db_session, name="Small", employee_count=80)
    assert (await account_motion.fill_if_empty(db_session, small, offered="M3", by=ana, why="a marketing lead", now=NOW))[0].after == "M2"  # M3 is no Sales motion: the numbers say
    # Nothing settles it: stays empty, and the note says why (it also shows on the backfill's Unset list).
    unknown = await company(db_session, name="Unknown")
    change, note = await account_motion.fill_if_empty(db_session, unknown, offered=None, by=ana, why="a marketing lead", now=NOW)
    assert change is None and unknown.motion is None and "No employee count" in note and await history(db_session, unknown) == []
    # An existing motion is never overwritten: a person's, or an earlier machine's.
    theirs = await company(db_session, name="Theirs", employee_count=900, arr_estimate=120_000_000)
    await account_motion.set_motion(db_session, theirs, "sales", "M4", ana, "AE call", now=NOW)
    assert (await account_motion.fill_if_empty(db_session, theirs, offered="M2", by=ana, why="market research", now=NOW))[0] is None
    earlier = await company(db_session, name="Earlier")
    await account_motion.set_motion(db_session, earlier, "sales", "M1", None, "Backfill", machine=True, now=NOW)
    assert (await account_motion.fill_if_empty(db_session, earlier, offered="M2", by=ana, why="market research", now=NOW))[0] is None
    assert (theirs.motion, theirs.motion_set_by_id, earlier.motion, len(await history(db_session, theirs)), len(await history(db_session, earlier))) == ("M4", ana, "M1", 1, 1)


async def test_market_research_approve_fills_a_row_with_no_motion_from_the_verdict_or_numbers(db_session):
    reviewer = await make_user(db_session, role="admin")
    verdict = await company(db_session, name="ByVerdict", icp_motion="M1")
    numbers = await company(db_session, name="ByNumbers", employee_count=60)
    unsettled = await company(db_session, name="Unsettled")
    partner = await company(db_session, name="PartnerSide", employee_count=60)
    # A row always names a motion; one that is no Sales motion (M3) settles nothing, so the verdict and the numbers decide.
    rows = [sourcing_row(verdict, motion="M3"), sourcing_row(numbers, motion="M3"), sourcing_row(unsettled, motion="M3"), sourcing_row(partner, motion="M3", section="partner")]
    db_session.add_all(rows)
    await db_session.flush()
    outcome = await review.approve(db_session, reviewer, {"sales", "partner"}, [r.id for r in rows], NOW)
    assert outcome.changed >= 3, outcome.skipped
    for account in (verdict, numbers, unsettled, partner):
        await db_session.refresh(account)
    assert (verdict.motion, numbers.motion, unsettled.motion, partner.motion) == ("M1", "M2", None, None)  # Partnerships rows are not touched here
    notes = (await db_session.scalars(select(ReviewCommentRecord.text).where(ReviewCommentRecord.sourcing_account_id == rows[2].id))).all()
    assert any("Motion left empty" in text for text in notes)


async def test_accepting_a_marketing_lead_fills_its_sales_account_and_keeps_an_existing_motion(db_session):
    from gtm.modules.intake import service as intake_service
    from gtm.modules.intake.schemas import Decision
    from tests.gtm.test_gtm_lead_automation import _lead

    admin = await make_user(db_session, role="admin")
    actor = Actor(user_id=admin, email="a@beacon.li", name="Annie", role="admin")
    empty = await company(db_session, name="Empty", employee_count=900, arr_estimate=120_000_000)
    held = await company(db_session, name="Held", employee_count=900, arr_estimate=120_000_000)
    await account_motion.set_motion(db_session, held, "sales", "M4", admin, "AE call", now=NOW)
    first, second = await _lead(db_session, "a@empty.example", domain="empty.example"), await _lead(db_session, "b@held.example", domain="held.example")
    first.side = second.side = "sales"
    await db_session.commit()
    await intake_service.decide(db_session, actor, first.id, Decision(status="accepted", account_id=empty.id))
    await intake_service.decide(db_session, actor, second.id, Decision(status="accepted", account_id=held.id))
    await db_session.refresh(empty)
    await db_session.refresh(held)
    assert (empty.motion, empty.motion_set_by_id, held.motion, held.motion_set_by_id) == ("M1", None, "M4", admin)


async def test_a_verdict_with_a_motion_also_sets_the_accounts_motion_when_it_has_none(db_session):
    from gtm.modules.accounts import icp_verdict

    ana = await make_user(db_session)

    async def verdict(account, motion):
        await icp_verdict.set_verdict(db_session, account, "Target", motion=motion, tier="A", reason=None, by=ana, now=NOW)

    empty = await company(db_session, name="Empty")
    await verdict(empty, "M1")
    assert (empty.icp_motion, empty.motion, empty.motion_set_by_id) == ("M1", "M1", None)  # the verdict's opinion and, now, the filter's value
    line = (await history(db_session, empty))[-1]
    assert (line.to_motion, line.changed_by_id, line.reason) == ("M1", None, "Copied from the ICP verdict: its motion")
    # Never over an existing motion: a person's or an earlier machine's. The verdict's own opinion is still stored.
    theirs = await company(db_session, name="Theirs")
    await account_motion.set_motion(db_session, theirs, "sales", "M4", ana, "AE call", now=NOW)
    await verdict(theirs, "M2")
    machine = await company(db_session, name="Machine")
    await account_motion.set_motion(db_session, machine, "sales", "M1", None, "Backfill", machine=True, now=NOW)
    await verdict(machine, "M2")
    assert (theirs.motion, theirs.motion_set_by_id, theirs.icp_motion, machine.motion, machine.icp_motion) == ("M4", ana, "M2", "M1", "M2")
    assert len(await history(db_session, theirs)) == 1 and len(await history(db_session, machine)) == 1
    # A partner motion or no motion in the verdict writes nothing to the account's motion (the numbers rule is for accepts and the backfill).
    odd, none = await company(db_session, name="Odd", employee_count=900, arr_estimate=120_000_000), await company(db_session, name="None", employee_count=900, arr_estimate=120_000_000)
    await verdict(odd, "M3")
    await verdict(none, None)
    assert (odd.motion, none.motion) == (None, None)
    # Partnerships parity: a company only Partnerships works (a partner row, no sales AE or SDR, no sales deal) gets no Sales motion; one Sales works too does.
    partner_only = await company(db_session, name="PartnerOnly")
    await partner_row(db_session, partner_only)
    both = await company(db_session, name="Both", assigned_to_id=ana)
    await partner_row(db_session, both)
    await verdict(partner_only, "M2")
    await verdict(both, "M2")
    assert (partner_only.motion, both.motion) == (None, "M2")


async def test_a_failing_partner_only_check_skips_the_copy_and_leaves_the_verdict_saved(db_session, monkeypatch):
    from sqlalchemy import column, table

    from gtm.modules.accounts import icp_verdict, partner_only

    ana = await make_user(db_session)
    account = await company(db_session, name="Check Fails")
    # A query the database refuses (no such table): the transaction would be unusable afterwards without a savepoint around it.
    monkeypatch.setattr(partner_only, "partner_only_ids", lambda: select(column("id")).select_from(table("no_such_table")))
    await icp_verdict.set_verdict(db_session, account, "Target", motion="M1", tier="A", reason=None, by=ana, now=NOW)
    assert (account.icp_verdict, account.icp_motion, account.motion) == ("Target", "M1", None)  # the verdict stands, the copy was skipped
    await db_session.commit()  # the transaction is still good
    assert (await db_session.scalar(select(AccountRecord.icp_motion).where(AccountRecord.id == account.id))) == "M1"
