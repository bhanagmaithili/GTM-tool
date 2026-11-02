"""An Agency account sent for review after an intent check: it shows what the check found, and can ask for company research without losing its decision."""
from __future__ import annotations

import uuid
from types import SimpleNamespace

from sqlalchemy import text

from gtm.modules.sourcing import derive, queue, review, rework
from gtm.modules.sourcing.models import SourcingAccountRecord
from tests.gtm.factories import make_user
from tests.gtm.sourcing_helpers import NOW


async def _waiting(session, domain: str = "agency-co.com") -> SourcingAccountRecord:
    row = SourcingAccountRecord(
        id=uuid.uuid4(), section="sales", motion="M1", domain=domain, company_name="Agency Co", status="agency_review", research={"reason": "New CCO", "key_signals": []},
        research_history=[], routing_notes=[], review_loop_state="none", created_at=NOW, updated_at=NOW,
    )  # fmt: skip
    session.add(row)
    await session.flush()
    return row


async def test_it_shows_the_score_its_intent_check_left_in_the_history(db_session):
    row = await _waiting(db_session)
    await db_session.execute(text("INSERT INTO intent_score_history (id, domain, score, trend, checked_at, created_at) VALUES (:id, :domain, 6, 'up', '2026-11-01', :at)"), {"id": uuid.uuid4(), "domain": row.domain, "at": NOW})
    assert (await queue.detail(db_session, row.id)).intent == 6
    row.intent = 2  # company research has its own view, and the check that sent the account here is what's shown
    assert (await queue.detail(db_session, row.id)).intent == 6


async def test_research_comes_back_to_the_same_decision(db_session):
    actor = await make_user(db_session, role="admin")
    row = await _waiting(db_session)
    outcome = await review.comment(db_session, actor, {"sales"}, [row.id], "refresh evidence", NOW)
    assert outcome.changed == 1 and row.status == "rework_requested"
    research = {"revenue_metrics": [{"value": "$100M", "metric": "revenue", "source_name": "Press release", "as_of": "2025-01"}], "negative_signals": {}}
    assert rework.apply_resubmission(row, research, ["Researched"], "k1", NOW, derive.DEFAULT_RATES) is True
    assert row.status == "agency_review" and row.revenue_best_source == "Press release"


async def test_a_research_request_is_kept_but_isnt_counted_as_a_comment(db_session):
    actor = await make_user(db_session, role="admin")
    row = await _waiting(db_session)
    await review.comment(db_session, actor, {"sales"}, [row.id], "refresh evidence", NOW)
    row.status = "agency_review"
    await db_session.flush()
    filters = queue.QueueFilters(section="sales")
    assert (await queue.list_queue(db_session, filters, "default", 50, 0))[0][0].comments == 0
    await review.comment(db_session, actor, {"sales"}, [row.id], "Check who runs their PS team", NOW)
    row.status = "agency_review"
    await db_session.flush()
    assert (await queue.list_queue(db_session, filters, "default", 50, 0))[0][0].comments == 1
    detail = await queue.detail(db_session, row.id)
    assert detail.comments == 1 and {comment.text for comment in detail.thread} == {"refresh evidence", "Check who runs their PS team"}


async def test_research_that_fails_comes_back_to_the_same_decision(db_session):
    actor = await make_user(db_session, role="admin")
    row = await _waiting(db_session)
    await review.comment(db_session, actor, {"sales"}, [row.id], "refresh evidence", NOW)
    await rework.note_failure(db_session, SimpleNamespace(request={"sourcing_account_id": str(row.id)}), "Timed out", NOW)
    assert row.status == "agency_review" and row.review_loop_state == "failed"
