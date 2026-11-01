"""Every writer puts people on a deal through add_stakeholder: a synced teammate or another account's person is refused, a person
adding someone by hand is not."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from app.services import calendar_sync, personal_email_sync, tldv_sync
from gtm.modules.deals.stakeholders import add_stakeholder
from tests.gtm.factories import make_account, make_deal, make_prospect, make_user


async def _on_deal(db_session, deal_id, contact_id) -> bool:
    return bool(await db_session.scalar(text("SELECT count(*) FROM deal_contacts WHERE deal_id = :d AND contact_id = :c"), {"d": deal_id, "c": contact_id}))


async def _scene(db_session):
    hub = await make_account(db_session, name="Hub Co", domain="hub.example")
    other = await make_account(db_session, name="Other Co", domain="other.example")
    return {
        "deal": await make_deal(db_session, hub, stakeholder_count=0), "loose": await make_deal(db_session, None, name="No account"),
        "own": await make_prospect(db_session, hub, email="ana@hub.example"),
        "unplaced": await make_prospect(db_session, None, email="kim@somewhere.example"),
        "lone": await make_prospect(db_session, hub, email="sam@subsidiary.example"),  # filed under the account on a domain nobody else uses
        "elsewhere": await make_prospect(db_session, other, email="tess@other.example"),
        "stranger": await make_prospect(db_session, other, email="vic@unknown.example"),
        "teammate": await make_prospect(db_session, None, email="tom@beacon.li"),
        "outreach": await make_prospect(db_session, hub, email="rae@beaconli.com"),
    }  # fmt: skip


async def test_a_synced_person_is_added_only_if_they_belong(db_session):
    s = await _scene(db_session)

    added = {name: await add_stakeholder(db_session, s["deal"], s[name]) for name in ("own", "unplaced", "lone", "elsewhere", "stranger", "teammate", "outreach")}

    assert added == {"own": True, "unplaced": True, "lone": True, "elsewhere": False, "stranger": False, "teammate": False, "outreach": False}
    assert await _on_deal(db_session, s["deal"], s["own"]) and not await _on_deal(db_session, s["deal"], s["teammate"])
    assert await db_session.scalar(text("SELECT stakeholder_count FROM deals WHERE id = :d"), {"d": s["deal"]}) == 3
    assert await add_stakeholder(db_session, s["loose"], s["elsewhere"]) and not await add_stakeholder(db_session, s["loose"], s["teammate"])  # a deal with no account judges only teammates


async def test_a_person_adding_someone_by_hand_always_can_and_the_stakeholder_is_theirs(db_session):
    s = await _scene(db_session)
    user = await make_user(db_session, name="Rae Rep", email="rae@beacon.li")
    assert await add_stakeholder(db_session, s["deal"], s["own"])  # synced first

    assert await add_stakeholder(db_session, s["deal"], s["elsewhere"], added_by=user, role="advisor")
    assert await add_stakeholder(db_session, s["deal"], s["own"], added_by=user)  # now theirs, role untouched
    assert await db_session.scalar(text("SELECT added_by_user_id FROM deal_contacts WHERE contact_id = :c"), {"c": s["own"]}) == user
    assert await db_session.scalar(text("SELECT role FROM deal_contacts WHERE contact_id = :c"), {"c": s["elsewhere"]}) == "advisor"


@pytest.mark.parametrize("module", [tldv_sync, calendar_sync, personal_email_sync], ids=lambda m: m.__name__.rsplit(".", 1)[-1])
async def test_each_sync_links_the_accounts_people_and_refuses_the_rest(db_session, module):
    s = await _scene(db_session)

    for name in ("own", "elsewhere", "teammate"):
        await module._ensure_deal_contact(db_session, s["deal"], s[name])
    await db_session.flush()

    assert [await _on_deal(db_session, s["deal"], s[name]) for name in ("own", "elsewhere", "teammate")] == [True, False, False]
