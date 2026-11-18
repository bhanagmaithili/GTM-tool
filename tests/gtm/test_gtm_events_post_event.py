"""E49: the post-event review (scheduled at Done, asked five days on, decision kept on the event), follow-up sequences by rating (reviewed sequences only, nothing queued without a draft) and cost per meeting by currency. Sends nothing."""

from __future__ import annotations

import uuid
from decimal import Decimal
from datetime import date, timedelta

import pytest
from sqlalchemy import select, update

from gtm.modules.events import post_review, results, stages
from gtm.modules.events.spend_lines_models import EventSpendLineRecord
from gtm.modules.sequences import enroll as sequence_enroll
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.modules.sequences.schemas import EnrollIn
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.errors import Unprocessable
from tests.gtm.events_go import grant_go  # noqa: F401  (a Done event is already past Qualified)
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_foundation import NOW, new_event
from tests.gtm.test_gtm_events_results import head, meeting
from tests.gtm.test_gtm_sequences import CALL, live


async def done_event(session, owner):
    event = await new_event(session, owner, date_start=date(2026, 11, 10), date_end=date(2026, 11, 12))
    event.status = "Confirmed"
    await session.flush()
    await stages.move(session, event, "Done", owner, NOW)
    return event


async def test_finishing_an_event_schedules_one_review_five_days_on_and_the_decision_is_kept_with_who_and_when(
    db_session,
):
    owner = await make_user(db_session, role="admin")
    event = await done_event(db_session, owner)
    row = await post_review.row_of(db_session, event.id)
    assert row.status == "scheduled" and row.due_on == (NOW + timedelta(days=5)).date()
    assert (await post_review.schedule(db_session, event, NOW + timedelta(days=1))).id == row.id  # once
    with pytest.raises(Unprocessable, match="repeat, drop or change"):
        await post_review.decide(db_session, event, owner, "maybe", None, NOW)
    saved = await post_review.decide(db_session, event, owner, "repeat", "  Good meetings  ", NOW + timedelta(days=6))
    assert (saved.decision, saved.decision_note, saved.decided_by_id) == ("repeat", "Good meetings", owner)
    changed = await post_review.decide(db_session, event, owner, "change", None, NOW + timedelta(days=7))
    assert (changed.decision, changed.decision_note) == ("change", None)  # the latest word replaces the last


async def test_the_sweep_asks_on_the_day_only_while_the_slot_is_on_and_keeps_the_draft_apart_from_last_editions_lessons(
    db_session,
):
    owner = await make_user(db_session, role="admin")
    event = await done_event(db_session, owner)
    early = await post_review.ask_due(db_session, NOW + timedelta(days=2))
    assert early == {"asked": 0, "waiting": 0}  # not due yet
    day = NOW + timedelta(days=5)
    assert await post_review.ask_due(db_session, day) == {
        "asked": 0,
        "waiting": 1,
    }  # the slot is off: tried again tomorrow
    slot = await db_session.get(StudioJobSlotRecord, "events.review")
    slot.enabled, slot.studio_id = True, "agent-1"
    await db_session.flush()
    assert await post_review.ask_due(db_session, day + timedelta(days=1)) == {"asked": 1, "waiting": 0}
    run = (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == "events.review"))).one()
    assert run.request["self_review"] is True and run.request["event_id"] == str(event.id)
    from gtm.modules.events import results_review

    await results_review.finish(
        db_session,
        run,
        status="succeeded",
        output={"summary": "Good event", "recommendation": "repeat", "what_worked": ["Booth"], "reasons": ["Meetings"]},
        error=None,
        now=day,
    )
    row = await post_review.row_of(db_session, event.id)
    assert row.status == "asked" and row.review["recommendation"] == "repeat" and row.review["what_worked"] == ["Booth"]
    assert (
        await results_review.lessons(db_session, event)
    ).summary is None  # the next edition's "last edition's lessons" are untouched


async def test_cost_per_meeting_is_shown_for_every_currency_never_converted(db_session):
    owner = await make_user(db_session, role="admin")
    event = await done_event(db_session, owner)
    for _ in range(2):
        await meeting(db_session, event)
    db_session.add_all(
        [
            EventSpendLineRecord(
                id=uuid.uuid4(),
                event_id=event.id,
                description="Booth",
                category="booth",
                amount=Decimal("1000"),
                currency="USD",
                spent_on=date(2026, 11, 10),
            ),
            EventSpendLineRecord(
                id=uuid.uuid4(),
                event_id=event.id,
                description="Travel",
                category="travel",
                amount=Decimal("600"),
                currency="GBP",
                spent_on=date(2026, 11, 10),
            ),
        ]
    )
    await db_session.flush()
    actuals, *_ = await results.compute(db_session, event)
    assert actuals.spend.cost_per_meeting is None  # two currencies: the single figure stays hidden
    assert {(c.currency, c.amount_cents) for c in actuals.spend.cost_per_meeting_by_currency} == {
        ("USD", 50_000),
        ("GBP", 30_000),
    }
    tile = await results.tile_figures(db_session, event)
    assert tile["meetings"] == 2 and tile["cost_per_meeting"] == {"USD": 50_000, "GBP": 30_000}


async def test_an_unreviewed_sequence_is_refused_for_automatic_enrolment_and_a_follow_up_never_names_one(
    api, db_session
):
    token = await head(db_session, "admin")
    sequence = await live(api, token, [CALL])
    await db_session.execute(
        update(SequenceRecord).where(SequenceRecord.id == uuid.UUID(sequence)).values(reviewed=False)
    )
    await db_session.commit()
    from tests.gtm.factories import make_account, make_prospect

    person = await make_prospect(
        db_session,
        await make_account(db_session, name="Acme", domain="acme.example"),
        first_name="Ada",
        email="ada@acme.example",
        phone="+14155550111",
    )
    # automatic enrolment of an unreviewed sequence raises before anyone is enrolled
    from tests.gtm.test_gtm_events_foundation import actor_of

    admin = await actor_of(db_session, await make_user(db_session, role="admin"))
    with pytest.raises(Unprocessable, match="reviewed sequence"):
        await sequence_enroll.enroll(
            db_session, admin, uuid.UUID(sequence), EnrollIn(prospect_ids=[person]), automatic=True
        )
    assert (await db_session.scalars(select(EnrollmentRecord.id))).all() == []
    # naming it for a rating is refused too
    event = await new_event(db_session, admin.user_id)
    from gtm.modules.events import followup

    with pytest.raises(Unprocessable, match="reviewed sequence"):
        await followup.save_mapping(db_session, admin, event.id, {"hot": uuid.UUID(sequence)})


async def test_a_follow_up_enrols_by_rating_and_no_event_run_is_scheduled_without_an_approved_draft(api, db_session):
    from gtm.modules.events import followup
    from gtm.modules.events.during_models import EventLeadDetailRecord
    from gtm.modules.intake.models import InboundLeadRecord as Lead
    from gtm.modules.sequences.models import RunRecord
    from tests.gtm.factories import make_account, make_prospect
    from tests.gtm.test_gtm_events_during import an_event
    from tests.gtm.test_gtm_events_foundation import actor_of
    from tests.gtm.test_gtm_events_results import lead

    token = await head(db_session, "admin")
    admin_id = await make_user(db_session, role="admin")
    admin = await actor_of(db_session, admin_id)
    event = await an_event(db_session)
    sequence = uuid.UUID(await live(api, token, [CALL]))
    await db_session.execute(update(SequenceRecord).where(SequenceRecord.id == sequence).values(reviewed=True))
    account = await make_account(db_session, name="Hotco", domain="hotco.example")
    sdr = await make_user(db_session, role="sdr")
    person = await make_prospect(
        db_session, account, first_name="Hana", email="hana@hotco.example", phone="+14155550122", sdr_id=sdr
    )
    hot = await lead(api, db_session, event, token, rating="hot", company="Hotco", email="hana@hotco.example")
    await db_session.execute(update(Lead).where(Lead.id == hot).values(prospect_id=person, account_id=account))
    await db_session.execute(
        update(EventLeadDetailRecord).where(EventLeadDetailRecord.lead_id == hot).values(rating="hot")
    )
    cold = await lead(
        api, db_session, event, token, rating="cold", company="Nobody", email="n@nobody.example"
    )  # no sequence named for cold: left alone
    await db_session.commit()
    await followup.save_mapping(db_session, admin, event.id, {"hot": sequence})
    out = await followup.start(db_session, admin, event.id)
    assert [(r["rating"], r["leads"]) for r in out["ratings"]] == [("hot", 1)] and cold not in [None]
    enrolment = (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == person))).one()
    assert enrolment.event_id == event.id  # the event page can find who came from it
    runs = (await db_session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrolment.id))).all()
    assert all(
        r.status not in ("sent", "queued_to_send") for r in runs
    )  # no run goes out on its own: a reviewed sequence waits on a person's draft


async def test_asking_for_the_review_starts_the_audit_once_and_a_failing_hook_never_blocks_it(db_session, monkeypatch):
    import sys
    import types

    calls: list[int] = []

    async def after_event(session, context=None):
        calls.append(1)
        raise RuntimeError("the audit could not start")

    hooks = types.ModuleType("gtm.modules.marketing_plan.audit_hooks")
    hooks.after_event = after_event  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "gtm.modules.marketing_plan.audit_hooks", hooks)
    monkeypatch.setattr("gtm.modules.marketing_plan.audit_hooks", hooks, raising=False)
    await post_review._start_audit(db_session)
    assert calls == [1]  # called once, and its failure was swallowed
