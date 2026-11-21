"""M-1 Take action leads somewhere that works: a failed agent draft that left a piece opens the piece (focus edit), not the generic task; Package again says where its button is; the piece drawer offers
Draft it now (an empty agent draft) and Package again (a failed package) to the people the run's own endpoints accept, and to nobody else. The tests start no run."""
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from gtm.modules.content_sequences import next_action, piece_next
from gtm.modules.content_sequences.models import ContentStepRecord
from gtm.modules.tasks.repo import tasks
from tests.gtm.test_gtm_content_review_fixes import _marketer
from tests.gtm.test_gtm_marketing_follow_up import _theme_waiting
from tests.gtm.test_gtm_marketing_follow_up3 import DAY, _marketing, _shape  # noqa: F401 (fixture)

PIECES = "/api/v2/content-pieces"
FAILED = "viii_theme_set_agent_failed_draft_task_open"


async def test_a_failed_agent_draft_with_a_piece_opens_the_piece_to_edit_and_the_task_stays(db_session):
    harika, _ = await _marketer(db_session, name="Harika")
    raghav, _ = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _shape(db_session, FAILED, "newsletter", harika, raghav)
    for surface in ("sequences", "review_send", "my_day", "drawer"):
        out = await piece_next.resolved(db_session, piece, DAY, viewer_id=raghav, surface=surface)
        assert (out.piece_id, out.focus, out.task_id) == (piece.id, "edit", None)  # Take action: the piece drawer on its Draft text
        assert out.label and "Draft" in out.label
    assert (await db_session.scalar(select(tasks.c.status).where(tasks.c.system_key.like(f"content_run:{run.id}:%")))) == "open"  # the task is only a reminder now: nothing closed it


async def test_with_no_piece_or_no_failure_take_action_is_as_before(db_session):
    harika, _ = await _marketer(db_session, name="Harika")
    raghav, _ = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _shape(db_session, "vi_person_draft_task", "newsletter", harika, raghav)  # a person's Draft task, the agent never failed
    out = await piece_next.resolved(db_session, piece, DAY)
    assert out.task_id is not None and out.focus is None
    piece2, seq2, run2 = await _shape(db_session, FAILED, "post", harika, raghav)
    steps = list((await db_session.scalars(select(ContentStepRecord).where(ContentStepRecord.sequence_id == seq2.id).order_by(ContentStepRecord.position))).all())
    keys = {f"content_run:{run2.id}:{st.id}": st for st in steps}
    open_tasks = {}
    for tid, key, assignee in (await db_session.execute(select(tasks.c.id, tasks.c.system_key, tasks.c.assigned_to_id).where(tasks.c.system_key.in_(list(keys))))).all():
        open_tasks[keys[key].id] = next_action.OpenTask(tid, date(2026, 11, 30), assignee)
    facts = next_action.Facts(seq=seq2, steps=steps, run=run2, piece=None, tasks=open_tasks, names={harika: "Harika"}, today=DAY)  # failed, but no piece was ever made
    out2 = next_action.resolve(facts)
    assert out2.task_id is not None and out2.piece_id is None and out2.focus is None


async def test_package_failed_says_where_the_button_is(db_session):
    harika, _ = await _marketer(db_session, name="Harika")
    raghav, _ = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _theme_waiting(db_session, harika, raghav, kind="comparison_page", title="Beacon vs Rival", body="Text", theme_task=True)
    piece.status, run.theme, run.agent_state = "approved", "A theme", "package_failed"
    db_session.add(ContentStepRecord(sequence_id=seq.id, position=3, kind="publish", user_id=harika))
    await db_session.flush()
    for surface in ("sequences", "review_send", "drawer"):
        out = await piece_next.resolved(db_session, piece, DAY, surface=surface)
        assert out.sentence.startswith("Packaging failed: press Package again. The button is in the piece's publish box")
        assert (out.piece_id, out.focus) == (piece.id, "publish")


async def _detail(api, headers, piece):
    got = await api.get(f"{PIECES}/{piece.id}", headers=headers)
    assert got.status_code == 200, got.text
    return got.json()


async def test_the_drawer_offers_draft_it_now_for_an_empty_agent_draft_to_the_owner_and_an_admin_only(api, db_session):
    harika, hh = await _marketer(db_session, name="Harika")  # the sequence's owner
    raghav, rh = await _marketer(db_session, "marketing_head", "Raghav")
    other, oh = await _marketer(db_session, "marketing", "Someone")
    admin, ah = await _marketer(db_session, "admin", "Admin")
    piece, seq, run = await _shape(db_session, FAILED, "newsletter", harika, raghav)
    await db_session.commit()
    mine = (await _detail(api, hh, piece))["run_actions"]
    assert mine == {"run_id": str(run.id), "can_draft_now": True, "can_package_again": False}
    assert (await _detail(api, ah, piece))["run_actions"]["can_draft_now"] is True
    assert (await _detail(api, oh, piece))["run_actions"] is None  # a marketer who may not start it sees no button
    assert (await _detail(api, rh, piece))["run_actions"] is None


async def test_no_draft_it_now_once_there_is_text_or_the_agent_has_drafted_or_is_on_it(api, db_session):
    harika, hh = await _marketer(db_session, name="Harika")
    raghav, _ = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _shape(db_session, FAILED, "newsletter", harika, raghav)
    piece.body = "A draft a person wrote"
    await db_session.commit()
    assert (await _detail(api, hh, piece))["run_actions"] is None
    piece.body = ""
    for state in ("queued", "drafted"):
        run.agent_state = state
        await db_session.commit()
        assert (await _detail(api, hh, piece))["run_actions"] is None


async def test_the_drawer_offers_package_again_only_for_an_approved_piece_whose_package_failed(api, db_session):
    harika, hh = await _marketer(db_session, name="Harika")
    raghav, rh = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _theme_waiting(db_session, harika, raghav, kind="comparison_page", title="Beacon vs Rival", body="Text", theme_task=False)
    piece.status, run.theme, run.agent_state = "approved", "A theme", "package_failed"
    await db_session.commit()
    assert (await _detail(api, hh, piece))["run_actions"] == {"run_id": str(run.id), "can_draft_now": False, "can_package_again": True}
    assert (await _detail(api, rh, piece))["run_actions"] is None  # not the owner or creator
    piece.status = "in_review"
    await db_session.commit()
    assert (await _detail(api, hh, piece))["run_actions"] is None  # only an approved piece is packaged
    piece.status, run.agent_state = "approved", "package_queued"
    await db_session.commit()
    assert (await _detail(api, hh, piece))["run_actions"] is None  # already running: no second paid press


@pytest.mark.parametrize("role", ["ae", "sdr", "partnerships", "viewer"])
async def test_other_roles_cannot_read_the_drawer_or_press_either_button(api, db_session, role):
    harika, _ = await _marketer(db_session, name="Harika")
    raghav, _ = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _shape(db_session, FAILED, "newsletter", harika, raghav)
    from tests.gtm.factories import bearer, make_user, token_for
    from tests.gtm.test_gtm_client_facts import MARKETING

    user = await make_user(db_session, role=role)
    headers = {**bearer(token_for(user, role)), **MARKETING}
    await db_session.commit()
    assert (await api.get(f"{PIECES}/{piece.id}", headers=headers)).status_code == 403
    assert (await api.post(f"/api/v2/content-sequences/runs/{run.id}/draft", headers=headers)).status_code == 403
    assert (await api.post(f"/api/v2/content-sequences/runs/{run.id}/package-again", headers=headers)).status_code == 403
