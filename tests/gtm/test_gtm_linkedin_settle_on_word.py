"""The one-time settle: every LinkedIn step waiting on Watchtower is done on the rep's word (12 Nov 2026)."""
from __future__ import annotations

import csv
import uuid
from contextlib import asynccontextmanager
from datetime import datetime

from sqlalchemy import select, text

from gtm.modules.linkedin_send import settle_on_word, verify
from gtm.modules.outreach import actions, fit_hold, linkedin_touch
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.tools import settle_waiting_on_word as tool
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, _campaign_step, _item, reachable  # noqa: F401
from tests.gtm.test_gtm_linkedin_verify_mark_sent import _check, _fresh, _on
from tests.gtm.test_gtm_outreach import company_for, email_step, enrolled, message_step, person, rep_actor, sequence_with

NOW = datetime(2026, 11, 12, 9, 0)
CLICKED = datetime(2026, 11, 6, 10, 0)


async def _activities(session, contact_id) -> list[tuple[str, dict]]:
    rows = await session.execute(text("SELECT content, metadata FROM activities WHERE contact_id = :id AND type = 'linkedin' ORDER BY created_at"), {"id": contact_id})
    return [(content, meta) for content, meta in rows]


async def _marked(session, rep, name="Dana"):
    await _on(session)
    draft = await _campaign_step(session, rep, name)
    await actions.mark_sent(session, rep, draft.id, WORKING, note="Sent 28 Oct")
    return draft


async def _settle(session, rep_id=None) -> int:
    return await settle_on_word.apply(session, await settle_on_word.find(session, rep_id), NOW)


async def test_each_state_settles_with_its_own_date_and_source(db_session):
    rep = await rep_actor(db_session)
    queued = await _approved(db_session, rep, "Quinn")
    checking = await _marked(db_session, rep, "Chloe")
    clicked = await _campaign_step(db_session, rep, "Cleo")
    clicked.linkedin_clicked_at = CLICKED
    await db_session.flush()
    plans = {plan.draft_id: plan for plan in await settle_on_word.find(db_session)}
    assert {(p.state, p.at, p.source) for p in plans.values()} == {("queued", WORKING, "approved"), ("checking", WORKING, "mark_sent"), ("clicked", CLICKED, "clicked")}
    assert await _settle(db_session) == 3
    for draft, at in ((queued, WORKING), (checking, WORKING), (clicked, CLICKED)):
        fresh = await _fresh(db_session, draft.id)
        assert fresh.status == "sent" and fresh.sent_at == at and fresh.delivery_state is not None
        [(content, meta)] = await _activities(db_session, draft.contact_id)
        assert content.startswith("Marked done on the rep's word (12 Nov)") and meta["marked"] == verify.UNCHECKED
    assert "Sent 28 Oct" in (await _activities(db_session, checking.contact_id))[0][0]  # the rep's own note stays


async def test_the_queue_row_and_the_check_are_closed_and_the_campaign_moves_on(db_session):
    rep = await rep_actor(db_session)
    queued = await _approved(db_session, rep, "Quinn")
    checking = await _marked(db_session, rep, "Chloe")
    assert (await _item(db_session, queued.id)).status == "approved"
    await _settle(db_session)
    assert (await _item(db_session, queued.id)).status == "cancelled"
    check = await _check(db_session, checking.id)
    assert check.status == verify.UNCHECKED and check.resolved_at == NOW
    for draft in (queued, checking):
        fresh = await _fresh(db_session, draft.id)
        run = await db_session.get(RunRecord, fresh.run_id, populate_existing=True)
        assert run.status == "done" and run.outcome == "sent"
        later = (await db_session.scalars(select(RunRecord).where(RunRecord.enrollment_id == run.enrollment_id, RunRecord.step_number > run.step_number))).all()
        assert len(later) == 1  # the email step is next


async def test_a_connect_already_on_file_is_reused_and_nothing_is_logged_twice(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    existing = await linkedin_touch.log(db_session, draft.contact_id, rep.user_id, "Invited", {"event": "linkedin_connect"}, WORKING)
    [plan] = await settle_on_word.find(db_session)
    assert plan.counts is False
    await _settle(db_session)
    assert (await _fresh(db_session, draft.id)).status == "sent"
    rows = (await db_session.execute(text("SELECT id FROM activities WHERE contact_id = :id AND type = 'linkedin'"), {"id": draft.contact_id})).scalars().all()
    assert rows == [existing]
    run = await db_session.get(RunRecord, (await _fresh(db_session, draft.id)).run_id, populate_existing=True)
    assert run.activity_id == existing


async def test_two_waiting_connects_for_one_person_count_one_connect(db_session):
    rep = await rep_actor(db_session)
    first = await _approved(db_session, rep, "Dana")
    # One open campaign per person and rep is the rule today, so the second step is a second connect draft on the same enrollment (an older, still waiting one).
    twin = OutreachDraftRecord(**{column.key: getattr(first, column.key) for column in OutreachDraftRecord.__table__.columns if column.key not in ("id", "run_id")}, id=uuid.uuid4())
    twin.approved_at = datetime(2026, 11, 4, 18, 0)
    db_session.add(twin)
    await db_session.flush()
    plans = await settle_on_word.find(db_session)
    assert [(p.draft_id, p.counts) for p in plans] == [(first.id, True), (twin.id, False)]  # the earliest logs
    assert await _settle(db_session) == 2
    assert len(await _activities(db_session, first.contact_id)) == 1
    assert (await db_session.get(OutreachDraftRecord, twin.id, populate_existing=True)).status == "sent"


async def test_a_held_step_and_a_message_waiting_for_an_acceptance_are_not_touched(db_session):
    rep = await rep_actor(db_session)
    held = await _approved(db_session, rep, "Hana")
    contact = await db_session.get(ProspectRecord, held.contact_id)
    contact.prospect_status = fit_hold.REJECTED
    # A message step behind a pending invitation: stored skipped, waiting_accept, with no draft in any waiting state.
    company = await company_for(db_session, rep, name="WaitCo")
    person_id = await person(db_session, rep, company, "Wren")
    await linkedin_touch.set_link(db_session, person_id, rep.user_id, "pending", WORKING)
    enrollment = await enrolled(db_session, rep, await sequence_with(db_session, rep, [message_step(), email_step(1)], name="Wait"), person_id)
    await db_session.flush()
    run = (await db_session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id).order_by(RunRecord.step_number))).first()
    assert (run.status, run.outcome) == ("skipped", "waiting_accept")
    assert await settle_on_word.find(db_session) == []
    assert await _settle(db_session) == 0
    assert (await _fresh(db_session, held.id)).status == "approved"
    assert (run.status, run.outcome) == ("skipped", "waiting_accept")


async def test_a_step_whose_campaign_has_stopped_is_left_alone(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    (await db_session.get(EnrollmentRecord, draft.enrollment_id)).status = "stopped"
    await db_session.flush()
    assert await settle_on_word.find(db_session) == []


async def test_the_dry_run_writes_the_csv_and_changes_nothing_then_apply_settles_and_a_second_run_finds_nothing(db_session, tmp_path, monkeypatch, capsys):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)

    class _Factory:
        def __call__(self):
            @asynccontextmanager
            async def one():
                yield db_session

            return one()

    async def _dispose():
        return None

    monkeypatch.setattr(tool, "get_session_factory", lambda: _Factory())
    monkeypatch.setattr(tool, "get_engine", lambda: type("E", (), {"dispose": staticmethod(_dispose)})())
    path = tmp_path / "settle.csv"
    await tool.main(False, str(path))
    with open(path) as handle:
        [row] = list(csv.DictReader(handle))
    assert row["rep"] == "Ada Rep" and row["kind"] == "connect" and row["channel_state"] == "queued" and row["date_it_will_carry"] == "2026-11-03"
    assert row["source_of_date"] == "approved" and row["counts_a_new_activity"] == "yes" and row["what_changes"]
    assert (await _fresh(db_session, draft.id)).status == "approved" and await _activities(db_session, draft.contact_id) == []
    await tool.main(True, None)
    assert (await _fresh(db_session, draft.id)).status == "sent"
    assert len(await _activities(db_session, draft.contact_id)) == 1
    assert await settle_on_word.find(db_session) == []
    await tool.main(True, None)
    assert len(await _activities(db_session, draft.contact_id)) == 1
    assert "0 steps would be settled" in capsys.readouterr().out


async def test_clicked_only_keeps_the_steps_with_an_open_link_click_and_leaves_the_rest_as_they_are(db_session, tmp_path, monkeypatch):
    rep = await rep_actor(db_session)
    approved_only = await _approved(db_session, rep, "Quinn")  # old Approve only: no click
    marked_no_click = await _marked(db_session, rep, "Chloe")  # Mark sent with no click
    clicked = await _campaign_step(db_session, rep, "Cleo")  # Open link only
    clicked.linkedin_clicked_at = CLICKED
    clicked_marked = await _marked(db_session, rep, "Cora")  # clicked, then Mark sent
    clicked_marked.linkedin_clicked_at = CLICKED
    await db_session.flush()
    everything = await settle_on_word.find(db_session)
    only = {plan.draft_id: plan for plan in await settle_on_word.find(db_session, clicked_only=True)}
    assert len(everything) == 4 and set(only) == {clicked.id, clicked_marked.id}
    assert all(plan.has_click for plan in only.values())
    assert (only[clicked.id].at, only[clicked.id].source) == (CLICKED, "clicked") and (only[clicked_marked.id].at, only[clicked_marked.id].source) == (WORKING, "mark_sent")  # Mark sent wins, never the approval
    assert await settle_on_word.apply(db_session, list(only.values()), NOW) == 2
    assert (await _fresh(db_session, approved_only.id)).status == "approved" and (await _fresh(db_session, marked_no_click.id)).status == verify.CHECKING  # untouched
    assert await _activities(db_session, approved_only.contact_id) == [] and await _activities(db_session, marked_no_click.contact_id) == []
    assert await settle_on_word.find(db_session, clicked_only=True) == []
    assert len(await settle_on_word.find(db_session)) == 2  # the two without a click are still waiting


async def test_the_tool_flag_and_the_csv_column_show_the_click(db_session, tmp_path, monkeypatch):
    rep = await rep_actor(db_session)
    await _approved(db_session, rep, "Quinn")
    clicked = await _campaign_step(db_session, rep, "Cleo")
    clicked.linkedin_clicked_at = CLICKED
    await db_session.flush()

    class _Factory:
        def __call__(self):
            @asynccontextmanager
            async def one():
                yield db_session

            return one()

    async def _dispose():
        return None

    monkeypatch.setattr(tool, "get_session_factory", lambda: _Factory())
    monkeypatch.setattr(tool, "get_engine", lambda: type("E", (), {"dispose": staticmethod(_dispose)})())
    both, only = tmp_path / "both.csv", tmp_path / "only.csv"
    await tool.main(False, str(both))
    await tool.main(False, str(only), True)
    rows = list(csv.DictReader(open(both)))
    assert sorted(row["has_open_link_click"] for row in rows) == ["no", "yes"]
    [row] = list(csv.DictReader(open(only)))
    assert row["has_open_link_click"] == "yes" and row["source_of_date"] == "clicked"
    await tool.main(True, None, True)  # --apply with --clicked-only settles just that one
    assert (await _fresh(db_session, clicked.id)).status == "sent" and len(await settle_on_word.find(db_session)) == 1
