"""Account Research's Ignored view and Un-ignore (Annie's card, P1 5 Nov): every ignored or set-aside account across the motions."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.sourcing import ignored, review
from gtm.modules.sourcing.models import ReviewCommentRecord, SourcingAccountRecord
from tests.gtm.factories import bearer, make_account, make_user, token_for

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 11, 6, 4, 0)
TODAY = NOW.date()
SALES = {"sales", "partner"}


def row(name: str, motion: str = "M1", status: str = "ignored", reason: str | None = "not_a_fit", back: date | None = None, by=None, section: str = "sales", **extra) -> SourcingAccountRecord:
    return SourcingAccountRecord(
        section=section, motion=motion, domain=f"{name.lower()}.com", company_name=name, status=status, ignore_reason=reason if status == "ignored" else None, review_after=back,
        reviewed_by_id=by, reviewed_at=NOW - timedelta(days=1) if by else None, research={}, research_history=[], routing_notes=[], **extra,
    )  # fmt: skip


async def set_aside(session, by) -> SourcingAccountRecord:
    """As Data's 5 Nov set-aside left them: review later, a note from Rakesh, and Annie's revisit task."""
    company = await make_account(session, name="1Password", domain="1password.com")
    found = row("1Password", reason="review_later", back=date(2027, 5, 5), by=by, company_id=company)
    session.add(found)
    await session.flush()
    review.note_on(session, found, by, "Set aside by Rakesh (5 Nov cleanup, not_a_fit); comes back on 2027-05-05 for a fresh qualification.", "note", NOW - timedelta(days=1))
    await session.execute(
        text("INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, source, system_key, due_at, created_at, updated_at) VALUES (:id, 'company', :company, 'system', 'Revisit 1Password', 'open', 'medium', 'migration', :key, :due, :now, :now)"),
        {"id": uuid.uuid4(), "company": company, "key": f"migration:revisit:{found.id}", "due": datetime(2027, 5, 5), "now": NOW},
    )
    await session.flush()
    return found


async def test_the_view_lists_every_ignored_account_across_motions_with_who_when_and_why(db_session):
    rakesh, annie = await make_user(db_session, role="ceo", name="Rakesh"), await make_user(db_session, role="sdr", name="Annie")
    kept = await set_aside(db_session, rakesh)
    db_session.add_all([
        row("Acme", motion="M2", back=TODAY + timedelta(days=10), by=annie), row("Dup", motion="M4", reason="duplicate", by=annie), row("Old", reason="review_later", back=TODAY - timedelta(days=1), by=annie),
        row("Open", status="pending_review"), row("Partner", section="partner"), row("Test", is_test=True),
    ])  # fmt: skip
    await db_session.flush()

    page = await ignored.listed(db_session, "sales", TODAY, motion=None, reason=None, comes_back=None, by=None, q=None, sort="comes_back", limit=50, offset=0)

    assert [item.company_name for item in page.items] == ["Old", "Acme", "1Password", "Dup"]  # soonest back first, never last
    first = next(item for item in page.items if item.id == kept.id)
    assert (first.motion, first.reason, first.ignored_by.name, first.review_after) == ("M1", "review_later", "Rakesh", date(2027, 5, 5))
    assert first.note.startswith("Set aside by Rakesh") and first.note_by == "Rakesh"
    assert page.counts.all == 4 and page.counts.by_reason == {"not_a_fit": 1, "review_later": 2, "duplicate": 1}
    assert page.counts.by_motion == {"M1": 2, "M2": 1, "M4": 1}

    def names(**filters):
        return ignored.listed(db_session, "sales", TODAY, **{"motion": None, "reason": None, "comes_back": None, "by": None, "q": None, **filters}, sort="company", limit=50, offset=0)

    assert [item.company_name for item in (await names(motion="M1")).items] == ["1Password", "Old"]
    assert [item.company_name for item in (await names(comes_back="passed")).items] == ["Old"]
    assert [item.company_name for item in (await names(comes_back="soon")).items] == ["Acme"]
    assert [item.company_name for item in (await names(comes_back="never")).items] == ["Dup"]
    assert [item.company_name for item in (await names(by=rakesh)).items] == ["1Password"]
    assert [item.company_name for item in (await names(q="1pass")).items] == ["1Password"]
    reasons = await names(reason="review_later")
    assert reasons.total == 2 and reasons.counts.by_reason["not_a_fit"] == 1  # each count ignores its own filter


async def test_unignore_puts_it_back_for_review_notes_who_and_closes_the_revisit_task(db_session):
    rakesh, annie = await make_user(db_session, role="ceo", name="Rakesh"), await make_user(db_session, role="sdr", name="Annie Gupta")
    kept = await set_aside(db_session, rakesh)
    await db_session.commit()

    outcome = await ignored.unignore(db_session, annie, SALES, [kept.id], "Raised a round", NOW)

    assert outcome.changed == 1
    await db_session.refresh(kept)
    assert (kept.status, kept.ignore_reason, kept.review_after) == ("pending_review", None, None)
    latest = await db_session.scalar(select(ReviewCommentRecord).where(ReviewCommentRecord.sourcing_account_id == kept.id).order_by(ReviewCommentRecord.created_at.desc()).limit(1))
    assert (latest.author_id, latest.text) == (annie, "Un-ignored by Annie Gupta on 2026-11-06 (was review later), back for review: Raised a round")
    assert await db_session.scalar(text("SELECT status FROM tasks WHERE system_key = :key"), {"key": f"migration:revisit:{kept.id}"}) == "completed"

    again = await ignored.unignore(db_session, annie, SALES, [kept.id], None, NOW)
    assert again.changed == 0 and again.skipped == [{"company": "1Password", "reason": "Not ignored any more: pending review"}]


async def test_the_api_is_for_whoever_reviews_sales_sourcing(api, db_session):
    head = await make_user(db_session, role="sales_head", name="Head")
    rep = await make_user(db_session, role="sdr")
    kept = await set_aside(db_session, head)
    await db_session.commit()

    assert (await api.get("/api/v2/sourcing/ignored", params={"section": "sales"}, headers=bearer(token_for(rep, "sdr")))).status_code == 403
    assert (await api.post("/api/v2/sourcing/ignored/unignore", json={"ids": [str(kept.id)]}, headers=bearer(token_for(rep, "sdr")))).status_code == 403
    listed = await api.get("/api/v2/sourcing/ignored", params={"section": "sales", "motion": "M1"}, headers=bearer(token_for(head, "sales_head")))
    assert listed.status_code == 200 and [item["company_name"] for item in listed.json()["items"]] == ["1Password"]
    done = await api.post("/api/v2/sourcing/ignored/unignore", json={"ids": [str(kept.id)], "note": "Back"}, headers=bearer(token_for(head, "sales_head")))
    assert done.status_code == 200 and done.json() == {"changed": 1, "skipped": []}


async def test_every_reason_is_counted_so_the_counts_add_up(db_session):
    """Verify, 6 Nov: 560 shown but the reasons added up to 543. Agency's low fit and routed to Partnerships are reasons too; none is Other."""
    annie = await make_user(db_session, role="sdr", name="Annie")
    db_session.add_all([
        row("Fit", by=annie), row("Agency", reason="agency_low_fit", by=annie), row("Routed", reason="routed_to_partnerships", by=annie),
        row("Blank", reason=None, by=annie), row("Odd", reason="something_new", by=annie),
    ])  # fmt: skip
    await db_session.flush()

    def page(**filters):
        return ignored.listed(db_session, "sales", TODAY, **{"motion": None, "reason": None, "comes_back": None, "by": None, "q": None, **filters}, sort="company", limit=50, offset=0)

    everything = await page()
    assert everything.counts.by_reason == {"not_a_fit": 1, "agency_low_fit": 1, "routed_to_partnerships": 1, "other": 2}
    assert sum(everything.counts.by_reason.values()) == everything.total == 5
    assert {item.company_name: item.reason for item in everything.items}["Odd"] == "other"
    assert [item.company_name for item in (await page(reason="other")).items] == ["Blank", "Odd"]

    routed = next(item for item in everything.items if item.company_name == "Routed")
    outcome = await ignored.unignore(db_session, annie, SALES, [routed.id], None, NOW)
    assert outcome.changed == 0 and outcome.skipped == [{"company": "Routed", "reason": "It's with Partnerships: review it in Partner sourcing"}]
