"""What research is told to skip, and the gate every researched account passes (spec 5.2)."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import update

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.sourcing import known
from gtm.modules.sourcing.dedupe import Dropped, Gate, Passed
from gtm.modules.sourcing.models import SourcingAccountRecord, SourcingOtherRecord
from gtm.modules.sourcing.names import domain_label, near_match, normalize_name, root_domain
from tests.gtm.factories import make_account, make_deal

TODAY = date(2026, 10, 30)


def days_ago(days: int) -> datetime:
    return datetime(2026, 10, 30, 12) - timedelta(days=days)


async def add_aliases(session, company: uuid.UUID, *domains: str) -> None:
    await session.execute(update(AccountRecord).where(AccountRecord.id == company).values(additional_domains=list(domains)))


def queue_row(domain: str, **columns) -> SourcingAccountRecord:
    values = {"section": "sales", "motion": "M1", "company_name": domain.split(".")[0].title(), "status": "pending_review", "research": {}, "research_history": [], "routing_notes": [], **columns}
    return SourcingAccountRecord(domain=domain, **values)


@pytest.mark.parametrize(
    ("value", "root"),
    [
        ("https://www.Acme.com/about?x=1", "acme.com"),
        ("app.eu.acme.com", "acme.com"),
        ("www.acme.co.uk", "acme.co.uk"),
        ("hrone.cloud", "hrone.cloud"),
        ("acme.unknown", ""),
        ("98364117736", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_root_domain(value, root):
    assert root_domain(value) == root


@pytest.mark.parametrize(
    ("value", "name"),
    [("Acme, Inc.", "acme"), ("Marg ERP Pvt Ltd", "marg erp"), ("Syndigo LLC", "syndigo"), ("Labs AI", "labs ai"), ("  HROne Technologies ", "hrone")],
)
def test_normalize_name(value, name):
    assert normalize_name(value) == name


def test_near_match_needs_a_real_overlap():
    assert near_match("clari", "clarivate")
    assert near_match("clarivate", "clari")
    assert not near_match("clari", "clari")  # An exact match is the gate's other rule.
    assert not near_match("go", "google")  # Too short to mean anything.
    assert not near_match("", "acme")


def test_domain_label():
    assert domain_label("hrone.cloud") == "hrone"
    assert domain_label("hrone.co.uk") == "hrone"


async def test_every_company_stays_out_even_with_no_deal(db_session):
    # Created by an event import: no deal, no sourcing history, so no window that could ever expire.
    company = await make_account(db_session, name="TSI Booth Co", domain="tsibooth.com", events=["TSI Event"])
    await add_aliases(db_session, company, "tsibooth.io")

    skip = await known.build(db_session, TODAY)

    assert skip.entries["tsibooth.com"].status == "company_record"
    assert "tsibooth.io" in skip.domains
    assert "TSI Booth Co" in skip.company_names


async def test_placeholder_domains_are_never_sent(db_session):
    await make_account(db_session, name="Nameless", domain="nameless.unknown")

    skip = await known.build(db_session, TODAY)

    assert "nameless.unknown" not in skip.domains
    assert "Nameless" in skip.company_names


async def test_deleted_companies_come_out_but_merged_ones_stay(db_session):
    winner = await make_account(db_session, name="Winner", domain="winner.com")
    await make_account(db_session, name="Merged Away", domain="mergedaway.com", deleted_at=datetime(2026, 1, 1), merged_into_id=winner)
    await make_account(db_session, name="Deleted", domain="deletedco.com", deleted_at=datetime(2026, 1, 1))

    skip = await known.build(db_session, TODAY)

    assert "mergedaway.com" in skip.domains
    assert "deletedco.com" not in skip.domains


@pytest.mark.parametrize(
    ("stage", "age_days", "columns", "returns"),
    [
        ("closed_won", 4000, {}, False),
        ("poc_wip", 4000, {}, False),
        ("reprospect", 4000, {}, False),
        ("churned", 300, {}, False),
        ("churned", 400, {}, True),
        ("not_a_fit", 150, {}, False),
        ("not_a_fit", 200, {}, True),
        ("closed_lost", 150, {}, False),
        ("closed_lost", 200, {}, True),
        ("cold", 60, {}, False),
        ("cold", 120, {}, True),
        ("on_hold", 120, {"revisit_date": date(2026, 12, 1)}, False),
        ("on_hold", 10, {"revisit_date": date(2026, 10, 1)}, True),
        ("on_hold", 60, {}, False),
        ("on_hold", 120, {}, True),
        ("nurture", 4000, {}, False),
        ("nurture", 10, {"revisit_date": date(2026, 10, 1)}, True),
        ("not_a_fit", 4000, {"do_not_target": True, "do_not_target_reason": "Asked us to stop"}, False),
    ],
)
async def test_each_stage_holds_a_company_for_its_window(db_session, stage, age_days, columns, returns):
    company = await make_account(db_session, name="Windowed", domain="windowed.com")
    await make_deal(db_session, company, stage=stage, stage_entered_at=days_ago(age_days), **columns)

    skip = await known.build(db_session, TODAY)

    assert ("windowed.com" not in skip.domains) is returns
    assert ("windowed.com" in skip.returning_domains) is returns
    assert (company in skip.returning_company_ids) is returns


async def test_one_live_deal_holds_a_company_whose_other_deal_expired(db_session):
    company = await make_account(db_session, name="Two Deals", domain="twodeals.com")
    await make_deal(db_session, company, stage="cold", stage_entered_at=days_ago(400))
    await make_deal(db_session, company, stage="demo_done", stage_entered_at=days_ago(2))

    skip = await known.build(db_session, TODAY)

    assert skip.entries["twodeals.com"].status == "demo_done"


async def test_a_company_marked_do_not_target_stays_out_whatever_its_deals_say(db_session):
    company = await make_account(db_session, name="Stop", domain="stopcontact.com", disposition="do_not_target")
    await make_deal(db_session, company, stage="cold", stage_entered_at=days_ago(400))

    skip = await known.build(db_session, TODAY)

    assert skip.entries["stopcontact.com"].status == "do_not_target"


async def test_a_deal_with_no_company_still_names_one(db_session):
    await make_deal(db_session, None, name="Orphan Co - Beacon", stage="demo_done", stage_entered_at=days_ago(1))

    skip = await known.build(db_session, TODAY)

    assert "Orphan Co" in skip.company_names
    assert skip.crm_names["orphan co"].kind == "deal"


async def test_windows_follow_settings(db_session):
    company = await make_account(db_session, name="Cooling", domain="cooling.com")
    await make_deal(db_session, company, stage="cold", stage_entered_at=days_ago(60))
    assert "cooling.com" in (await known.build(db_session, TODAY)).domains

    settings_row = await known.load_settings(db_session)
    settings_row.windows = {**settings_row.windows, "cold": 1}
    await db_session.flush()

    assert "cooling.com" not in (await known.build(db_session, TODAY)).domains


async def test_queue_rows_hold_their_domain_whatever_their_status(db_session):
    db_session.add_all([
        queue_row("pending.com"),
        queue_row("approved.com", status="approved"),
        queue_row("dismissed.com", status="dismissed"),
        queue_row("otherqueue.com", section="partner", motion="M3"),
        queue_row("ignoredlater.com", status="ignored", review_after=date(2027, 1, 1)),
        queue_row("ignoredpast.com", status="ignored", review_after=date(2026, 1, 1)),
        queue_row("testonly.com", is_test=True, run_id="r1"),
    ])  # fmt: skip
    await db_session.flush()

    skip = await known.build(db_session, TODAY)

    assert {"pending.com", "approved.com", "dismissed.com", "otherqueue.com", "ignoredlater.com"} <= set(skip.domains)
    assert "ignoredpast.com" not in skip.domains
    assert "testonly.com" not in skip.domains  # Test runs never touch the skip list.


async def test_others_from_earlier_runs_stay_out(db_session):
    db_session.add(SourcingOtherRecord(domain="ruledout.com", company_name="Ruled Out", verdict="Non-target", research={}))
    await db_session.flush()

    skip = await known.build(db_session, TODAY)

    assert skip.entries["ruledout.com"].status == "other"
    assert "Ruled Out" in skip.company_names


async def test_a_returning_company_ruled_out_again_stays_out(db_session):
    # Otherwise it would be researched, ruled out and researched again every day.
    company = await make_account(db_session, name="Again", domain="again.com")
    await make_deal(db_session, company, stage="cold", stage_entered_at=days_ago(400))
    db_session.add(SourcingOtherRecord(domain="again.com", company_name="Again", verdict="Non-target", research={}))
    await db_session.flush()

    skip = await known.build(db_session, TODAY)

    assert "again.com" in skip.domains
    assert "again.com" not in skip.returning_domains


async def test_a_queue_row_on_an_expired_company_holds_it_by_domain(db_session):
    company = await make_account(db_session, name="Waiting", domain="waiting.com")
    await make_deal(db_session, company, stage="cold", stage_entered_at=days_ago(400))
    db_session.add(queue_row("waiting.com"))
    await db_session.flush()

    skip = await known.build(db_session, TODAY)

    assert "waiting.com" in skip.domains
    assert "waiting.com" not in skip.returning_domains


async def test_gate_drops_exact_matches_and_flags_near_ones(db_session):
    syndigo = await make_account(db_session, name="Syndigo LLC", domain="syndigo.com")
    aliased = await make_account(db_session, name="Yooz", domain="getyooz.com")
    await add_aliases(db_session, aliased, "yooz.net")
    hrone = await make_account(db_session, name="HROne", domain="hrone.com")
    clarivate = await make_account(db_session, name="Clarivate", domain="clarivate.com")
    await make_deal(db_session, None, name="Marg ERP - Beacon", stage="demo_done", stage_entered_at=days_ago(1))
    gate = Gate(await known.build(db_session, TODAY))

    by_domain = gate.check("https://www.syndigo.com/about", "Something Else")
    assert isinstance(by_domain, Dropped) and (by_domain.match, by_domain.matched_id) == ("domain", str(syndigo))
    by_alias = gate.check("yooz.net", "Yooz Group")
    assert isinstance(by_alias, Dropped) and by_alias.matched_id == str(aliased)
    # The same company under another domain, the case that got HROne shortlisted.
    by_name = gate.check("hrone.cloud", "HROne Technologies")
    assert isinstance(by_name, Dropped) and (by_name.match, by_name.matched_id) == ("name", str(hrone))
    by_deal = gate.check("margerp.in", "Marg ERP Pvt Ltd")
    assert isinstance(by_deal, Dropped) and (by_deal.match, by_deal.matched_kind) == ("name", "deal")

    near = gate.check("clari.com", "Clari")
    assert isinstance(near, Passed) and near.possible_duplicate and (near.duplicate_of_id, near.duplicate_of_name) == (clarivate, "Clarivate")
    same_label = gate.check("hrone.ai", "HR One Payroll Cloud")
    assert isinstance(same_label, Passed) and same_label.possible_duplicate and same_label.duplicate_of_id == hrone

    clean = gate.check("brandnewco.com", "Brand New Co")
    assert isinstance(clean, Passed) and not clean.possible_duplicate
    invalid = gate.check("not a domain", "Who")
    assert isinstance(invalid, Dropped) and invalid.reason == "skipped_invalid"


async def test_gate_lets_a_returning_company_back_in_linked_to_its_record(db_session):
    company = await make_account(db_session, name="Comeback", domain="comeback.com")
    await make_deal(db_session, company, stage="not_a_fit", stage_entered_at=days_ago(300))
    gate = Gate(await known.build(db_session, TODAY))

    by_domain = gate.check("comeback.com", "Comeback")
    assert isinstance(by_domain, Passed) and by_domain.returning and by_domain.company_id == company
    by_name = gate.check("comeback.io", "Comeback Inc")
    assert isinstance(by_name, Passed) and by_name.returning and by_name.company_id == company


async def test_known_list_has_the_shape_the_spec_names(db_session):
    await make_account(db_session, name="Shape", domain="shape.com")
    skip = await known.build(db_session, TODAY)
    entry = next(item for item in known.entries_for_api(skip) if item["domain"] == "shape.com")
    assert set(entry) == {"domain", "status", "reason", "status_date", "review_after"}
