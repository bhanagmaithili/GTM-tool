"""Migration 211 takes another company's people, meetings and mail off one deal, keeps what is the account's, journals what it
changes and puts it back on downgrade."""
from __future__ import annotations

import importlib.util
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy import text

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, insert_row, link_stakeholder, make_account, make_deal, make_prospect

_PATH = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "211_detach_cash_app_wrong_links.py"
_SPEC = importlib.util.spec_from_file_location("migration_211", _PATH)
migration = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(migration)


async def _run(db_session, statements: list[str]) -> None:
    for statement in statements:
        await db_session.execute(text(statement))


async def _column(db_session, sql: str, **params) -> list:
    return [row[0] for row in await db_session.execute(text(sql), params)]


async def test_the_repair_takes_the_other_companies_off_the_deal_and_downgrade_puts_them_back(db_session):
    now = utc_now_naive()
    ago = lambda days: now - timedelta(days=days)  # noqa: E731
    hub = await make_account(db_session, name="Hub Co", domain="hub.example")
    await db_session.execute(text("UPDATE companies SET additional_domains = '[\"hubgroup.example\"]'::jsonb WHERE id = :id"), {"id": hub})
    other = await make_account(db_session, name="Other Co", domain="other.example")
    deal = await make_deal(db_session, hub, name="Hub - Beacon", stakeholder_count=3)
    sibling = await make_deal(db_session, other, name="Other - Beacon", stakeholder_count=1)
    buyer = await make_prospect(db_session, hub, email="ana@hub.example")
    teammate = await make_prospect(db_session, None, email="tom@beacon.li")
    outsider = await make_prospect(db_session, other, email="tess@other.example")
    for person in (buyer, teammate, outsider):
        await link_stakeholder(db_session, deal, person)
    await link_stakeholder(db_session, sibling, outsider)

    async def meeting(title: str, attendees: list[dict], **columns) -> None:
        await insert_row(db_session, "meetings", title=title, deal_id=deal, company_id=hub, scheduled_at=ago(5), attendees=attendees,
                         manually_linked=columns.pop("manually_linked", False), **columns)  # fmt: skip

    await meeting("Hub call", [{"email": "ana@hub.example"}, {"email": "tom@beacon.li"}])
    await meeting("Hub intro", [{"email": "new@sub.hubgroup.example"}])
    await meeting("Teammates", [{"email": "tom@beacon.li"}])
    await meeting("By hand", [{"email": "tess@other.example"}], manually_linked=True)
    await meeting("Other Co session", [{"email": "tess@other.example", "contact_id": str(outsider)}, {"email": "tom@beacon.li"}],
                  external_source="tldv", external_source_id="tl-x")  # fmt: skip
    await insert_row(db_session, "meetings", title="Sibling call", deal_id=sibling, company_id=other, scheduled_at=ago(5), manually_linked=False,
                     attendees=[{"email": "tess@other.example"}])  # fmt: skip

    async def activity(name: str, **columns) -> uuid.UUID:
        return await add_activity(db_session, deal_id=deal, created_at=ago(3), email_subject=name, **columns)

    kept = [
        await activity("buyer", type="email", source="personal_email_sync", contact_id=buyer, email_from="ana@hub.example"),
        await activity("note", type="note", source="manual", contact_id=outsider),
        await activity("account address", type="email", source="gmail_sync", email_from="rae@beacon.li", email_to="kim@hub.example"),
    ]
    detached = [
        await activity("teammate", type="email", source="gmail_sync", contact_id=teammate, email_from="reminder@tool.example"),
        await activity("outsider", type="email", source="personal_email_sync", contact_id=outsider, email_from="tess@other.example"),
        await activity("nobody of the account", type="email", source="personal_email_sync", email_from="kim@other.example", email_to="rae@beacon.li"),
        await add_activity(db_session, deal_id=deal, type="meeting", source="tldv", external_source_id="tldv:meeting:tl-x", created_at=ago(5)),
    ]
    elsewhere = await add_activity(db_session, deal_id=sibling, type="email", source="gmail_sync", contact_id=outsider, email_from="tess@other.example", created_at=ago(2))

    await _run(db_session, migration.upgrade_statements(str(deal)))

    assert await _column(db_session, "SELECT contact_id FROM deal_contacts WHERE deal_id = :d", d=deal) == [buyer]
    assert await _column(db_session, "SELECT contact_id FROM deal_contacts WHERE deal_id = :d", d=sibling) == [outsider]
    assert await _column(db_session, "SELECT stakeholder_count FROM deals WHERE id = :d", d=deal) == [1]
    linked = await _column(db_session, "SELECT title FROM meetings WHERE deal_id = :d ORDER BY title", d=deal)
    assert linked == ["By hand", "Hub call", "Hub intro", "Teammates"]
    assert await _column(db_session, "SELECT company_id FROM meetings WHERE title = 'Other Co session'") == [None]
    assert await _column(db_session, "SELECT deal_id FROM meetings WHERE title = 'Sibling call'") == [sibling]
    assert sorted(await _column(db_session, "SELECT id FROM activities WHERE deal_id = :d", d=deal)) == sorted(kept)
    assert await _column(db_session, "SELECT id FROM activities WHERE id = ANY(:ids) AND deal_id IS NOT NULL", ids=detached) == []
    assert await _column(db_session, "SELECT deal_id FROM activities WHERE id = :a", a=elsewhere) == [sibling]  # another deal is not this one's business
    assert await _column(db_session, "SELECT count(*) FROM meeting_link_backup_211") == [1]
    assert await _column(db_session, "SELECT count(*) FROM activity_detach_backup_211") == [4]
    assert await _column(db_session, "SELECT count(*) FROM deal_contact_detach_backup_211") == [2]

    # Run again: nothing more to take.
    await _run(db_session, migration.upgrade_statements(str(deal)))
    assert await _column(db_session, "SELECT count(*) FROM activity_detach_backup_211") == [4]

    await _run(db_session, migration.downgrade_statements())

    assert sorted(await _column(db_session, "SELECT contact_id FROM deal_contacts WHERE deal_id = :d", d=deal)) == sorted([buyer, teammate, outsider])
    assert await _column(db_session, "SELECT stakeholder_count FROM deals WHERE id = :d", d=deal) == [3]
    assert await _column(db_session, "SELECT count(*) FROM meetings WHERE deal_id = :d", d=deal) == [5]
    assert await _column(db_session, "SELECT company_id FROM meetings WHERE title = 'Other Co session'") == [hub]
    assert sorted(await _column(db_session, "SELECT id FROM activities WHERE deal_id = :d", d=deal)) == sorted([*kept, *detached])


async def test_an_account_without_a_real_domain_keeps_its_meetings_and_a_missing_deal_is_a_no_op(db_session):
    unresolved = await make_account(db_session, name="Fresh Co", domain="fresh.unknown")
    deal = await make_deal(db_session, unresolved, name="Fresh")
    await insert_row(db_session, "meetings", title="Intro", deal_id=deal, company_id=unresolved, scheduled_at=utc_now_naive() - timedelta(days=2),
                     attendees=[{"email": "who@elsewhere.example"}], manually_linked=False)  # fmt: skip
    await add_activity(db_session, deal_id=deal, type="email", source="gmail_sync", email_from="who@elsewhere.example")

    await _run(db_session, migration.upgrade_statements(str(deal)))
    await _run(db_session, migration.upgrade_statements("00000000-0000-0000-0000-000000000000"))

    assert await _column(db_session, "SELECT count(*) FROM meetings WHERE deal_id = :d", d=deal) == [1]
    assert await _column(db_session, "SELECT count(*) FROM activities WHERE deal_id = :d", d=deal) == [1]
