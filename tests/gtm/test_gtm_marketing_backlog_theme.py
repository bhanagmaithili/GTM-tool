"""Marketing backlog (X-8 P3): a content sequence run takes the channel's next Accepted idea as its theme; Scheduled with the run and piece, Done once the piece is posted; with none, nothing changes."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences import runner
from gtm.modules.content_sequences.models import ContentRunRecord
from gtm.modules.marketing_backlog import theme
from gtm.modules.marketing_backlog.models import BacklogEventRecord, BacklogItemRecord
from gtm.modules.tasks.repo import tasks
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_content_sequence_agent import _on, _setup, _the_run
from tests.gtm.test_gtm_marketing_backlog import agent_item, make_channel

STEPS = [{"kind": "theme_request", "offset_days": 0}, {"kind": "review", "offset_days": 2}]
CHANNEL = "LinkedIn company page"  # the channel name _setup gives the sequence


async def _accept(session, item, when):
    item.status, item.accepted_at = "accepted", when


async def test_a_run_takes_the_next_accepted_idea_as_its_theme_and_keeps_the_rest_for_the_next_run(api, db_session):
    sid, owner, mine, _, admin = await _setup(api, db_session, STEPS)
    await _on(api, admin, agent_on=False)
    channel = await make_channel(db_session, owner=owner, name=CHANNEL)
    first, second = await agent_item(db_session, channel, title="First idea", why_now="Searches are rising", target_phrase="implementation automation", audience="VP of PS"), await agent_item(db_session, channel, title="Second idea")
    skipped = await agent_item(db_session, channel, title="Only suggested")
    now = utc_now_naive()
    await _accept(db_session, second, now)
    await _accept(db_session, first, now.replace(year=now.year - 1))  # accepted earlier: it goes first
    await db_session.commit()
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    run = await _the_run(api, mine, sid)
    assert run["theme"] == "First idea" and "From the backlog: First idea" in run["notes"] and "Why now: Searches are rising" in run["notes"] and "Audience: VP of PS" in run["notes"]
    await db_session.refresh(first)
    assert (first.status, str(first.sequence_id), str(first.run_id)) == ("scheduled", sid, run["id"]) and first.piece_id is not None
    assert [e.kind for e in (await db_session.scalars(select(BacklogEventRecord).where(BacklogEventRecord.item_id == first.id))).all()] == ["scheduled"]
    described = (await db_session.scalars(select(tasks.c.description).where(tasks.c.title.like("Give the theme for%")))).all()
    assert len(described) == 1 and "pre-filled from the backlog" in described[0]  # the theme task stays and says so, so the person can change it

    assert await runner.sweep(db_session, date(2026, 11, 24)) == 1  # the next week's run takes the next idea
    assert (await api.get(f"/api/v2/content-sequences/{sid}", headers=mine)).json()["runs"][0]["theme"] == "Second idea"
    await db_session.refresh(skipped)
    assert skipped.status == "suggested"  # a Suggested idea is never taken


async def test_with_no_accepted_idea_or_no_matching_channel_the_run_is_exactly_as_before(api, db_session):
    sid, owner, mine, _, admin = await _setup(api, db_session, STEPS)
    await _on(api, admin, agent_on=False)
    other = await make_channel(db_session, owner=owner, name="Some other channel")
    idea = await agent_item(db_session, other, title="Not this channel's")
    await _accept(db_session, idea, utc_now_naive())
    await db_session.commit()
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    run = await _the_run(api, mine, sid)
    assert run["theme"] is None and not run["notes"]  # no channel of that name in the plan: the theme step asks the person
    await db_session.refresh(idea)
    assert idea.status == "accepted"

    channel = await make_channel(db_session, owner=owner, name=CHANNEL)
    assert await runner.sweep(db_session, date(2026, 11, 24)) == 1
    assert (await api.get(f"/api/v2/content-sequences/{sid}", headers=mine)).json()["runs"][0]["theme"] is None  # the channel exists but has nothing Accepted
    waiting = await agent_item(db_session, channel, title="Waiting for approval")
    await _accept(db_session, waiting, utc_now_naive())
    waiting.awaiting_approval = True
    await db_session.commit()
    assert await runner.sweep(db_session, date(2026, 12, 1)) == 1
    assert (await api.get(f"/api/v2/content-sequences/{sid}", headers=mine)).json()["runs"][0]["theme"] is None  # not until the approval step says yes


async def test_an_idea_is_done_once_its_piece_is_posted_and_goes_back_if_its_run_does_not_go_ahead(api, db_session):
    sid, owner, mine, _, admin = await _setup(api, db_session, STEPS)
    await _on(api, admin, agent_on=False)
    channel = await make_channel(db_session, owner=owner, name=CHANNEL)
    idea = await agent_item(db_session, channel, title="Posted idea")
    await _accept(db_session, idea, utc_now_naive())
    await db_session.commit()
    await runner.sweep(db_session, date(2026, 11, 18))
    run = (await db_session.scalars(select(ContentRunRecord))).one()
    await db_session.refresh(idea)
    assert idea.status == "scheduled" and idea.piece_id == run.piece_id and run.piece_id is not None
    assert await theme.sync(db_session, utc_now_naive()) == 0  # the piece is not posted yet
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    piece.status, piece.posted_at = "posted", utc_now_naive()
    await db_session.commit()
    await runner.sweep(db_session, date(2026, 11, 19))
    await db_session.refresh(idea)
    assert idea.status == "done"

    other = await agent_item(db_session, channel, title="Released idea")
    other.status, other.run_id = "scheduled", run.id
    await db_session.commit()
    assert await theme.release(db_session, run.id, utc_now_naive()) == 1
    await db_session.commit()  # release() leaves the commit to its caller
    await db_session.refresh(other)
    assert (other.status, other.run_id, other.sequence_id) == ("accepted", None, None)
    assert (await db_session.scalar(select(BacklogItemRecord.status).where(BacklogItemRecord.id == idea.id))) == "done"  # a done idea is left alone
