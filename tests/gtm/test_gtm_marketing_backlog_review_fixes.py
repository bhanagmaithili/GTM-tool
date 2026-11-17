"""Marketing backlog (X-8), fixes from the cross-review: the answer's channel and key are the request's, a changed theme does not make the idea Done, a reject closes the approver's task, an idea waiting for approval cannot be edited, the weekly pass skips pointer channels, a bad piece id cannot stop the sweep."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences import runner
from gtm.modules.content_sequences.models import ContentRunRecord
from gtm.modules.marketing_backlog import intel, theme
from gtm.modules.marketing_backlog.models import BacklogEventRecord, BacklogItemRecord as Item
from gtm.modules.sourcing import results
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_content_sequence_agent import _on, _setup
from tests.gtm.test_gtm_marketing_backlog import URL, agent_item, make_channel, marketer
from tests.gtm.test_gtm_marketing_backlog_intel import _answer, _slot
from tests.gtm.test_gtm_marketing_backlog_theme import CHANNEL, STEPS, _accept
from tests.gtm.test_gtm_marketing_backlog_approval import _admin, _step_tasks

NOW = utc_now_naive()


async def test_an_answer_for_another_channel_is_refused_and_the_key_comes_from_the_request_so_a_reused_agent_key_skips_nothing(api, db_session):
    owner, _ = await marketer(db_session)
    channel, other = await make_channel(db_session, owner=owner), await make_channel(db_session, owner=owner, name="Blog articles")
    await _slot(db_session)
    wrong = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    await results.receive(db_session, _answer(wrong, other, suggestions=[{"title": "Meant for the other channel", "evidence": [{"url": "https://x.example/e", "type": "article", "note": "n"}], "fingerprint": "fp-x"}]), NOW)  # the run was queued for `channel`
    wrong = await db_session.get(StudioRunRecord, wrong.id)
    await db_session.refresh(wrong)
    assert wrong.status == "failed" and "different channel" in wrong.error
    assert (await db_session.scalars(select(Item).where(Item.source == "agent"))).all() == []  # nothing in either channel

    one = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    await results.receive(db_session, _answer(one, channel, key="weekly", suggestions=[{"title": "First week idea", "evidence": [{"url": "https://x.example/e", "type": "article", "note": "n"}], "fingerprint": "fp-1"}]), NOW)
    two = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    await results.receive(db_session, _answer(two, channel, key="weekly", suggestions=[{"title": "Second week idea", "evidence": [{"url": "https://x.example/e", "type": "article", "note": "n"}], "fingerprint": "fp-2"}]), NOW)  # the agent reused its key
    titles = {i.title for i in (await db_session.scalars(select(Item).where(Item.source == "agent"))).all()}
    assert titles == {"First week idea", "Second week idea"}  # both runs were taken in
    assert {i.idempotency_key for i in (await db_session.scalars(select(Item))).all()} == {one.request["idempotency_key"], two.request["idempotency_key"]}


async def test_a_direct_call_on_an_ingested_run_changes_nothing_and_an_answer_with_no_channel_still_uses_the_requests(api, db_session):
    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    await _slot(db_session)
    run = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    body = _answer(run, channel, suggestions=[{"title": "An idea", "evidence": [{"url": "https://x.example/e", "type": "article", "note": "n"}], "fingerprint": "fp-1"}])
    body.pop("channel_id")
    await results.receive(db_session, body, NOW)
    run = await db_session.get(StudioRunRecord, run.id)
    await db_session.refresh(run)
    assert run.status == "succeeded" and run.ingested_at is not None
    await intel.finish(db_session, run, status="failed", output=None, error="late failure", now=NOW)  # a replay or retry calling it directly
    assert (run.status, run.error) == ("succeeded", None) and len((await db_session.scalars(select(Item).where(Item.source == "agent"))).all()) == 1


async def test_the_weekly_pass_skips_a_channel_that_only_points_at_another_motion(api, db_session):
    owner, _ = await marketer(db_session)
    own, pointer = await make_channel(db_session, owner=owner), await make_channel(db_session, owner=owner, name="Events")
    pointer.points_to_motion = "events"
    await _slot(db_session)
    await db_session.commit()
    assert await intel.weekly(db_session, NOW) == 1
    assert [r.request["channel_id"] for r in (await db_session.scalars(select(StudioRunRecord))).all()] == [str(own.id)]


async def test_a_theme_the_person_changed_sends_the_idea_back_to_accepted_instead_of_marking_it_done(api, db_session):
    sid, owner, mine, _, admin = await _setup(api, db_session, STEPS)
    await _on(api, admin, agent_on=False)
    channel = await make_channel(db_session, owner=owner, name=CHANNEL)
    idea = await agent_item(db_session, channel, title="The idea the run took")
    await _accept(db_session, idea, NOW)
    await db_session.commit()
    await runner.sweep(db_session, date(2026, 11, 18))
    run = (await db_session.scalars(select(ContentRunRecord))).one()
    run.theme = "Something the person wrote instead"
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    piece.status, piece.posted_at = "posted", NOW
    await db_session.commit()
    assert await theme.sync(db_session, NOW + timedelta(days=1)) == 0
    await db_session.commit()  # sync() leaves the commit to its caller
    await db_session.refresh(idea)
    assert (idea.status, idea.run_id, idea.piece_id, idea.sequence_id) == ("accepted", None, None, None)  # still in the queue for the next run
    assert [e.kind for e in (await db_session.scalars(select(BacklogEventRecord).where(BacklogEventRecord.item_id == idea.id).order_by(BacklogEventRecord.created_at))).all()][-1] == "released"


async def test_one_bad_piece_id_on_a_run_does_not_stop_the_sync(api, db_session):
    sid, owner, mine, _, admin = await _setup(api, db_session, STEPS)
    await _on(api, admin, agent_on=False)
    channel = await make_channel(db_session, owner=owner, name=CHANNEL)
    idea = await agent_item(db_session, channel, title="Idea with a bad run value")
    await _accept(db_session, idea, NOW)
    await db_session.commit()
    await runner.sweep(db_session, date(2026, 11, 18))
    run = (await db_session.scalars(select(ContentRunRecord))).one()
    run.agent_piece_ids = ["not-a-uuid"]
    await db_session.commit()
    assert await theme.sync(db_session, NOW) == 0  # no ValueError
    await db_session.refresh(idea)
    assert idea.status == "scheduled"


async def test_rejecting_an_idea_that_waits_for_approval_closes_the_approvers_task_and_an_idea_that_waits_cannot_be_edited(api, db_session):
    owner, mine = await marketer(db_session)
    approver, theirs = await marketer(db_session)
    _, admin_headers = await _admin(db_session)
    channel = await make_channel(db_session, owner=owner)
    item = await agent_item(db_session, channel, title="Suggestion that waits")
    await db_session.commit()
    await api.put(f"{URL}/accept-step", headers=admin_headers, json={"on": True, "approver_id": str(approver)})
    assert (await api.post(f"{URL}/items/{item.id}/accept", headers=mine)).json()["awaiting_approval"] is True
    edit = await api.patch(f"{URL}/items/{item.id}", headers=mine, json={"title": "Changed after the approver was asked"})
    assert edit.status_code == 409 and "waiting for the approval step" in edit.text
    rejected = await api.post(f"{URL}/items/{item.id}/reject", headers=mine, json={"reason": "Not now"})
    assert (rejected.json()["status"], rejected.json()["awaiting_approval"]) == ("rejected", False)
    assert [t.status for t in await _step_tasks(db_session, item.id)] == ["dismissed"]  # the approver is no longer asked about a rejected idea
    assert (await api.post(f"{URL}/items/{item.id}/approve", headers=theirs)).status_code == 409
