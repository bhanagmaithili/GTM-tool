"""Migration 212 takes another account's people and mail off two deals, keeps an address on the account's own domain
wherever its contact is filed, keeps tl;dv's record of a meeting that stays, journals what it changes and puts it back
on downgrade."""
from __future__ import annotations

import importlib.util
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy import text

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, insert_row, link_stakeholder, make_account, make_deal, make_prospect

_PATH = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "212_detach_wrong_links_from_civicplus_and_kyriba.py"
_SPEC = importlib.util.spec_from_file_location("migration_212", _PATH)
migration = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(migration)


async def _run(db_session, statements: list[str]) -> None:
    for statement in statements:
        await db_session.execute(text(statement))


async def _column(db_session, sql: str, **params) -> list:
    return [row[0] for row in await db_session.execute(text(sql), params)]


async def test_the_repair_keeps_the_accounts_own_domain_and_takes_off_the_rest_then_downgrade_restores_it(db_session):
    now = utc_now_naive()
    ago = lambda days: now - timedelta(days=days)  # noqa: E731
    civic = await make_account(db_session, name="Civic Co", domain="civic.example")
    gain = await make_account(db_session, name="Gain Co", domain="gain.example")
    deal, quiet, sibling = (await make_deal(db_session, civic, name="Civic", stakeholder_count=5), await make_deal(db_session, civic, name="Quiet"),
                            await make_deal(db_session, gain, name="Gain - Beacon", stakeholder_count=1))  # fmt: skip
    own = await make_prospect(db_session, civic, email="ana@civic.example")
    renamed = await make_prospect(db_session, gain, email="vp@civic.example")  # filed under another account, on the account's own address
    stranger = await make_prospect(db_session, gain, email="gina@gain.example")
    nameless = await make_prospect(db_session, gain, email=None)
    teammate = await make_prospect(db_session, None, email="tom@beacon.li")
    for person in (own, renamed, stranger, nameless, teammate):
        await link_stakeholder(db_session, deal, person)
    await link_stakeholder(db_session, sibling, stranger)

    both = [{"email": "ana@civic.example"}, {"email": "gina@gain.example"}]
    await insert_row(db_session, "meetings", title="Civic call", deal_id=deal, company_id=civic, scheduled_at=ago(5), attendees=both,
                     manually_linked=False, external_source="tldv", external_source_id="tl-keep")  # fmt: skip
    await insert_row(db_session, "meetings", title="Gain session", deal_id=deal, company_id=civic, scheduled_at=ago(6), attendees=[both[1]],
                     manually_linked=False, external_source="tldv", external_source_id="tl-x")  # fmt: skip

    async def activity(**columns) -> uuid.UUID:
        return await add_activity(db_session, deal_id=deal, created_at=ago(3), **columns)

    kept = [
        await activity(type="email", source="personal_email_sync", contact_id=own, email_from="ana@civic.example"),
        await activity(type="email", source="gmail_sync", contact_id=renamed, email_from="vp@civic.example"),
        # tl;dv's record of the call that stays, whose primary contact is the other account's: it carries the transcript.
        await activity(type="transcript", source="tldv", contact_id=stranger, external_source_id="tldv:transcript:tl-keep"),
        await activity(type="note", source="manual", contact_id=stranger),
    ]
    detached = [
        await activity(type="email", source="personal_email_sync", contact_id=stranger, email_from="gina@gain.example"),
        await activity(type="email", source="gmail_sync", contact_id=teammate, email_from="reminder@tool.example"),
        await activity(type="meeting", source="tldv", external_source_id="tldv:meeting:tl-x"),
    ]
    elsewhere = await add_activity(db_session, deal_id=sibling, type="email", source="gmail_sync", contact_id=stranger, email_from="gina@gain.example", created_at=ago(2))

    for each in (deal, quiet):  # what upgrade() does, over the deals it names
        await _run(db_session, migration.upgrade_statements(str(each)))

    assert sorted(await _column(db_session, "SELECT contact_id FROM deal_contacts WHERE deal_id = :d", d=deal)) == sorted([own, renamed])
    assert await _column(db_session, "SELECT contact_id FROM deal_contacts WHERE deal_id = :d", d=sibling) == [stranger]
    assert await _column(db_session, "SELECT stakeholder_count FROM deals WHERE id = :d", d=deal) == [2]
    assert await _column(db_session, "SELECT title FROM meetings WHERE deal_id = :d", d=deal) == ["Civic call"]
    assert sorted(await _column(db_session, "SELECT id FROM activities WHERE deal_id = :d", d=deal)) == sorted(kept)
    assert await _column(db_session, "SELECT deal_id FROM activities WHERE id = :a", a=elsewhere) == [sibling]
    assert await _column(db_session, "SELECT count(*) FROM deal_contact_detach_backup_212") == [3]
    assert await _column(db_session, "SELECT count(*) FROM meeting_link_backup_212") == [1]
    assert await _column(db_session, "SELECT count(*) FROM activity_detach_backup_212") == [3]

    await _run(db_session, migration.upgrade_statements(str(deal)))  # a re-run takes nothing more
    assert await _column(db_session, "SELECT count(*) FROM activity_detach_backup_212") == [3]

    await _run(db_session, migration.downgrade_statements())

    assert sorted(await _column(db_session, "SELECT contact_id FROM deal_contacts WHERE deal_id = :d", d=deal)) == sorted([own, renamed, stranger, nameless, teammate])
    assert await _column(db_session, "SELECT stakeholder_count FROM deals WHERE id = :d", d=deal) == [5]
    assert await _column(db_session, "SELECT count(*) FROM meetings WHERE deal_id = :d", d=deal) == [2]
    assert sorted(await _column(db_session, "SELECT id FROM activities WHERE deal_id = :d", d=deal)) == sorted([*kept, *detached])


async def test_the_migration_names_the_two_deals_and_follows_211():
    assert migration.DEALS == ("19e82fa0-8153-4315-9eb6-b976d8f0b2a1", "b0bb00ad-1043-492b-8749-77cf17e69cf0")
    assert migration.revision == "212" and migration.down_revision == "211"
