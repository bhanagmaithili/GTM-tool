"""Studio v2 answers (contract_version 1.0, shapes from the Marketing agent's real runs, MKT-V2-INPUT-CONTRACT-22NOV.md) are read into the draft, check and package the CRM takes in; failures say Studio's own reason; a slow webhook is never sent twice."""
from __future__ import annotations

from datetime import timedelta

import pytest

from gtm.integrations.studio import StudioError, StudioTimeout
from gtm.modules.content_sequences import agent_contract, checker, pipeline, v2_inputs, v2_results
from gtm.modules.sourcing import results, runs
from tests.gtm.sourcing_helpers import NOW, FakeStudio, run_through
from tests.gtm.test_gtm_sourcing_runs import studio  # noqa: F401  (fixture)


def _env(name: str, result: dict, status="succeeded", errors=None, calls=1) -> dict:
    return {"workflow": f"Mkt v2 {name}", "crm_run_id": "r1", "status": status, "errors": errors or [], "contract_version": "1.0", "result": result, "usage": {"agent_calls": calls}}


SOCIAL = _env("Social Drafter", {"posts": [{"label": "Founder draft: late go-lives come from repeated config work", "text": "Your go-live is late. The plan was fine.\n\nMost enterprise SaaS implementations slip because the same configuration work is repeated by hand.", "hook": "Your go-live is late. The plan was fine.",
                                             "hashtags": ["#Implementation"], "char_count": 875, "claims_used": [{"claim": "Beacon executes work inside the client product", "source": "F2"}]}, {"label": "Variant B", "text": "Second variant"}],
                               "open_questions": ["Voice sample was one line only. Is the founder voice casual?"], "markers_left": True, "truncated": False})
CHECK = _env("Checker", {"verdict": "fail", "checks": [{"id": "shape", "result": "fail", "detail": "Leftover markers remain in the body: '[to confirm]'", "fix": "Remove or resolve every bracketed marker"}, {"id": "c2", "result": "pass", "detail": "ok", "fix": ""}],
                         "claims": [{"claim": "Beacon.li is an implementation automation platform", "supported": True, "source": "approved_facts[0]"}], "open_questions": ["Can the proof point be supported?"]})
CHAT = _env("Internal Chat Packager", {"package": {"target": "internal-chat", "space": {"name": "Beacon team"}, "message_text": "Please share this post on your LinkedIn profile this week.", "captions": [{"label": "Caption A", "text": "Your go-live is late."}], "how_to_share": ["Open the link above."],
                                                    "link": {"url": "https://beacon.li/implementation?utm_source=internal-chat", "utm_campaign": "m1-employee-share-kit-202611-x"}, "char_count": 348, "approved_by": {"id": "a1", "name": "Approver One"}, "approved_at": "2026-11-22T00:00:00Z"}, "blocked": False, "open_questions": []})
BLOCKED = _env("Internal Chat Packager", {"blocked": True, "open_questions": []}, status="partial", errors=["package: blocked: the text still has [to confirm]"])


def test_a_social_drafters_posts_become_the_draft_with_a_title_and_notes():
    found = pipeline.answer(SOCIAL)
    drafts, _ = pipeline.draft_of(found)
    assert drafts[0]["body"].startswith("Your go-live is late.") and drafts[0]["title"].startswith("Founder draft")  # posts[0].text, title from its label
    assert "Voice sample was one line only" in drafts[0]["check"] and "Markers" in drafts[0]["check"] and "1 more variant" in drafts[0]["check"]
    assert agent_contract.answer_problem(agent_contract.CONTRACTS[("draft", "piece")], found, drafts[0], None) is None  # no hard failure for a social post (title from the label)
    bare = _env("Social Drafter", {"posts": [{"text": "A short one-line post with no label"}]})
    assert pipeline.draft_of(pipeline.answer(bare))[0][0]["title"] == "A short one-line post with no label"  # no label or hook: the first words


def test_the_other_drafters_are_read_too():
    for env, expect in ((_env("Email Drafter", {"subject": "Your go-live is late", "preheader": "p", "body_md": "Most late go-lives are not planning failures.", "cta": {}}), "Your go-live is late"),
                        (_env("Community Answer Drafter", {"answer_md": "Slipping go-lives usually come from the same few things.", "disclosure_note": "The poster must state that they work at Beacon."}), "Slipping go-lives"),
                        (_env("Script Drafter", {"title": "Why go-lives run late", "scenes": [{"n": 1, "spoken": "Your go-live slipped again."}, {"n": 2, "spoken": "The plan was fine."}]}), "Why go-lives run late")):
        found = pipeline.draft_of(pipeline.answer(env))[0]
        assert found and found[0]["body"] and found[0]["title"].startswith(expect)


def test_a_cut_off_answer_is_not_taken_as_a_draft():
    cut = _env("Social Drafter", {"posts": [{"text": "half a post"}], "truncated": True})
    assert agent_contract.answer_problem(agent_contract.CONTRACTS[("draft", "piece")], pipeline.answer(cut), pipeline.draft_of(pipeline.answer(cut))[0][0], None).startswith("Studio's answer was cut off")


def test_the_checkers_verdict_checks_claims_and_questions_reach_the_check_result():
    checked = checker.parse(pipeline.answer(CHECK))
    assert checked["verdict"] == "fail" and any("Leftover markers" in i["rule"] for i in checked["issues"]) and "claims" in str(checked["raw"])


def test_a_package_is_stored_whole_and_a_blocked_one_says_why():
    found = pipeline.answer(CHAT)
    assert pipeline.package_of(found)["message_text"].startswith("Please share") and pipeline.failure(found) is None
    assert v2_results.package_line(pipeline.package_of(found)) == "internal-chat, 58 characters ready"
    blocked = pipeline.answer(BLOCKED)
    assert pipeline.package_of(blocked) is None and "package: blocked: the text still has [to confirm]" in pipeline.package_reasons(blocked)  # result.blocked / errors[] are read


def test_a_failed_envelope_gives_studios_own_reason():
    assert results._errors_of({"status": "failed", "errors": ["brief: missing", "input: too large (92093 characters, max 60000)"]}) == "brief: missing; input: too large (92093 characters, max 60000)"
    assert results._errors_of({"errors": []}) == "" and results._errors_of(None) == ""


async def test_a_slow_named_agent_webhook_is_never_sent_twice(db_session, studio, monkeypatch):  # noqa: F811
    studio.fail_start = StudioTimeout("Studio did not answer in time when starting a workflow (ReadTimeout)")
    named = await runs.queue_run(db_session, "M1")
    real = runs.marketing_runs.is_named
    monkeypatch.setattr(runs.marketing_runs, "is_named", lambda key: key == named.job_slot or real(key))

    async def no_payload(session, run, now):
        return {}  # a named agent's content builder needs a content run: this test is about the send

    real_payload = runs._payload_for
    monkeypatch.setattr(runs, "_payload_for", lambda session, run, now: no_payload(session, run, now) if run.id == named.id else real_payload(session, run, now))
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(named)
    assert named.status == "running" and named.start_attempts == 0 and named.next_attempt_at is None  # waits for its callback; the sweeper ends it after 30 minutes
    # (every other slot keeps its retries: test_gtm_sourcing_runs covers the 503 schedule)
    assert issubclass(StudioTimeout, StudioError) and FakeStudio and run_through and pytest and v2_inputs and agent_contract


async def test_a_paid_answer_after_the_sweeper_gave_up_still_lands_the_draft(api, db_session, monkeypatch):
    import uuid
    from datetime import date, datetime

    from sqlalchemy import select

    from gtm.modules.content.models import ContentPieceRecord
    from gtm.modules.content_sequences import agent
    from gtm.modules.content_sequences.models import ContentRunRecord
    from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
    from tests.gtm.test_gtm_content_agent_binding import _channel, _queue_one, _tpl
    from tests.gtm.test_gtm_v2_inputs import BRIEF

    _channel(monkeypatch, on=True, setup=_tpl("social-drafter"))
    db_session.add(StudioJobSlotRecord(key="marketing.agent.social-drafter", kind="agent", schedule="", enabled=True, studio_id="id-sd"))
    await db_session.flush()
    _, run = await _queue_one(api, db_session)
    record = await db_session.get(ContentRunRecord, uuid.UUID(run["id"]))
    record.brief = BRIEF
    await db_session.flush()
    await agent.start_due(db_session, date(2026, 11, 18), datetime(2026, 11, 18, 9, 0))
    studio = (await db_session.scalars(select(StudioRunRecord))).all()[0]
    now = datetime(2026, 11, 18, 10, 0)
    await agent.finish(db_session, studio, status="failed", output=None, error="No result within 30 minutes.", now=now)  # the sweeper gave up
    studio.status = "no_result"
    await agent.finish(db_session, studio, status="succeeded", output=SOCIAL, error=None, now=now + timedelta(minutes=40))  # the paid answer arrives late
    piece = await db_session.get(ContentPieceRecord, record.piece_id)
    assert studio.status == "succeeded" and "Your go-live is late." in (piece.body or "")  # never silently dropped


async def test_a_recheck_through_a_named_agent_slot_is_seen_by_the_running_check(db_session):
    from types import SimpleNamespace

    from gtm.modules.content_sequences import recheck
    from gtm.modules.sourcing.models import StudioRunRecord

    db_session.add(StudioRunRecord(job_slot="marketing.agent.checker-short-formats", status="running", request={"stage": recheck.STAGE, "piece_id": "p-1"}))
    await db_session.flush()
    assert await recheck.running(db_session, SimpleNamespace(id="p-1")) is True and await recheck.running(db_session, SimpleNamespace(id="p-2")) is False  # the lock and the 10-minute unlock now cover it
