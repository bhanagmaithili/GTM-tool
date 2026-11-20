"""Backlog walk fix 58 (B3): an idea that became a piece is Used. The idea records its piece the moment the run has one, and is Done once that piece is approved (or posted), not only posted."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences.models import ContentRunRecord, ContentSequenceRecord
from gtm.modules.content_sequences import runner
from gtm.modules.marketing_backlog import theme
from gtm.modules.marketing_backlog.models import BacklogEventRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_content_sequence_agent import _on, _setup
from tests.gtm.test_gtm_marketing_backlog import agent_item, make_channel
from tests.gtm.test_gtm_marketing_backlog_theme import CHANNEL, STEPS, _accept


async def _scheduled_idea(api, db_session):
    sid, owner, mine, _, admin = await _setup(api, db_session, STEPS)
    await _on(api, admin, agent_on=False)
    channel = await make_channel(db_session, owner=owner, name=CHANNEL)
    idea = await agent_item(db_session, channel, title="Pillar idea")
    await _accept(db_session, idea, utc_now_naive())
    await db_session.commit()
    await runner.sweep(db_session, date(2026, 11, 18))
    run = (await db_session.scalars(select(ContentRunRecord))).one()
    await db_session.refresh(idea)
    return idea, run, channel


async def test_an_approved_piece_makes_its_idea_used_before_it_is_posted_but_a_draft_does_not(api, db_session):
    idea, run, channel = await _scheduled_idea(api, db_session)
    assert idea.status == "scheduled"
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    piece.status = "draft"
    await db_session.commit()
    assert await theme.sync(db_session, utc_now_naive()) == 0  # drafted, not approved: still Up next
    piece.status = "approved"
    await db_session.commit()
    assert await theme.sync(db_session, utc_now_naive()) == 1
    await db_session.commit()
    await db_session.refresh(idea)
    assert idea.status == "done" and idea.piece_id == piece.id
    from gtm.modules.marketing_backlog import service

    counters = await service.counters(db_session, channel.id)
    assert (counters.done, counters.scheduled) == (1, 0)  # the Used & rejected tab counts it


async def test_the_idea_records_its_piece_when_the_run_gets_one_and_only_for_its_own_run(api, db_session):
    idea, run, channel = await _scheduled_idea(api, db_session)
    other = await agent_item(db_session, channel, title="Someone else's idea")
    other.status, other.run_id = "scheduled", None
    idea.piece_id = None  # as the old take-before-the-piece path left it
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    run.piece_id, run.agent_piece_ids = None, [str(piece.id)]
    await db_session.commit()
    assert await theme.link_piece(db_session, run, utc_now_naive()) == 1
    await db_session.commit()
    await db_session.refresh(idea)
    await db_session.refresh(other)
    assert idea.piece_id == piece.id and other.piece_id is None
    assert await theme.link_piece(db_session, run, utc_now_naive()) == 0  # once: a linked idea is not touched again
    kinds = [e.kind for e in (await db_session.scalars(select(BacklogEventRecord).where(BacklogEventRecord.item_id == idea.id))).all()]
    assert "linked" in kinds


async def test_a_run_with_no_piece_links_nothing(api, db_session):
    idea, run, _ = await _scheduled_idea(api, db_session)
    idea.piece_id = None
    run.piece_id, run.agent_piece_ids = None, []
    await db_session.commit()
    assert await theme.link_piece(db_session, run, utc_now_naive()) == 0


async def test_a_theme_typed_in_an_accepted_ideas_own_words_uses_that_idea(api, db_session):
    idea, run, channel = await _scheduled_idea(api, db_session)
    await theme.release(db_session, run.id, utc_now_naive())  # the run's own idea goes back; the person then types another idea's words as the theme
    same = await agent_item(db_session, channel, title="SaaS Implementation Automation: From Manual Tasks to Repeatable Execution")
    await _accept(db_session, same, utc_now_naive())
    run.theme = "saas implementation automation - from manual tasks to repeatable execution!"
    await db_session.commit()
    seq = await db_session.get(ContentSequenceRecord, run.sequence_id)
    taken = await theme.adopt(db_session, seq, run, utc_now_naive())
    await db_session.commit()
    await db_session.refresh(same)
    assert taken is not None and taken.id == same.id
    assert (same.status, same.run_id, same.sequence_id) == ("scheduled", run.id, seq.id)
    assert await theme.adopt(db_session, seq, run, utc_now_naive()) is None  # the run has its idea now: no second one is taken


async def test_nothing_is_adopted_for_an_empty_theme_other_words_or_a_run_that_has_its_idea(api, db_session):
    idea, run, channel = await _scheduled_idea(api, db_session)
    other = await agent_item(db_session, channel, title="A different idea entirely")
    await _accept(db_session, other, utc_now_naive())
    await db_session.commit()
    seq = await db_session.get(ContentSequenceRecord, run.sequence_id)
    run.theme = "A different idea entirely"
    assert await theme.adopt(db_session, seq, run, utc_now_naive()) is None  # the run already has its own idea
    await theme.release(db_session, run.id, utc_now_naive())
    run.theme = "Words no idea has"
    assert await theme.adopt(db_session, seq, run, utc_now_naive()) is None
    run.theme = ""
    assert await theme.adopt(db_session, seq, run, utc_now_naive()) is None
    await db_session.refresh(other)
    assert other.status == "accepted"
