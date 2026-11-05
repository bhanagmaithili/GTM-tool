"""Agency's accounts go to Annie's Older accounts to review (Rakesh, 5 Nov), owners unchanged until she assigns."""
from __future__ import annotations

from sqlalchemy import text

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.migration import eligibility, older_review
from gtm.tools import send_agency_to_older_review as agency_tool
from tests.gtm.factories import make_account, make_prospect, make_user
from tests.gtm.test_gtm_migration_older_review import _plan_again, _ready
from tests.gtm.test_gtm_migration_studio import NOW, plan_of, slots_wired, tick  # noqa: F401


async def test_agency_accounts_join_annies_queue_with_a_note_and_stay_through_planning(db_session):
    admin = await _ready(db_session)
    agency = await make_user(db_session, role="agency", name="Agency")
    owned = await make_account(db_session, name="Agency Co", sdr_id=agency)
    await make_prospect(db_session, owned, first_name="Ana")
    other = await make_account(db_session, name="Other Co", assigned_to_id=agency)
    await db_session.commit()
    await tick(db_session)
    await db_session.execute(text("INSERT INTO migration_account_plan (company_id, mode, detail, status, tries, updated_at) VALUES (:c, 'new', '{}', 'older_review', 0, :now)"), {"c": other, "now": NOW})
    await db_session.commit()

    lines = await agency_tool.run(db_session, apply=False)
    await db_session.rollback()
    assert "1 to add, 1 left as they are" in lines[0] and "Agency Co | fill | 1 contacts" in "\n".join(lines) and "Other Co: already in Annie's queue" in "\n".join(lines)
    assert await plan_of(db_session, owned) is None or (await plan_of(db_session, owned)).status != eligibility.OLDER

    await agency_tool.run(db_session, apply=True)
    plan = await plan_of(db_session, owned)
    assert plan.status == eligibility.OLDER and plan.detail["note"] == agency_tool.NOTE
    listing = await older_review.listing(db_session, admin, NOW.date())
    assert [item.note for item in listing.items if item.company_id == owned] == [agency_tool.NOTE]
    assert (await db_session.get(AccountRecord, owned, populate_existing=True)).sdr_id == agency

    # Planning leaves Agency out, but doesn't drop what was put in Annie's queue.
    await _plan_again(db_session)
    assert (await plan_of(db_session, owned)).status == eligibility.OLDER
