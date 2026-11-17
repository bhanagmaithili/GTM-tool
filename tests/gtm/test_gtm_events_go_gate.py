"""F4 (E46-5/E52-3): an event is Qualified only with a fit summary and the CEO's recorded decision (Go / Go small / Skip, with who, when, why); events already past Qualified are grandfathered."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from gtm.modules.events import approvals, fit_gate, stages
from gtm.modules.events.models import EventApprovalDecisionRecord
from gtm.platform.errors import Forbidden, Unprocessable
from tests.gtm.events_go import ceo_actor, grant_fit, grant_go, fit_check_on
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_foundation import NOW, actor_of, new_event


async def ask(session, event, actor):
    return await approvals.request(
        session,
        event,
        actor,
        kind="qualification",
        amount_cents=None,
        currency=None,
        description=None,
        note=None,
        now=NOW,
    )


async def test_qualified_needs_a_fit_summary_and_the_recorded_decision_and_the_message_names_what_is_missing(
    db_session,
):
    await fit_check_on(db_session)
    admin_id = await make_user(db_session, role="admin")
    admin = await actor_of(db_session, admin_id)
    ceo = await ceo_actor(db_session)
    event = await new_event(db_session, admin_id)
    with pytest.raises(Unprocessable, match="without a fit summary and the CEO's recorded decision"):
        await stages.move(db_session, event, "Qualified", admin_id, NOW)
    await grant_fit(db_session, event)
    with pytest.raises(Unprocessable, match="without the CEO's recorded decision"):
        await stages.move(db_session, event, "Qualified", admin_id, NOW)
    row = await ask(db_session, event, admin)  # asked, not answered: still no decision
    with pytest.raises(Unprocessable, match="without the CEO's recorded decision"):
        await stages.move(db_session, event, "Qualified", admin_id, NOW)
    with pytest.raises(Unprocessable, match="Say why"):
        await approvals.decide(db_session, row.id, ceo, decision="go", reason=" ", now=NOW)
    await approvals.decide(
        db_session, row.id, ceo, decision="go", reason="Fits the ICP; 12 target accounts attend", now=NOW
    )
    kept = (
        await db_session.scalars(
            select(EventApprovalDecisionRecord).where(EventApprovalDecisionRecord.approval_id == row.id)
        )
    ).one()
    assert (kept.decided_by_id, kept.decided_at, kept.reason) == (
        ceo.user_id,
        NOW,
        "Fits the ICP; 12 target accounts attend",
    )
    assert (await approvals.recorded_go(db_session, event.id)).id == row.id
    await stages.move(db_session, event, "Qualified", admin_id, NOW)
    assert event.status == "Qualified"


async def test_a_decision_without_a_fit_summary_still_blocks_and_names_the_summary(db_session):
    await fit_check_on(db_session)
    admin_id = await make_user(db_session, role="admin")
    event = await new_event(db_session, admin_id)
    await grant_go(db_session, event, fit=False)
    assert await fit_gate.missing_for_qualified(db_session, event.id) == ["a fit summary"]
    with pytest.raises(Unprocessable, match="without a fit summary"):
        await stages.move(db_session, event, "Qualified", admin_id, NOW)


async def test_only_the_ceo_decides_a_qualification_and_everyone_else_can_only_comment(db_session):
    await fit_check_on(db_session)
    admin_id = await make_user(db_session, role="admin")
    admin = await actor_of(db_session, admin_id)
    head_id = await make_user(db_session, role="marketing_head")
    head = await actor_of(db_session, head_id, role="marketing_head")
    event = await new_event(db_session, admin_id)
    row = await ask(db_session, event, admin)
    ceo = await ceo_actor(db_session)
    assert (
        approvals.may_decide(row, ceo, ceo_only=True)
        and not approvals.may_decide(row, admin, ceo_only=True)
        and not approvals.may_decide(row, head, ceo_only=True)
    )
    with pytest.raises(Forbidden, match="Only the CEO"):
        await approvals.decide(db_session, row.id, admin, decision="go", reason="fine", now=NOW)
    await approvals.comment(
        db_session, row.id, head, text="I would skip it", now=NOW
    )  # a comment is open to the others
    assert (
        await approvals.decide(
            db_session, row.id, ceo, decision="go_with_changes", reason="Go small: one booth only", now=NOW
        )
    ).status == "approved"  # the CEO's yes is final even with a longer chain


async def test_go_small_needs_a_reason_skip_is_not_a_go_and_the_latest_word_wins(db_session):
    await fit_check_on(db_session)
    admin_id = await make_user(db_session, role="admin")
    admin = await actor_of(db_session, admin_id)
    ceo = await ceo_actor(db_session)
    event = await new_event(db_session, admin_id)
    await grant_fit(db_session, event)
    row = await ask(db_session, event, admin)
    with pytest.raises(Unprocessable, match="Say why"):
        await approvals.decide(db_session, row.id, ceo, decision="go_with_changes", reason=None, now=NOW)
    await approvals.decide(db_session, row.id, ceo, decision="no_go", reason="Wrong buyers", now=NOW)  # Skip
    assert await approvals.recorded_go(db_session, event.id) is None
    with pytest.raises(Unprocessable, match="the CEO's recorded decision"):
        await stages.move(db_session, event, "Qualified", admin_id, NOW)
    await grant_go(
        db_session, event, NOW + timedelta(hours=1)
    )  # asked again later and answered Go: the latest word wins
    assert (await approvals.recorded_go(db_session, event.id)) is not None
    assert fit_gate.FIT_VERDICT_DECISION == {"go": "go", "go_small": "go_with_changes", "skip": "no_go"}


async def test_an_event_already_past_qualified_is_grandfathered_and_never_asked_for_a_go(db_session):
    await fit_check_on(db_session)
    admin_id = await make_user(db_session, role="admin")
    event = await new_event(db_session, admin_id)
    event.status = "Quoted"  # as an event that was Quoted before the gate shipped
    await db_session.flush()
    assert await approvals.recorded_go(db_session, event.id) is None and not await fit_gate.fit_summary_exists(
        db_session, event.id
    )
    await stages.move(
        db_session, event, "Approved", admin_id, NOW
    )  # not blocked: no fit summary or decision was ever recorded for it
    assert event.status == "Approved"
    await stages.move(db_session, event, "Quoted", admin_id, NOW, reason="back one")  # moving back is never gated
    assert event.status == "Quoted"


async def test_while_the_fit_check_is_off_events_move_to_qualified_as_they_always_did_and_an_admin_decides_a_qualification(db_session):
    admin_id = await make_user(db_session, role="admin")
    admin = await actor_of(db_session, admin_id)
    event = await new_event(db_session, admin_id)
    assert not await approvals.fit_check_on(db_session)
    assert await fit_gate.missing_for_qualified(db_session, event.id) == []
    await stages.move(db_session, event, "Qualified", admin_id, NOW)  # no fit summary, no recorded decision: not needed on day one
    assert event.status == "Qualified"
    other = await new_event(db_session, admin_id, name="Second")
    row = await ask(db_session, other, admin)
    assert approvals.may_decide(row, admin)  # with no chain any admin answers, as before
    await approvals.decide(db_session, row.id, admin, decision="no_go", reason="Not our buyers", now=NOW)
    assert row.status == "rejected"
    await fit_check_on(db_session)  # switched on later: the gate now applies to an event still in Proposed
    third = await new_event(db_session, admin_id, name="Third")
    with pytest.raises(Unprocessable, match="without a fit summary"):
        await stages.move(db_session, third, "Qualified", admin_id, NOW)
