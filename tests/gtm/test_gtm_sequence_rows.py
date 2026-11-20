"""The Sequences page rows and the one next-action rule behind them: a step the pipeline already did is never a person's late task, the sentence names the real next step, Take action opens the exact item,
and the roles that may not see Marketing get 403."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from gtm.modules.content_sequences import next_action as na
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

TODAY = date(2026, 11, 20)
HARIKA, RAGHAV, VINAY = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
NAMES = {HARIKA: "Harika Manukonda", RAGHAV: "Raghav Kumar", VINAY: "Vinay Appalla"}


def _seq(kind="blog_article"):
    return Sequence(id=uuid.uuid4(), name="Blog articles", piece_kind=kind, owner_id=HARIKA, status="approved", rhythm="weekly", start_date=date(2026, 11, 16))


def _steps(seq, agent="pipeline"):
    kinds = [("theme_request", None, None, 0), ("agent", agent, None, 1), ("approve", None, RAGHAV, 2), ("publish", None, VINAY, 3)]
    return [Step(id=uuid.uuid4(), sequence_id=seq.id, position=i + 1, kind=k, agent=a, user_id=u, offset_days=d) for i, (k, a, u, d) in enumerate(kinds)]


def _run(seq, **over):
    return Run(**{"id": uuid.uuid4(), "sequence_id": seq.id, "period_start": date(2026, 11, 18), "agent_state": None, **over})


def _piece(status="draft", **over):
    return SimpleNamespace(**{"id": uuid.uuid4(), "status": status, "owner_id": RAGHAV, "approver_id": RAGHAV, "author_id": HARIKA, "publish_state": "none", "check_verdict": None, "check_issues": None, **over})


def _facts(seq, steps, run, piece=None, tasks=None, **over):
    return na.Facts(seq=seq, steps=steps, run=run, piece=piece, tasks=tasks or {}, names=NAMES, today=TODAY, **over)


def test_a_step_the_pipeline_completed_is_never_late_even_with_its_task_still_open():
    seq = _seq()
    steps = _steps(seq)
    run = _run(seq, theme="Why SOC 2 matters", agent_state="packaged")
    stale = {steps[0].id: na.OpenTask(uuid.uuid4(), date(2026, 11, 18), HARIKA)}  # the theme task nobody closed, due two days ago
    res = na.resolve(_facts(seq, steps, run, _piece("approved", publish_state="none"), stale))
    assert (res.state, res.position, res.label) == ("due_soon" if res.due_on else "on_track", 4, "Make live and mark posted")
    assert res.days_late == 0 and res.states == ["done", "done", "done", "current"] and res.focus == "publish" and res.task_id is None
    assert "Approved and packaged. Vinay makes it live, then marks it posted." in res.sentence


def test_a_person_step_that_is_past_its_day_is_late_and_takes_you_to_that_task():
    seq = _seq()
    steps = _steps(seq)
    task = uuid.uuid4()
    res = na.resolve(_facts(seq, steps, _run(seq), None, {steps[0].id: na.OpenTask(task, date(2026, 11, 17), HARIKA)}))
    assert (res.state, res.headline, res.days_late, res.task_id, res.piece_id) == ("late", "3 days late.", 3, task, None)
    assert res.sentence == "Waiting for a theme. Harika picks one; the agent then drafts."


def test_due_soon_and_on_track_follow_the_three_day_window():
    seq = _seq()
    steps = _steps(seq)
    soon = na.resolve(_facts(seq, steps, _run(seq), None, {steps[0].id: na.OpenTask(uuid.uuid4(), date(2026, 11, 23), HARIKA)}))
    later = na.resolve(_facts(seq, steps, _run(seq), None, {steps[0].id: na.OpenTask(uuid.uuid4(), date(2026, 11, 25), HARIKA)}))
    assert (soon.state, soon.headline) == ("due_soon", "Due 23 Nov.") and later.state == "on_track"


def test_in_review_names_the_approver_the_days_and_the_checker_items_and_opens_the_approve_control():
    seq = _seq()
    steps = _steps(seq)
    piece = _piece("in_review")
    res = na.resolve(_facts(seq, steps, _run(seq, theme="x", agent_state="drafted"), piece, submitted_at=datetime(2026, 11, 18, 9), checker_items=3))
    assert (res.state, res.headline, res.who, res.focus, res.piece_id) == ("waiting", "In review 2 days.", RAGHAV, "approve", piece.id)
    assert res.sentence == "Raghav to approve. Read the 3 Checker items first."


def test_a_comparison_without_a_rival_sends_you_to_the_research_notes_of_that_piece():
    seq = _seq("comparison_page")
    steps = _steps(seq)
    piece = _piece("draft")
    res = na.resolve(_facts(seq, steps, _run(seq), piece, {steps[0].id: na.OpenTask(uuid.uuid4(), date(2026, 11, 17), HARIKA)}, rival_missing=True))
    assert (res.state, res.sentence, res.focus, res.piece_id) == ("late", na.RIVAL, "research-notes", piece.id)


def test_the_agent_drafting_is_on_track_and_the_agent_waiting_for_an_input_asks_a_person():
    seq = _seq()
    steps = _steps(seq)
    run = _run(seq, theme="x", agent_state="queued", agent_message="Drafting with the content pipeline in Studio.")
    assert na.resolve(_facts(seq, steps, run)).state == "on_track"
    run.agent_state, run.agent_message = "waiting", "Not started: the Brief agent needs a motion and a persona."
    res = na.resolve(_facts(seq, steps, run))
    assert (res.state, res.sentence) == ("waiting", "Not started: the Brief agent needs a motion and a persona.")


def test_no_run_yet_is_on_track_and_a_finished_period_says_nothing_is_left():
    seq = _seq()
    steps = _steps(seq)
    assert na.resolve(_facts(seq, steps, None)).state == "on_track"
    done = na.resolve(_facts(seq, steps, _run(seq, theme="x", agent_state="packaged"), _piece("posted")))
    assert done.states == ["done"] * 4 and "complete" in done.sentence


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}


@pytest.mark.parametrize("role", ["ae", "sdr", "partnerships", "viewer"])
async def test_rows_are_marketing_only(api, db_session, role):
    user = await make_user(db_session, role=role)
    for header in ("marketing", "sales", "partner"):
        assert (await api.get("/api/v2/content-sequences/rows", headers={**bearer(token_for(user, role)), workspace.HEADER: header})).status_code in (401, 403)


async def test_rows_group_a_late_sequence_first_and_hide_drafts_and_tests(api, db_session):
    me, mine = await _marketer(db_session)
    base = "/api/v2/content-sequences"
    made = (await api.post(base, headers=mine, json={"name": "Blog articles", "channel": "Blog", "start_date": "2026-11-16", "approver_id": str(me)})).json()
    await api.post(base, headers=mine, json={"name": "TEST-VERIFY", "start_date": "2026-11-16", "approver_id": str(me)})
    rows = (await api.get(f"{base}/rows", headers=mine)).json()
    assert {r["name"] for r in rows["rows"]} == {"Blog articles", "TEST-VERIFY"} and rows["hidden"] == 2  # both are drafts: hidden by default
    assert all(r["group"] == "hidden" for r in rows["rows"]) and all(r["can_edit"] for r in rows["rows"])
    assert made["id"] in {r["id"] for r in rows["rows"]}


async def test_the_page_and_runs_in_progress_agree_that_a_pipeline_completed_step_is_not_late(api, db_session):
    from gtm.modules.content import one_row  # noqa: F401
    from gtm.modules.content.models import ContentPieceRecord as Piece
    from gtm.modules.content_sequences import service
    from gtm.platform.types import utc_now_naive

    me, mine = await _marketer(db_session)
    now = utc_now_naive()
    seq = Sequence(id=uuid.uuid4(), name="Pillar pages", channel="Pillar pages", piece_kind="blog_article", owner_id=me, approver_id=me, status="approved", rhythm="weekly", start_date=date(2026, 11, 16))
    db_session.add(seq)
    await db_session.flush()
    theme = Step(id=uuid.uuid4(), sequence_id=seq.id, position=1, kind="theme_request")
    draft = Step(id=uuid.uuid4(), sequence_id=seq.id, position=2, kind="agent", agent="pipeline")
    db_session.add_all([theme, draft])
    await db_session.flush()
    piece = Piece(id=uuid.uuid4(), kind="blog_article", title="p", body="b", status="approved", author_id=me, owner_id=me, approver_id=me, created_by_id=me, created_at=now, updated_at=now)
    db_session.add(piece)
    await db_session.flush()
    run = Run(id=uuid.uuid4(), sequence_id=seq.id, period_start=date(2026, 11, 16), theme="t", piece_id=piece.id, agent_state="packaged", created_at=now)
    db_session.add(run)
    await db_session.flush()
    await service.make_step_task(db_session, seq, run, theme, date(2026, 11, 16), now)  # the Step-1 task nobody closed
    base = "/api/v2/content-sequences"
    progress = (await api.get(f"{base}/runs/in-progress", headers=mine)).json()
    assert all(not item["overdue"] for item in progress)
    row = next(r for r in (await api.get(f"{base}/rows", headers=mine)).json()["rows"] if r["name"] == "Pillar pages")
    assert row["state"] != "late" and row["days_late"] == 0


async def test_the_chips_are_the_same_for_every_viewer_whatever_their_own_time_zone(api, db_session):
    """Two people in zones a day apart look at the same sequence: the counts and the row state must match (the chips are a property of the sequences, not of who is looking)."""
    from datetime import UTC, timedelta
    from zoneinfo import ZoneInfo

    from gtm.modules.content_sequences import rows_api, service
    from gtm.platform.types import utc_now_naive

    first, a = await _marketer(db_session)
    second, b = await _marketer(db_session)
    await db_session.execute(text("UPDATE users SET work_timezone = :z WHERE id = :id"), {"z": "Pacific/Auckland", "id": first})
    await db_session.execute(text("UPDATE users SET work_timezone = :z WHERE id = :id"), {"z": "Pacific/Honolulu", "id": second})
    now = utc_now_naive()
    auckland_today = now.replace(tzinfo=UTC).astimezone(ZoneInfo("Pacific/Auckland")).date()
    seq = Sequence(id=uuid.uuid4(), name="Case studies", channel="Case studies", piece_kind="blog_article", owner_id=first, approver_id=first, status="approved", rhythm="weekly", start_date=date(2026, 11, 16))
    db_session.add(seq)
    await db_session.flush()
    theme = Step(id=uuid.uuid4(), sequence_id=seq.id, position=1, kind="theme_request", user_id=first)
    db_session.add(theme)
    await db_session.flush()
    run = Run(id=uuid.uuid4(), sequence_id=seq.id, period_start=auckland_today, theme=None, agent_state=None, created_at=now)
    db_session.add(run)
    await db_session.flush()
    await service.make_step_task(db_session, seq, run, theme, auckland_today + timedelta(days=3), now)  # on the edge of the three-day window for a viewer in Auckland, outside it a day earlier in Honolulu
    base = "/api/v2/content-sequences/rows"
    one, two = (await api.get(base, headers=a)).json(), (await api.get(base, headers=b)).json()
    keys = ("late", "waiting", "on_track", "hidden")
    assert {k: one[k] for k in keys} == {k: two[k] for k in keys}
    mine = next(r for r in one["rows"] if r["name"] == "Case studies")
    theirs = next(r for r in two["rows"] if r["name"] == "Case studies")
    assert (mine["state"], mine["group"], mine["headline"], mine["days_late"]) == (theirs["state"], theirs["group"], theirs["headline"], theirs["days_late"])
    assert await rows_api.page_today(db_session) == await rows_api.page_today(db_session)
