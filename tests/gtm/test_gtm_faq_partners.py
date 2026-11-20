"""One FAQ list for everyone: Partnerships calls and replies feed the same suggestions as Sales', under the same privacy rules."""
from __future__ import annotations

import uuid

from sqlalchemy import select, text

from gtm.modules.faq import service, suggest
from gtm.modules.faq import meetings_source as source
from gtm.modules.faq.models import FaqSuggestionRecord
from gtm.modules.mailboxes.privacy import UnsyncedMailboxesRecord
from tests.gtm.test_gtm_faq import two_threads
from tests.gtm.test_gtm_faq_bell import bells
from tests.gtm.test_gtm_faq_meetings import Q, call, transcript, two_calls
from tests.gtm.test_gtm_outreach import admin_actor, email_step, now, rep_actor, sequence_with


async def rows(session):
    return list((await session.scalars(select(FaqSuggestionRecord))).all())


async def test_partner_calls_with_three_questions_give_suggestions_in_the_same_list(db_session):
    admin, rep = await admin_actor(db_session), await rep_actor(db_session)
    await two_calls(db_session, rep.user_id, workspace="partner")
    assert await suggest.run(db_session, now()) == 3
    found = await rows(db_session)
    assert {r.question for r in found} == set(Q) and {r.added_via for r in found} == {"meeting_partner"} and {r.workspace for r in found} == {"both"}
    assert len((await service.page(db_session, admin)).suggestions) == 3, "the same page the Sales calls' suggestions are on"
    assert [r.title for r in await bells(db_session, admin.user_id)] == ["3 new FAQ suggestions to review"]


async def test_a_question_asked_in_a_sales_call_and_a_partner_call_is_one_mixed_suggestion_for_both_reviewer_sets(db_session):
    rep = await rep_actor(db_session)
    await call(db_session, owner=rep.user_id, text_=transcript())
    await call(db_session, owner=rep.user_id, text_=transcript((2, 0, 1)), workspace="partner")
    assert await suggest.run(db_session, now()) == 3
    assert {(r.added_via, r.asked_count) for r in await rows(db_session)} == {("meeting_mixed", 2)}


async def test_partner_calls_that_are_internal_ignored_or_not_synced_give_nothing(db_session):
    rep = await rep_actor(db_session)
    owner = rep.user_id
    await two_calls(db_session, owner, internal=True, workspace="partner")
    ignored = await call(db_session, owner=owner, text_=transcript(), workspace="partner")
    await db_session.execute(text("INSERT INTO meeting_ignores (id, meeting_id, created_by_id, created_at) VALUES (:i, :m, :u, :n)"), {"i": uuid.uuid4(), "m": ignored, "u": owner, "n": now()})
    await db_session.flush()
    assert await suggest.run(db_session, now()) == 0 and await rows(db_session) == []


async def test_a_not_synced_partner_reps_calls_and_replies_are_never_read(db_session):
    rep = await rep_actor(db_session)
    await two_calls(db_session, rep.user_id, workspace="partner")
    await two_threads(db_session, rep)
    await mark_partner_replies(db_session, rep)
    row = await db_session.get(UnsyncedMailboxesRecord, 1)
    if row is None:
        db_session.add(UnsyncedMailboxesRecord(id=1, user_ids=[str(rep.user_id)]))
    else:
        row.user_ids = [str(rep.user_id)]
    await db_session.flush()
    assert await source.candidates(db_session, now()) == [] and await suggest.run(db_session, now()) == 0 and await rows(db_session) == []


async def mark_partner_replies(session, rep):
    """Enrol every person in a Partnerships campaign (the workspace a reply belongs to)."""
    sequence = await sequence_with(session, rep, [email_step()])
    for (contact,) in (await session.execute(text("SELECT DISTINCT contact_id FROM activities WHERE contact_id IS NOT NULL"))).all():
        await session.execute(text("INSERT INTO enrollments (id, contact_id, sequence_id, workspace, enrolled_by, enrolled_at, status, current_step) VALUES (:i, :c, :s, 'partner', :u, :n, 'active', 1)"), {"i": uuid.uuid4(), "c": contact, "s": sequence, "u": rep.user_id, "n": now()})
    await session.flush()


async def test_a_partner_reps_reply_and_answer_become_a_suggestion_marked_partner(db_session):
    rep = await rep_actor(db_session)
    await two_threads(db_session, rep)
    await mark_partner_replies(db_session, rep)
    assert await suggest.run(db_session, now()) == 1
    row = (await rows(db_session))[0]
    assert row.workspace == "both" and row.added_via == "email_partner" and row.asked_count == 2


async def test_sales_replies_stay_unmarked_and_visible_to_both(db_session):
    rep = await rep_actor(db_session)
    await two_threads(db_session, rep)
    assert await suggest.run(db_session, now()) == 1
    row = (await rows(db_session))[0]
    assert row.workspace == "both" and row.added_via is None
