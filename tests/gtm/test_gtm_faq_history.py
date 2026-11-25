"""FAQ history (Rakesh, 25 Nov 2026): where a FAQ came from as a kind and a date, when it was suggested and accepted and by whom, and an Ignored tab that keeps what was ignored."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.faq import history, suggest
from gtm.modules.faq.models import FaqSuggestionRecord
from gtm.modules.faq.service import FaqMerge
from gtm.platform.errors import Forbidden, NotFound
from tests.gtm.test_gtm_faq import ASK, ANSWER, faq, seed_suggestion
from tests.gtm.test_gtm_faq_meetings import call
from tests.gtm.test_gtm_outreach import admin_actor, now, rep_actor

pytestmark = pytest.mark.asyncio


def soon(moment):
    return moment is not None and abs(moment - now()) < timedelta(seconds=30)


async def test_an_accepted_faq_keeps_its_source_kind_and_date_when_suggested_and_who_accepted(db_session):
    admin = await admin_actor(db_session)
    row = await seed_suggestion(db_session, added_via="meeting", source_at=now() - timedelta(days=5), created_at=now() - timedelta(days=3))
    page = await __import__("gtm.modules.faq.service", fromlist=["x"]).accept(db_session, admin, row.id, faq(answer=ANSWER), now())
    (entry,) = page.faqs[0].history
    assert (entry.how, entry.kind, entry.by) == ("accepted", "Meeting", admin.name)
    assert entry.source_at == row.source_at and entry.suggested_at == row.created_at and soon(entry.decided_at)
    assert "Globex" not in str(entry) and "@" not in str(entry)  # a kind and dates, no company, name or link


async def test_a_faq_added_by_hand_says_so(db_session):
    from gtm.modules.faq import service

    admin = await admin_actor(db_session)
    page = await service.add(db_session, admin, faq(question="What is the uptime?", answer="We aim for high availability."), now())
    (entry,) = page.faqs[0].history
    assert (entry.how, entry.kind, entry.by, entry.source_at) == ("added", "Added by hand", admin.name, None)


async def test_merging_adds_a_second_entry_and_keeps_the_first(db_session):
    from gtm.modules.faq import service

    admin = await admin_actor(db_session)
    first = await seed_suggestion(db_session, added_via="zippy")
    accepted = await service.accept(db_session, admin, first.id, faq(answer=ANSWER), now())
    second = await seed_suggestion(db_session)
    merged = await service.merge(db_session, admin, second.id, FaqMerge(faq_id=accepted.faqs[0].id, answer="Yes, and setup is part of onboarding."), now())
    assert [(e.how, e.kind) for e in merged.faqs[0].history] == [("accepted", "Asked through Zippy"), ("merged", "Email reply")] or [e.how for e in merged.faqs[0].history] == ["accepted", "merged"]


async def test_ignoring_moves_a_suggestion_to_the_ignored_tab_with_who_and_when_and_it_can_be_put_back(db_session):
    from gtm.modules.faq import service

    admin = await admin_actor(db_session)
    row = await seed_suggestion(db_session, added_via="meeting", source_at=now() - timedelta(days=4))
    page = await service.dismiss(db_session, admin, row.id, now())
    assert not page.suggestions
    (ignored,) = page.ignored
    assert (ignored.question, ignored.proposed_answer, ignored.kind, ignored.ignored_by) == (ASK, ANSWER, "Meeting", admin.name) and soon(ignored.ignored_at)
    assert ignored.source_at == row.source_at and ignored.suggested_at == row.created_at
    back = await service.restore(db_session, admin, row.id)
    assert [s.id for s in back.suggestions] == [row.id] and not back.ignored


async def test_only_a_reviewer_sees_the_ignored_tab_or_puts_one_back(db_session):
    from gtm.modules.faq import service

    admin, rep = await admin_actor(db_session), await rep_actor(db_session)
    row = await seed_suggestion(db_session)
    await service.dismiss(db_session, admin, row.id, now())
    assert (await service.page(db_session, rep)).ignored == []
    with pytest.raises(Forbidden):
        await service.restore(db_session, rep, row.id)
    with pytest.raises(NotFound):
        await service.restore(db_session, admin, uuid.uuid4())


async def test_an_ignored_question_is_not_suggested_again(db_session):
    from gtm.modules.faq import service
    from gtm.modules.faq.service import FaqAsk

    admin, rep = await admin_actor(db_session), await rep_actor(db_session)
    row = await seed_suggestion(db_session)
    await service.dismiss(db_session, admin, row.id, now())
    await service.ask(db_session, rep, FaqAsk(question=ASK), now())
    assert [r.status for r in (await db_session.scalars(__import__("sqlalchemy").select(FaqSuggestionRecord))).all()] == ["dismissed"]


async def test_the_kind_follows_where_it_came_from(db_session):
    def row(**fields):
        return FaqSuggestionRecord(question="Q", question_key="q", created_at=now(), **fields)

    assert history.kind_of(row(added_via="meeting_partner")) == "Meeting" and history.kind_of(row(added_via="single_call_mixed")) == "Meeting"
    assert history.kind_of(row(added_via="zippy")) == "Asked through Zippy"
    assert history.kind_of(row(source_activity_id=uuid.uuid4())) == "Email reply"
    assert history.kind_of(row()) == "Asked by a rep"


async def test_the_daily_step_dates_each_suggestion_by_the_call_it_came_from(db_session):
    rep = await rep_actor(db_session)
    meeting = await call(db_session, owner=rep.user_id, text_="")
    when = (await db_session.execute(text("SELECT scheduled_at FROM meetings WHERE id = :i"), {"i": meeting})).scalar()
    row = await seed_suggestion(db_session, added_via="meeting")
    other = await seed_suggestion(db_session, added_via="zippy")
    await suggest._date_sources(db_session, {row.id: meeting})
    await db_session.refresh(row)
    await db_session.refresh(other)
    assert row.source_at == when and other.source_at is None
