"""Mark as done: who can close a task from the board, from where, and who's told."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text

from gtm.modules.feedback import tell
from gtm.modules.feedback.models import FeedbackActivityRecord, FeedbackRecord
from gtm.modules.notifications.models import NotificationSendRecord
from gtm.modules.notifications.vocabulary import FEEDBACK_LIVE
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for

pytestmark = pytest.mark.asyncio
SOLUTION = "Keep the filter in the address, so it's still there on the way back."
CHANGED = "The filter now stays when you come back from a deal."


class People:
    def __init__(self, ids: dict[str, uuid.UUID]) -> None:
        self.ids = ids

    def __getattr__(self, name: str) -> dict[str, str]:
        return bearer(token_for(self.ids[name], role="ae"))

    def viewing_as(self, who: str, whom: str) -> dict[str, str]:
        return bearer(token_for(self.ids[whom], role="ae", impersonated_by=self.ids[who]))


@pytest.fixture
async def people(db_session) -> People:
    ids = {
        "rakesh": await make_user(db_session, role="ceo", email="rakesh@beacon.li", name="Rakesh V"),
        "sarthak": await make_user(db_session, role="superadmin", email="sarthak@beacon.li", name="Sarthak A"),
        "annie": await make_user(db_session, role="admin", email="annie@beacon.li", name="Annie G"),
        "olga": await make_user(db_session, role="admin", email="olga.admin@beacon.li", name="Olga Admin"),
        "ada": await make_user(db_session, role="ae", email="ada.rep@beacon.li", name="Ada Rep"),
        "ben": await make_user(db_session, role="sdr", email="ben.rep@beacon.li", name="Ben Rep"),
    }
    await db_session.flush()
    return People(ids)


async def _task(db_session, people: People, stage: str = "built", sender: str = "ada", **fields) -> uuid.UUID:
    row = FeedbackRecord(id=uuid.uuid4(), sender_id=people.ids[sender], page="/deals", text="The filter forgets.", stage=stage, proposed_solution=SOLUTION, created_at=utc_now_naive(), **fields)
    db_session.add(row)
    await db_session.flush()
    return row.id


async def _done(api, headers, task: uuid.UUID, what_changed: str | None = CHANGED, where_to_check: str | None = None):
    return await api.post(f"/api/v2/feedback/{task}/move", headers=headers, json={"action": "mark_done", "what_changed": what_changed, "where_to_check": where_to_check})


async def _row(db_session, task: uuid.UUID) -> FeedbackRecord:
    row = await db_session.get(FeedbackRecord, task)
    await db_session.refresh(row)
    return row


async def _sends(db_session) -> list[NotificationSendRecord]:
    return list((await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == FEEDBACK_LIVE))).all())


@pytest.mark.parametrize("who", ["sarthak", "rakesh"])
@pytest.mark.parametrize("stage", ["ready", "building", "built"])
async def test_a_reviewer_or_an_approver_closes_it_from_any_stage_after_approval(api, db_session, people, who, stage):
    task = await _task(db_session, people, stage=stage)
    done = await _done(api, getattr(people, who), task, f"  {CHANGED}  ", " /deals ")
    assert done.status_code == 200, done.text
    assert done.json()["stage"] == "live" and done.json()["live_at"] and done.json()["what_changed"] == CHANGED and done.json()["where_to_check"] == "/deals"

    history = (await db_session.scalars(select(FeedbackActivityRecord).where(FeedbackActivityRecord.feedback_id == task))).all()
    assert [(entry.actor_id, entry.from_stage, entry.to_stage) for entry in history] == [(people.ids[who], stage, "live")]
    listed = (await api.get("/api/v2/feedback", headers=people.annie, params={"tab": "live"})).json()
    assert [item["id"] for item in listed["items"]] == [str(task)]


@pytest.mark.parametrize("who", ["annie", "olga", "ada"])
async def test_nobody_else_can_close_it(api, db_session, people, who):
    task = await _task(db_session, people)
    assert (await _done(api, getattr(people, who), task)).status_code == 403
    assert (await _row(db_session, task)).stage == "built" and await _sends(db_session) == []


async def test_someone_viewing_as_another_person_cant_close_it(api, db_session, people):
    task = await _task(db_session, people)
    assert (await _done(api, people.viewing_as("rakesh", "ada"), task)).status_code == 403
    assert (await _done(api, people.viewing_as("rakesh", "sarthak"), task)).status_code == 403
    assert (await _row(db_session, task)).stage == "built" and await _sends(db_session) == []


@pytest.mark.parametrize("stage", ["review", "roadmap", "waiting_approval", "live", "ignored", "duplicate"])
async def test_it_only_works_once_approved_and_before_its_closed(api, db_session, people, stage):
    task = await _task(db_session, people, stage=stage)
    assert (await _done(api, people.rakesh, task)).status_code == 409
    row = await _row(db_session, task)
    assert row.stage == stage and row.what_changed is None and row.live_at is None and await _sends(db_session) == []


@pytest.mark.parametrize("what_changed", [None, "", "   "])
async def test_it_needs_what_changed_because_the_email_carries_it(api, db_session, people, what_changed):
    task = await _task(db_session, people)
    refused = await _done(api, people.sarthak, task, what_changed)
    assert refused.status_code == 422 and "what changed" in refused.json()["detail"]
    assert (await _row(db_session, task)).stage == "built" and await _sends(db_session) == []


async def test_too_much_to_say_is_refused_before_anything_moves(api, db_session, people):
    task = await _task(db_session, people)
    assert (await _done(api, people.sarthak, task, "x" * 2_001)).status_code == 422
    assert (await _done(api, people.sarthak, task, CHANGED, "x" * 501)).status_code == 422
    assert (await _row(db_session, task)).stage == "built"


async def test_whoever_raised_it_and_anyone_folded_in_are_told_once_each(api, db_session, people):
    main = await _task(db_session, people, stage="ready", sender="ada")
    await _task(db_session, people, stage="duplicate", sender="ben", duplicate_of_id=main)
    await _task(db_session, people, stage="duplicate", sender="ada", duplicate_of_id=main)

    assert (await _done(api, people.sarthak, main, CHANGED, "/deals")).status_code == 200
    sends = await _sends(db_session)
    assert sorted(send.recipients[0] for send in sends) == ["ada.rep@beacon.li", "ben.rep@beacon.li"]
    assert sends[0].subject == "What you raised is live: The filter forgets."
    assert CHANGED in sends[0].body and "Where to see it: /deals" in sends[0].body and "You raised this." in sends[0].body and '/deals"' in sends[0].html

    # A second press finds it's already closed, so nobody hears twice.
    assert (await _done(api, people.rakesh, main)).status_code == 409
    assert len(await _sends(db_session)) == 2


async def test_with_nowhere_to_see_it_the_email_leaves_that_line_out(api, db_session, people):
    task = await _task(db_session, people, where_to_check="/pipeline")
    assert (await _done(api, people.sarthak, task)).json()["where_to_check"] is None
    assert "Where to see it" not in (await _sends(db_session))[0].body


@pytest.mark.parametrize(("running", "kept"), [("6d21395bdeadbeef", "6d21395bdeadbeef"), ("unknown", None), ("", None), (None, None)])
async def test_it_keeps_the_running_build_only_when_its_known(api, db_session, people, monkeypatch, running, kept):
    monkeypatch.delenv("BEACON_GIT_SHA", raising=False)
    if running is not None:
        monkeypatch.setenv("BEACON_GIT_SHA", running)
    task = await _task(db_session, people)
    assert (await _done(api, people.sarthak, task)).status_code == 200
    assert (await _row(db_session, task)).live_sha == kept


async def test_reopen_clears_it_and_it_can_be_closed_again_with_a_new_email(api, db_session, people, monkeypatch):
    monkeypatch.setenv("BEACON_GIT_SHA", "6d21395bdeadbeef")
    task = await _task(db_session, people, approved_solution=SOLUTION)
    assert (await _done(api, people.sarthak, task, "Not quite right.", "/deals")).status_code == 200

    reopened = await api.post(f"/api/v2/feedback/{task}/move", headers=people.sarthak, json={"action": "restore"})
    assert reopened.json()["stage"] == "review" and reopened.json()["what_changed"] is None and reopened.json()["where_to_check"] is None and reopened.json()["live_at"] is None
    assert (await _row(db_session, task)).live_sha is None

    assert (await api.post(f"/api/v2/feedback/{task}/move", headers=people.rakesh, json={"action": "fix_on_priority"})).json()["stage"] == "ready"
    assert (await _done(api, people.sarthak, task)).json()["what_changed"] == CHANGED
    bodies = [send.body for send in await _sends(db_session)]
    assert len(bodies) == 2 and any("Not quite right." in body for body in bodies) and any(CHANGED in body for body in bodies)


async def test_closing_work_thats_stopped_to_ask_clears_the_question_and_the_approvers_bell(api, db_session, people):
    task = await _task(db_session, people, stage="building", blocked_question="This needs a setting changed. Should I?")
    await tell.needs_you(db_session, await _row(db_session, task), "A task being built", "The build stopped to ask.", utc_now_naive())
    assert (await _done(api, people.sarthak, task)).json()["blocked_question"] is None
    assert await db_session.scalar(text("SELECT count(*) FROM notifications WHERE type = 'feedback_needs_you' AND dismissed_at IS NULL")) == 0
