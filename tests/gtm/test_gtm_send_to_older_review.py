"""Accounts with no AE or SDR go to Annie's queue to be qualified first (Rakesh, 5 Nov), or any list of accounts, or Agency's."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text

from gtm.modules.accounts.models import AccountRecord, CompanyWorkspaceRecord
from gtm.modules.migration import eligibility, older_review
from gtm.modules.sourcing import qualify, returning
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.tools import send_to_older_review as tool
from tests.gtm.factories import make_account, make_deal, make_prospect, make_user
from tests.gtm.test_gtm_migration_older_review import _plan_again, _ready
from tests.gtm.test_gtm_migration_studio import NOW, plan_of, slots_wired, tick  # noqa: F401
from tests.gtm.test_gtm_returning import slot_on


async def _scene(session):
    rep = await make_user(session, role="ae", name="Some Ae")
    plain = await make_account(session, name="Plain Co", domain="plain.com")
    await make_prospect(session, plain, first_name="Ana")
    booked = await make_account(session, name="Booked Co", domain="booked.com")
    await make_deal(session, booked, stage="demo_scheduled")
    owned = await make_account(session, name="Owned Co", domain="owned.com", assigned_to_id=rep)
    cold = await make_account(session, name="Cold Co", domain="cold.com", account_status="cold")
    marketing = await make_account(session, name="Inbound Co", domain="inbound.com", lead_origin="marketing")
    partner = await make_account(session, name="Partner Co", domain="partner.com")
    session.add(CompanyWorkspaceRecord(id=uuid.uuid4(), company_id=partner, workspace="partner", partner_types=[], platforms=[], created_at=NOW, updated_at=NOW))
    sheet = await make_account(session, name="Sheet Co", domain="sheet.com")
    return {"plain": plain, "booked": booked, "owned": owned, "cold": cold, "marketing": marketing, "partner": partner, "sheet": sheet}


async def test_the_no_owner_rule_takes_active_accounts_with_nobody_on_them_and_reports_by_status(db_session):
    admin = await _ready(db_session)
    ids = await _scene(db_session)
    await db_session.commit()
    await tick(db_session)

    lines = await tool.run(db_session, apply=False, rule="no_owner", exclude={ids["sheet"]})
    await db_session.rollback()
    text_ = "\n".join(lines)
    assert "Accounts with no AE or SDR to Annie's Older accounts to review (dry run, nothing changed): 2 to add, 3 left as they are" in lines[0]
    assert "Plain Co" in text_ and "Booked Co" in text_ and "Owned Co" not in text_.split("Left as they are")[0]
    assert "Cold Co: cold, so it isn't an active account" in text_ and "Partner Co: already in Partnerships" in text_ and "Sheet Co: on the exclude list" in text_
    assert "Inbound Co" not in text_.split("Would add")[1].split("Left as they are")[0]
    assert "By status:" in text_ and "A meeting or a deal is already on these (to confirm):" in text_ and "Booked Co: " in text_
    assert await plan_of(db_session, ids["plain"]) is None or (await plan_of(db_session, ids["plain"])).status != eligibility.OLDER

    await tool.run(db_session, apply=True, rule="no_owner", exclude={ids["sheet"]})
    plan = await plan_of(db_session, ids["plain"])
    assert plan.status == eligibility.OLDER and plan.detail["note"] == tool.NO_OWNER_NOTE and plan.owner_id is None
    listing = await older_review.listing(db_session, admin, NOW.date())
    assert {item.company: item.note for item in listing.items if item.company_id in (ids["plain"], ids["booked"])} == {"Plain Co": tool.NO_OWNER_NOTE, "Booked Co": tool.NO_OWNER_NOTE}
    # The note goes once someone is on it.
    rep = await make_user(db_session, role="ae", name="Assigned Ae")
    await db_session.execute(text("UPDATE companies SET assigned_to_id = :a WHERE id = :c"), {"a": rep, "c": ids["plain"]})
    await db_session.commit()
    listing = await older_review.listing(db_session, admin, NOW.date())
    assert [item.note for item in listing.items if item.company_id == ids["plain"]] == [None]
    # And planning leaves them in the queue.
    await _plan_again(db_session)
    assert (await plan_of(db_session, ids["booked"])).status == eligibility.OLDER

    again = await tool.run(db_session, apply=True, rule="no_owner", exclude={ids["sheet"]})
    assert "already in Annie's queue" in "\n".join(again)


async def test_they_are_recorded_as_returning_so_the_qualifier_takes_them_within_the_cap_once_it_is_set_up(db_session):
    admin = await _ready(db_session)
    ids = await _scene(db_session)
    await db_session.commit()
    await tick(db_session)
    await tool.run(db_session, apply=True, rule="no_owner", exclude={ids["sheet"]})

    # No slot yet: recorded, but nothing is sent, nothing gated, and the daily scan adds no second return.
    rows = (await db_session.scalars(select(returning.AccountReturnRecord))).all()
    assert {row.company_id for row in rows} == {ids["plain"], ids["booked"]} and {row.status for row in rows} == {returning.WAITING}
    assert await returning.send_due(db_session, NOW) == 0 and await returning.scan(db_session, NOW) == 0
    # The qualifier is set up: the next send takes them, up to the cap.
    await slot_on(db_session)
    assert await returning.send_due(db_session, NOW, cap=1) == 1 and await returning.send_due(db_session, NOW, cap=1) == 0
    assert await returning.scan(db_session, NOW) == 0
    await qualify.plan(db_session, NOW, allowed=True)
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == returning.SLOT))
    assert len((await qualify.build(db_session, run))["accounts"]) == 1
    tags = [item.requalify.status for item in (await older_review.listing(db_session, admin, NOW.date())).items if item.requalify]
    assert tags == ["checking"]


async def test_a_list_of_ids_works_and_a_wrong_id_stops_the_run(db_session):
    await _ready(db_session)
    ids = await _scene(db_session)
    await db_session.commit()
    await tick(db_session)

    lines = await tool.run(db_session, apply=False, ids=[ids["plain"], ids["owned"]], note="Check the fit")
    assert "Those accounts to Annie's Older accounts to review (dry run, nothing changed): 2 to add" in lines[0]
    assert tool.ids_of(f"{ids['plain']}, {ids['owned']}") == [ids["plain"], ids["owned"]]
    with pytest.raises(tool.Stop, match="aren't live accounts"):
        await tool.run(db_session, apply=False, ids=[ids["plain"], uuid.uuid4()])
    with pytest.raises(tool.Stop, match="Not a company id"):
        tool.ids_of("not-an-id")
    with pytest.raises(tool.Stop, match="Say which accounts"):
        await tool.run(db_session, apply=False)
    await tool.run(db_session, apply=True, ids=[ids["plain"]], note="Check the fit")
    assert (await plan_of(db_session, ids["plain"])).detail["note"] == "Check the fit"
    assert (await db_session.get(AccountRecord, ids["owned"])).assigned_to_id is not None
