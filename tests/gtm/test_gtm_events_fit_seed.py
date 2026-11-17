"""F6: entering Qualified seeds the event's list from the fit research (pending review, never an account), once; events already past Qualified are left alone."""

from __future__ import annotations

import json

from sqlalchemy import select, text

from gtm.modules.events import fit_seed, stages
from gtm.modules.events.accounts_models import EventAccountRecord
from tests.gtm.events_go import grant_go
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_foundation import NOW, new_event

ROWS = [
    {
        "name": "Acme Inc",
        "domain": "acme.example",
        "role": "sponsor",
        "edition": 2025,
        "evidence": "named_person",
        "titles": ["VP Support"],
        "source_url": "https://x.example/a",
    },
    {"name": "Globex", "domain": "globex.example", "role": "weird", "evidence": "company_only"},
    {"name": "Nobody Co", "domain": "nobody.example", "evidence": "none"},
]


async def with_research(session, event, rows=ROWS):  # grant_go already gave the event a fit row: these rows replace its companies
    await session.execute(text("CREATE TABLE IF NOT EXISTS event_fit_research (event_id uuid, companies jsonb)"))
    await session.execute(
        text("INSERT INTO event_fit_research (id, event_id, companies) VALUES (gen_random_uuid(), :e, CAST(:c AS jsonb)) ON CONFLICT (event_id, workspace) DO UPDATE SET companies = EXCLUDED.companies"),
        {"e": event.id, "c": json.dumps(rows)},
    )


async def test_entering_qualified_seeds_pending_rows_with_evidence_once_and_creates_no_account(db_session):
    admin = await make_user(db_session, role="admin")
    event = await new_event(db_session, admin)
    await grant_go(db_session, event)
    await with_research(db_session, event)
    before = await db_session.scalar(text("SELECT count(*) FROM companies"))
    await stages.move(db_session, event, "Qualified", admin, NOW)
    rows = (
        await db_session.scalars(
            select(EventAccountRecord)
            .where(EventAccountRecord.event_id == event.id)
            .order_by(EventAccountRecord.raw_name)
        )
    ).all()
    assert [(r.raw_name, r.source, r.review_state, r.account_id, r.role) for r in rows] == [
        ("Acme Inc", "fit_research", "pending", None, "sponsor"),
        ("Globex", "fit_research", "pending", None, None),
    ]  # no evidence = not seeded; an unknown role is dropped
    assert await db_session.scalar(text("SELECT count(*) FROM companies")) == before  # never creates an account
    assert rows[0].research == {
        "evidence": "named_person",
        "titles": ["VP Support"],
        "source_url": "https://x.example/a",
        "icp_verdict": None,
        "persona_match": None,
        "role": "sponsor",
        "edition": 2025,
    }  # why it is there, as data
    assert (
        rows[1].research["evidence"] == "company_only"
        and rows[1].research["titles"] == []
        and rows[1].research["source_url"] is None
    )
    assert await fit_seed.seed(db_session, event, admin, NOW) == 0  # a second run adds nobody


async def test_a_domain_match_ties_the_row_to_the_account_and_events_already_past_qualified_are_left_alone(db_session):
    admin = await make_user(db_session, role="admin")
    from tests.gtm.factories import make_account

    account = await make_account(db_session, name="Acme Inc", domain="acmeco.com")  # a real-looking domain: .example is a placeholder TLD and never matches
    event = await new_event(db_session, admin)
    await grant_go(db_session, event)
    await with_research(db_session, event, [{**ROWS[0], "domain": "www.acmeco.com"}])
    await stages.move(db_session, event, "Qualified", admin, NOW)
    row = (await db_session.scalars(select(EventAccountRecord).where(EventAccountRecord.event_id == event.id))).one()
    assert (row.account_id, row.match_kind) == (account, "domain")
    old = await new_event(db_session, admin, name="Old Summit")
    old.status = "Quoted"  # was Qualified and moved on before this shipped
    await with_research(db_session, old)
    await stages.move(db_session, old, "Approved", admin, NOW)  # past Qualified: the hook does not run
    assert (
        await db_session.scalars(select(EventAccountRecord).where(EventAccountRecord.event_id == old.id))
    ).all() == []


async def test_a_company_seen_only_on_a_logo_wall_or_with_logo_wall_only_evidence_is_not_seeded(db_session):
    admin = await make_user(db_session, role="admin")
    event = await new_event(db_session, admin)
    await grant_go(db_session, event)
    rows = [
        {"name": "Logo Co", "domain": "logo.example", "evidence": "company_only", "logo_wall": True},
        {"name": "Logo Only", "domain": "logoonly.example", "evidence": "logo_wall_only"},
        {"name": "Real Co", "domain": "real.example", "evidence": "designation", "logo_wall": False},
    ]
    await with_research(db_session, event, rows)
    await stages.move(db_session, event, "Qualified", admin, NOW)
    seeded = (await db_session.scalars(select(EventAccountRecord.raw_name).where(EventAccountRecord.event_id == event.id, EventAccountRecord.source == "fit_research"))).all()
    assert list(seeded) == ["Real Co"]
