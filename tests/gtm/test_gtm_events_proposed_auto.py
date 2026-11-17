"""E52-1 / E52-2: a finished sweep fills a Proposed event's blank date and website, and the event fit check starts by itself once; nothing starts while its slot is off."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from gtm.modules.events import fit_research as fit
from gtm.modules.events import proposed_auto, sweeps
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.factories import make_account, make_user
from tests.gtm.sourcing_helpers import FakeStudio
from tests.gtm.test_gtm_events import NOW, event, result, settle_seeded_events, taking_part

FOUND = {"date_start": "2026-12-08", "date_end": "2026-12-10", "website": "https://summit.example"}


def test_blank_fields_of_a_proposed_event_are_filled_and_a_typed_value_is_never_overwritten():
    from gtm.modules.events.models import EventRecord

    row = EventRecord(name="X", status="Proposed")
    assert proposed_auto.fill_facts(row, FOUND, NOW) == ["date_start", "date_end", "website"]
    assert (row.date_start, row.date_end, row.website) == (
        date(2026, 12, 8),
        date(2026, 12, 10),
        "https://summit.example",
    )
    typed = EventRecord(name="Y", status="Proposed", date_start=date(2026, 11, 1), website="https://mine.example")
    assert (
        proposed_auto.fill_facts(typed, FOUND, NOW) == []
        and typed.website == "https://mine.example"
        and typed.date_start == date(2026, 11, 1)
    )
    past = EventRecord(name="Z", status="Qualified")
    assert proposed_auto.fill_facts(past, FOUND, NOW) == [] and past.date_start is None
    assert (
        proposed_auto.fill_facts(
            EventRecord(name="W", status="Proposed"), {"website": "javascript:x", "date_start": "soon"}, NOW
        )
        == []
    )


async def swept_with(session, studio, row, *participations, **fields):
    """Like the sweep helper, but the result carries extra top-level fields (the event's own facts)."""
    from gtm.modules.sourcing import runs

    await session.refresh(row)
    run = await session.get(StudioRunRecord, row.last_run_id)
    if run.status == "queued":
        await runs.tick(session, studio, NOW)
    await session.refresh(run)
    studio.finish(run.execution_id, result(*participations, **fields))
    await runs.tick(session, studio, NOW + timedelta(minutes=5))
    await session.refresh(run)
    return run


async def fit_runs(session, row_id):
    return (
        await session.scalars(
            select(StudioRunRecord).where(
                StudioRunRecord.job_slot == fit.SLOT, StudioRunRecord.request["event_id"].astext == str(row_id)
            )
        )
    ).all()


async def test_a_sweep_that_reports_the_event_writes_its_date_and_website_onto_a_proposed_event(db_session):
    admin = await make_user(db_session, role="admin")
    row = await event(db_session, admin, name="TSIA World")
    run = await swept_with(db_session, FakeStudio(), row, event=FOUND)
    await db_session.refresh(row)
    assert (row.date_start, row.website) == (date(2026, 12, 8), "https://summit.example") and run.counts[
        "event_facts"
    ] == 3


async def test_the_fit_check_starts_by_itself_once_when_its_slot_is_on_and_never_when_it_is_off(db_session):
    from gtm.modules.events.fit_research_models import EventFitResearchRecord
    from tests.gtm.events_go import fit_check_on

    admin = await make_user(db_session, role="admin")
    await make_account(db_session, name="Acme", domain="acme.com")
    off = await event(db_session, admin, name="Off Summit", date_start=NOW.date() + timedelta(days=30))
    off_id = off.id
    await swept_with(db_session, FakeStudio(), off, taking_part("acme.com"))
    assert await fit_runs(db_session, off_id) == []  # the slot is off: nothing started, nothing spent
    await fit_check_on(db_session)
    on = await event(db_session, admin, name="On Summit", date_start=NOW.date() + timedelta(days=30))
    on_id = on.id
    await swept_with(db_session, FakeStudio(), on, taking_part("acme.com", event="On Summit"))
    assert [r.status for r in await fit_runs(db_session, on_id)] == ["queued"]
    for queued in await fit_runs(db_session, on_id):
        queued.status = (
            "succeeded"  # the fake Studio has no webhook address to start it with; the next tick must leave it alone
        )
    await db_session.flush()
    await db_session.refresh(on)
    assert (
        await proposed_auto.auto_fit(db_session, on, NOW) is False
    )  # asked for already: never a second time by itself
    empty = await event(db_session, admin, name="Empty Summit", date_start=NOW.date() + timedelta(days=30))
    empty_id = empty.id
    await swept_with(db_session, FakeStudio(), empty)
    assert (
        len(await fit_runs(db_session, empty_id)) == 1
    )  # the research finds its own participants: none needed from the sweep
    moved = await event(db_session, admin, name="Moved Summit", date_start=NOW.date() + timedelta(days=30))
    moved.status = "Qualified"
    await db_session.flush()
    assert await proposed_auto.auto_fit(db_session, moved, NOW) is False  # only a Proposed event
    done = await event(db_session, admin, name="Done Summit", date_start=NOW.date() + timedelta(days=30))
    done_id = done.id
    db_session.add(EventFitResearchRecord(event_id=done.id, verdict="go", why="Fine", companies=[]))
    await db_session.flush()
    assert await proposed_auto.auto_fit(db_session, done, NOW) is False  # it already has a fit result


async def test_a_fit_slot_set_up_as_the_wrong_kind_starts_nothing(db_session):
    from tests.gtm.events_go import fit_check_on

    admin = await make_user(db_session, role="admin")
    await fit_check_on(db_session)
    slot = await db_session.get(StudioJobSlotRecord, fit.SLOT)
    slot.kind, slot.studio_id = "agent", "agent-1"
    await db_session.flush()
    row = await event(db_session, admin, name="Wrong Kind", date_start=NOW.date() + timedelta(days=30))
    row_id = row.id
    assert await proposed_auto.auto_fit(db_session, row, NOW) is False and await fit_runs(db_session, row_id) == []


async def test_the_weekly_sweep_also_covers_proposed_events_with_no_date_or_website(db_session):
    from gtm.modules.events import service

    admin = await make_user(db_session, role="admin")
    await settle_seeded_events(db_session)
    bare = await event(db_session, admin, "Bare")
    full = await event(
        db_session, admin, "Full", date_start=NOW.date() + timedelta(days=300), website="https://full.example"
    )
    for r in (await db_session.scalars(select(StudioRunRecord))).all():
        r.status = "succeeded"
    await db_session.flush()
    await service.save_settings(db_session, admin, True, NOW)
    later = NOW + timedelta(days=8)
    assert await sweeps.plan_due(db_session, later, allowed=True) == 1
    await db_session.refresh(bare)
    await db_session.refresh(full)
    assert bare.last_swept_at == later and full.last_swept_at == NOW  # far away and complete: not swept
