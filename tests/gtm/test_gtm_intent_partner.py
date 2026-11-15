"""Partner intent runner: off by default, partner rows go to partner.intent, results take the intent path, marketing notes only for partner items."""
from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import select

from gtm.modules.intent import schedule
from gtm.modules.intent.models import IntentSignalRecord, IntentWatchRecord
from gtm.modules.intent.payload import marketing_notes
from gtm.modules.intent.vocabulary import DEFAULT_INTENT, SLOTS
from gtm.modules.sourcing import runs
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.sourcing_helpers import FakeStudio

NOW = datetime(2026, 11, 15, 12, 0)



def test_defaults_are_off_and_capped():
    assert DEFAULT_INTENT["partner_intent_enabled"] is False and DEFAULT_INTENT["partner_nightly_cap"] == 40
    assert SLOTS == {"sales": "intent.tracking", "partner": "partner.intent"}


def test_marketing_notes_are_plain_lines_newest_five_and_skip_checked():
    def sig(n, created, source="marketing"):
        return IntentSignalRecord(source=source, type="lead_form_filled", strength="strong", date="2026-11-14", created_at=created, extra={"marketing": {"asset": f"Guide {n}", "campaign": "Q4"}})

    signals = [sig(i, datetime(2026, 11, 14, 10, i)) for i in range(7)] + [sig(99, datetime(2026, 11, 14, 10, 30), source="salesnav")]
    lines = marketing_notes(signals, since=datetime(2026, 11, 14, 10, 1))
    assert len(lines) == 5 and lines[0] == "Marketing: lead form filled 'Guide 2' (campaign Q4), strong, 2026-11-14"
    assert marketing_notes([sig(1, NOW)], since=NOW) == []


async def test_partner_runs_end_through_the_intent_results_path():
    # The slot dispatch is the one thing that would silently misread a partner run as sourcing research.
    assert "partner.intent" in runs.INTENT_SLOTS.values()


@pytest.fixture
def studio() -> FakeStudio:
    return FakeStudio()


async def test_partner_rows_plan_only_when_switched_on_into_their_own_slot_with_their_own_cap(db_session, studio):
    (await db_session.get(StudioJobSlotRecord, "partner.intent")).enabled = True
    db_session.add_all([IntentWatchRecord(domain=f"p{i}.com", segment="hot", workspace="partner", sweep_state={}) for i in range(3)] + [IntentWatchRecord(domain="s.com", segment="hot", sweep_state={})])
    await db_session.flush()
    settings = {**schedule.settings_of(await sourcing_settings.load(db_session)), "batch_items": 25, "partner_nightly_cap": 2}

    assert await schedule.plan_tonight(db_session, settings, NOW, 3, "partner") == 0  # switch off: nothing partner is checked
    assert await schedule.plan_tonight(db_session, settings, NOW, 3) == 1  # Sales plans its own row only
    sales = (await db_session.scalars(select(StudioRunRecord))).all()
    assert [run.job_slot for run in sales] == ["intent.tracking"]

    assert await schedule.plan_tonight(db_session, {**settings, "partner_intent_enabled": True}, NOW, 3, "partner") == 1
    partner = [run for run in (await db_session.scalars(select(StudioRunRecord))).all() if run.job_slot == "partner.intent"]
    assert len(partner) == 1 and len(partner[0].request["watch_ids"]) == 2  # the cap
    rows = {row.domain: row for row in (await db_session.scalars(select(IntentWatchRecord))).all()}
    assert rows["s.com"].queued_run_id is not None and sum(1 for domain in ("p0.com", "p1.com", "p2.com") if rows[domain].queued_run_id) == 2


async def test_partner_accounts_are_watched_by_partner_rules_and_leave_the_sales_plan(db_session):
    from gtm.modules.accounts.models import CompanyWorkspaceRecord
    from gtm.modules.intent import watchlist
    from tests.gtm.factories import make_account, make_deal, make_user

    owner = await make_user(db_session, role="ae")
    owned = await make_account(db_session, name="Mako", domain="mako.com")
    ownerless = await make_account(db_session, name="Nori", domain="nori.com")
    dnd = await make_account(db_session, name="Dee", domain="dee.com")
    for company, ae, status in ((owned, owner, None), (ownerless, None, None), (dnd, None, "dnd")):
        db_session.add(CompanyWorkspaceRecord(company_id=company, workspace="partner", ae_id=ae, status=status, created_at=NOW, updated_at=NOW))
    await make_deal(db_session, owned, name="Mako - Partnership", stage="p_pilot_live", workspace="partner", stage_entered_at=NOW)
    await db_session.flush()
    # Before: the Sales agent watches all three as plain accounts.
    await watchlist.reconcile(db_session, NOW)
    off = {row.domain: (row.workspace, row.segment) for row in (await db_session.scalars(select(IntentWatchRecord))).all()}
    assert off["nori.com"][0] == "sales" and "mako.com" in off

    row = await sourcing_settings.load(db_session)
    row.intent = {**schedule.settings_of(row), "partner_intent_enabled": True}
    await db_session.flush()
    preview = {item["domain"]: item for item in await watchlist.partner_preview(db_session, NOW)}
    assert preview["nori.com"]["change"] == "moves from Sales" and "dee.com" not in preview
    await watchlist.reconcile(db_session, NOW)
    on = {row.domain: (row.workspace, row.segment) for row in (await db_session.scalars(select(IntentWatchRecord))).all()}
    assert on["mako.com"] == ("partner", "active") and on["nori.com"] == ("partner", "longtail") and on["dee.com"][0] == "sales"  # excluded from partner; Sales rows are left alone
