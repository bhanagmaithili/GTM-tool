"""Reviewing researched accounts: decisions saved at once, and a comment starting a re-research that comes back."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from gtm.modules.sourcing import known, review, runs
from gtm.modules.sourcing.models import ReviewCommentRecord, SourcingAccountRecord, StudioRunRecord
from gtm.platform.identity import UserPermissionRecord
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.sourcing_helpers import NOW, FakeStudio, account, output, rows, run_through, wire_agents

SALES = {"sales", "partner"}
AGENT = "agent-sourcing.rework"


@pytest.fixture
def studio() -> FakeStudio:
    return FakeStudio()


async def queued(session, studio, *domains: str, **kwargs) -> list[SourcingAccountRecord]:
    """Accounts in a queue with their review loops started, as they are a minute after a run ends."""
    await run_through(session, studio, kwargs.pop("motion", "M1"), output([account(domain, domain.split(".")[0].title()) for domain in domains]), **kwargs)
    found = {row.domain: row for row in await rows(session)}
    return [found[domain] for domain in domains]


async def rework_runs(session, row) -> list[StudioRunRecord]:
    return list((await session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == "sourcing.rework", StudioRunRecord.request["sourcing_account_id"].astext == str(row.id)).order_by(StudioRunRecord.queued_at).execution_options(populate_existing=True))).all())


def agent_calls(studio: FakeStudio) -> list[dict]:
    return [payload for target, payload in studio.started if target == AGENT]


async def test_an_account_starts_no_workflow_of_its_own(db_session, studio):
    acme, = await queued(db_session, studio, "acme.com")
    started = len(studio.started)
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(acme)
    assert acme.review_loop_state == "none" and acme.review_execution_id is None and len(studio.started) == started


async def test_approve_moves_to_backlog(db_session, studio):
    actor = await make_user(db_session, role="sdr")
    acme, beta = await queued(db_session, studio, "acme.com", "beta.com")

    outcome = await review.approve(db_session, actor, SALES, [acme.id, beta.id], NOW)

    assert outcome.changed == 2 and not outcome.skipped
    assert (acme.status, acme.backlog_at, acme.reviewed_by_id, acme.reviewed_at) == ("approved", NOW, actor, NOW)

    # A second press changes nothing and says why.
    again = await review.approve(db_session, actor, SALES, [acme.id], NOW)
    assert again.changed == 0 and again.skipped == [{"company": "Acme", "reason": "Already approved"}]


@pytest.mark.parametrize(
    ("reason", "chosen", "after"),
    [
        ("not_a_fit", None, date(2027, 4, 30)),
        ("review_later", None, date(2027, 1, 30)),
        ("review_later", date(2026, 12, 25), date(2026, 12, 25)),
        ("duplicate", None, None),
        ("other", None, None),
    ],
)
async def test_ignore_sets_when_it_comes_back(db_session, studio, reason, chosen, after):
    actor = await make_user(db_session, role="sdr")
    acme, = await queued(db_session, studio, "acme.com")

    await review.ignore(db_session, actor, SALES, [acme.id], reason, chosen, " Not now ", NOW)

    assert (acme.status, acme.ignore_reason, acme.review_after) == ("ignored", reason, after)
    note = (await review.thread(db_session, acme.id))[0]
    assert (note.purpose, note.text, note.author_id) == ("note", "Not now", actor)
    # An ignored account stays out of research until its date, or for good with none.
    assert "acme.com" in (await known.build(db_session, NOW.date())).domains
    if after:
        assert "acme.com" not in (await known.build(db_session, after)).domains


async def test_a_review_date_in_the_past_is_refused(db_session, studio):
    from gtm.platform.errors import Unprocessable

    actor = await make_user(db_session, role="sdr")
    acme, = await queued(db_session, studio, "acme.com")
    with pytest.raises(Unprocessable):
        await review.ignore(db_session, actor, SALES, [acme.id], "review_later", NOW.date(), None, NOW)
    assert acme.status == "pending_review"


async def test_comment_asks_for_rework_and_keeps_the_thread(db_session, studio):
    actor = await make_user(db_session, role="sdr")
    acme, = await queued(db_session, studio, "acme.com")

    await review.comment(db_session, actor, SALES, [acme.id], "  Check the PS team size ", NOW)

    assert acme.status == "rework_requested"
    await wire_agents(db_session, "sourcing.rework")
    await runs.tick(db_session, studio, NOW)
    call, = agent_calls(studio)
    assert (call["mode"], call["domain"], call["comments"]) == ("REWORK", "acme.com", ["Check the PS team size"]) and call["crm_run_id"]
    comment = (await review.thread(db_session, acme.id))[0]
    assert (comment.type, comment.purpose, comment.text, comment.round) == ("text", "comment", "Check the PS team size", 1)


async def test_test_rows_and_other_sections_are_not_reviewable(db_session, studio):
    from gtm.platform.errors import Forbidden, NotFound

    actor = await make_user(db_session, role="sdr")
    test_row, = await queued(db_session, studio, "testrow.com", mock_run=True)
    outcome = await review.approve(db_session, actor, SALES, [test_row.id], NOW)
    assert outcome.changed == 0 and "Test runs" in outcome.skipped[0]["reason"]

    acme, = await queued(db_session, studio, "acme.com")
    with pytest.raises(Forbidden):
        await review.approve(db_session, actor, {"partner"}, [acme.id], NOW)
    assert acme.status == "pending_review"
    with pytest.raises(NotFound):
        await review.approve(db_session, actor, SALES, [actor], NOW)


async def test_rework_comes_back_as_resubmitted_with_history(db_session, studio):
    actor = await make_user(db_session, role="sdr")
    acme, = await queued(db_session, studio, "acme.com")
    original = dict(acme.research)
    await wire_agents(db_session, "sourcing.rework")
    await review.comment(db_session, actor, SALES, [acme.id], "Check the size", NOW)
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(acme)
    assert acme.status == "rework_requested" and len(agent_calls(studio)) == 1

    # Waiting for the agent, it isn't asked twice.
    await runs.tick(db_session, studio, NOW + timedelta(minutes=1))
    assert len(agent_calls(studio)) == 1

    run, = await rework_runs(db_session, acme)
    redone = {**original, "icp_fit": 9, "tier": "B", "changes": ["ICP fit raised to 9"], "comment_addressed": "Checked it"}
    studio.finish(str(run.id), redone)
    await runs.tick(db_session, studio, NOW + timedelta(minutes=5))
    await db_session.refresh(acme)

    assert (acme.status, acme.icp_fit, acme.tier, acme.review_round) == ("resubmitted", 9, "B", 2)
    assert acme.research["changes"] == ["ICP fit raised to 9"]
    assert acme.research_history[0]["research"]["icp_fit"] == 8 and acme.research_history[0]["round"] == 1

    # The same result again changes nothing, and resubmitted accounts can go round again.
    studio.finish(str(run.id), redone)
    await runs.tick(db_session, studio, NOW + timedelta(minutes=6))
    assert len(acme.research_history) == 1
    await review.comment(db_session, actor, SALES, [acme.id], "One more", NOW + timedelta(minutes=7))
    await runs.tick(db_session, studio, NOW + timedelta(minutes=8))
    await db_session.refresh(acme)
    assert acme.status == "rework_requested" and len(acme.research_history) == 1 and agent_calls(studio)[-1]["comments"] == ["One more"]
    comment = (await review.thread(db_session, acme.id))[-1]
    assert comment.round == 2


async def test_a_comment_waits_for_the_agent_to_be_set_up(db_session, studio):
    actor = await make_user(db_session, role="sdr")
    acme, = await queued(db_session, studio, "acme.com")
    await review.comment(db_session, actor, SALES, [acme.id], "Check", NOW)
    await runs.tick(db_session, studio, NOW)
    assert agent_calls(studio) == [] and acme.status == "rework_requested"
    await wire_agents(db_session, "sourcing.rework")
    await runs.tick(db_session, studio, NOW + timedelta(minutes=1))
    assert len(agent_calls(studio)) == 1


async def test_a_failed_rework_hands_the_account_back(db_session, studio):
    actor = await make_user(db_session, role="sdr")
    acme, = await queued(db_session, studio, "acme.com")
    await wire_agents(db_session, "sourcing.rework")
    await review.comment(db_session, actor, SALES, [acme.id], "Check", NOW)
    await runs.tick(db_session, studio, NOW)
    run, = await rework_runs(db_session, acme)
    studio.finish(str(run.id), {}, status="failed", error="AI step timed out")

    await runs.tick(db_session, studio, NOW + timedelta(minutes=1))
    await db_session.refresh(acme)

    assert (acme.status, acme.review_loop_state, acme.review_loop_error) == ("pending_review", "failed", "AI step timed out")
    await review.approve(db_session, actor, SALES, [acme.id], NOW + timedelta(minutes=2))
    assert acme.status == "approved"


async def test_a_spoken_comment_reaches_studio_once_transcribed(db_session, studio):
    actor = await make_user(db_session, role="sdr")
    acme, beta = await queued(db_session, studio, "acme.com", "beta.com")
    await wire_agents(db_session, "sourcing.rework")

    audio_id, outcome = await review.add_voice(db_session, actor, SALES, [acme.id, beta.id], b"sound", "audio/webm", "comment", NOW)

    assert outcome.changed == 2 and acme.status == "rework_requested"
    await runs.tick(db_session, studio, NOW)
    assert agent_calls(studio) == []  # The agent reads the words, and there aren't any yet.

    assert await review.finish_transcript(db_session, audio_id, " Check the size ", None, NOW) == 2
    await runs.tick(db_session, studio, NOW + timedelta(minutes=1))
    assert [call["comments"] for call in agent_calls(studio)] == [["Check the size"], ["Check the size"]]
    comment = (await review.thread(db_session, acme.id))[0]
    assert (comment.type, comment.text, comment.transcript_status, comment.audio_id) == ("voice", "Check the size", "done", audio_id)


async def test_a_failed_transcription_sends_nothing_and_hands_it_back(db_session, studio):
    actor = await make_user(db_session, role="sdr")
    acme, = await queued(db_session, studio, "acme.com")
    await wire_agents(db_session, "sourcing.rework")
    audio_id, _ = await review.add_voice(db_session, actor, SALES, [acme.id], b"sound", "audio/webm", "comment", NOW)

    await review.finish_transcript(db_session, audio_id, None, "Transcription failed.", NOW)

    assert acme.status == "pending_review"
    comment = (await review.thread(db_session, acme.id))[0]
    assert (comment.transcript_status, comment.transcript_error) == ("failed", "Transcription failed.")
    await runs.tick(db_session, studio, NOW)
    assert agent_calls(studio) == []


async def test_silence_counts_as_a_failed_transcription(db_session, studio):
    actor = await make_user(db_session, role="sdr")
    acme, = await queued(db_session, studio, "acme.com")
    audio_id, _ = await review.add_voice(db_session, actor, SALES, [acme.id], b"sound", "audio/webm", "comment", NOW)

    await review.finish_transcript(db_session, audio_id, "   ", None, NOW)

    assert acme.status == "pending_review"
    assert "No speech" in (await review.thread(db_session, acme.id))[0].transcript_error


async def test_a_spoken_note_beside_a_decision_changes_nothing(db_session, studio):
    actor = await make_user(db_session, role="sdr")
    acme, = await queued(db_session, studio, "acme.com")
    await review.ignore(db_session, actor, SALES, [acme.id], "other", None, None, NOW)

    audio_id, outcome = await review.add_voice(db_session, actor, SALES, [acme.id], b"sound", "audio/webm", "note", NOW)
    await review.finish_transcript(db_session, audio_id, "Was a partner", None, NOW)

    assert outcome.changed == 1 and acme.status == "ignored"


async def test_a_transcription_that_lost_its_worker_says_so(db_session, studio):
    actor = await make_user(db_session, role="sdr")
    acme, = await queued(db_session, studio, "acme.com")
    await review.add_voice(db_session, actor, SALES, [acme.id], b"sound", "audio/webm", "comment", NOW)

    await review.fail_stale_transcripts(db_session, NOW + timedelta(minutes=29))
    assert acme.status == "rework_requested"
    await review.fail_stale_transcripts(db_session, NOW + timedelta(minutes=31))
    assert acme.status == "pending_review"
    assert (await review.thread(db_session, acme.id))[0].transcript_status == "failed"


async def test_the_review_api_checks_each_section_and_reports_the_thread(api, db_session, studio):
    reviewer = await make_user(db_session, role="sdr", name="Annie Reviewer")
    partner = await make_user(db_session, role="sdr")
    db_session.add_all([UserPermissionRecord(user_id=reviewer, capability="review_sales_sourcing", allowed=True), UserPermissionRecord(user_id=partner, capability="review_partner_sourcing", allowed=True)])
    await db_session.flush()
    headers, other = bearer(token_for(reviewer, "sdr")), bearer(token_for(partner, "sdr"))
    acme, beta, gamma = await queued(db_session, studio, "acme.com", "beta.com", "gamma.com")

    assert (await api.post("/api/v2/sourcing/queue/approve", json={"ids": [str(acme.id)]}, headers=other)).status_code == 403
    approved = await api.post("/api/v2/sourcing/queue/approve", json={"ids": [str(acme.id)]}, headers=headers)
    assert approved.status_code == 200 and approved.json() == {"changed": 1, "skipped": []}
    ignored = await api.post("/api/v2/sourcing/queue/ignore", json={"ids": [str(beta.id)], "reason": "review_later", "comment": "Next year"}, headers=headers)
    assert ignored.json()["changed"] == 1
    assert (await api.post("/api/v2/sourcing/queue/ignore", json={"ids": [str(beta.id)], "reason": "nope"}, headers=headers)).status_code == 422
    commented = await api.post("/api/v2/sourcing/queue/comment", json={"ids": [str(gamma.id)], "text": "Look again"}, headers=headers)
    assert commented.json()["changed"] == 1

    assert (await api.get(f"/api/v2/sourcing/queue/{gamma.id}", headers=other)).status_code == 403
    detail = (await api.get(f"/api/v2/sourcing/queue/{gamma.id}", headers=headers)).json()
    assert detail["status"] == "rework_requested" and detail["comments"] == 1
    assert detail["thread"][0]["text"] == "Look again" and detail["thread"][0]["author"]["name"] == "Annie Reviewer"
    assert detail["deliveries"] == []

    queue = (await api.get("/api/v2/sourcing/queue", params={"section": "sales", "motion": "M1"}, headers=headers)).json()
    assert [(item["company_name"], item["comments"]) for item in queue["items"]] == [("Gamma", 1)]
    overview = (await api.get("/api/v2/sourcing/overview", params={"section": "sales"}, headers=headers)).json()
    assert set(overview["ignore_defaults"]) == {"not_a_fit", "review_later"}


async def test_a_recording_plays_only_for_its_section(api, db_session, studio):
    reviewer = await make_user(db_session, role="sdr")
    db_session.add(UserPermissionRecord(user_id=reviewer, capability="review_sales_sourcing", allowed=True))
    outsider = await make_user(db_session, role="ae")
    await db_session.flush()
    acme, = await queued(db_session, studio, "acme.com")
    await review.add_voice(db_session, reviewer, SALES, [acme.id], b"sound-bytes", "audio/webm", "comment", NOW)
    comment_id = (await db_session.scalars(select(ReviewCommentRecord.id).where(ReviewCommentRecord.sourcing_account_id == acme.id))).one()

    played = await api.get(f"/api/v2/sourcing/comments/{comment_id}/audio", headers=bearer(token_for(reviewer, "sdr")))
    assert played.status_code == 200 and played.content == b"sound-bytes" and played.headers["content-type"].startswith("audio/webm")
    assert (await api.get(f"/api/v2/sourcing/comments/{comment_id}/audio", headers=bearer(token_for(outsider, "ae")))).status_code == 403


