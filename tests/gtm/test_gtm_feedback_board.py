"""The Feedback board: who can move what where, comments, duplicates, who can use it, and who's told what."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.feedback import board
from gtm.modules.feedback.models import FeedbackActivityRecord, FeedbackRecord
from gtm.modules.notifications import schedule
from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSendRecord
from gtm.modules.notifications.vocabulary import FEEDBACK_LIVE, FEEDBACK_NEEDS_YOU, FEEDBACK_ROADMAP
from gtm.platform.errors import Conflict
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for

pytestmark = pytest.mark.asyncio
SOLUTION = "Keep the filter in the address, so it's still there on the way back."
MONDAY_8AM_LA = datetime(2026, 11, 2, 16, 0)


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
        "john": await make_user(db_session, role="sales_head", email="john.head@beacon.li", name="John D"),
        "ada": await make_user(db_session, role="ae", email="ada.rep@beacon.li", name="Ada Rep"),
        "ben": await make_user(db_session, role="sdr", email="ben.rep@beacon.li", name="Ben Rep"),
    }
    await db_session.flush()
    return People(ids)


async def _task(db_session, people: People, *, stage: str = "review", sender: str = "ada", said: str = "The filter forgets.", solution: str | None = SOLUTION, **fields) -> uuid.UUID:
    row = FeedbackRecord(id=uuid.uuid4(), sender_id=people.ids[sender], page="/deals", text=said, stage=stage, proposed_solution=solution, created_at=utc_now_naive(), **fields)
    db_session.add(row)
    await db_session.flush()
    return row.id


async def _move(api, headers, task: uuid.UUID, action: str):
    return await api.post(f"/api/v2/feedback/{task}/move", headers=headers, json={"action": action})


async def _row(db_session, task: uuid.UUID) -> FeedbackRecord:
    row = await db_session.get(FeedbackRecord, task)
    await db_session.refresh(row)
    return row


async def _sends(db_session, event: str) -> list[NotificationSendRecord]:
    return list((await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == event))).all())


# ── Getting to Ready for development ─────────────────────────────────────────


async def test_a_reviewers_fix_on_priority_waits_for_the_approver_who_is_told(api, db_session, people):
    task = await _task(db_session, people)
    moved = await _move(api, people.sarthak, task, "fix_on_priority")
    assert moved.status_code == 200, moved.text
    assert moved.json()["stage"] == "waiting_approval" and moved.json()["track"] == "priority" and moved.json()["approved_solution"] is None

    sends = await _sends(db_session, FEEDBACK_NEEDS_YOU)
    assert [send.recipients for send in sends] == [["rakesh@beacon.li"]]
    assert "Sarthak A marked this Fix on priority" in sends[0].body and SOLUTION in sends[0].body and "You approve feedback." in sends[0].body
    bells = (await db_session.execute(text("SELECT user_id, action_payload FROM notifications WHERE type = 'feedback_needs_you'"))).all()
    assert [bell.user_id for bell in bells] == [people.ids["rakesh"]] and bells[0].action_payload == {"url": "/feedback?tab=ready", "feedback_id": str(task)}


@pytest.mark.parametrize("answer", ["approve", "send_back"])
async def test_the_approvers_answer_clears_their_bell_and_nobody_elses(api, db_session, people, answer):
    task = await _task(db_session, people)
    other = await _task(db_session, people, said="Another")
    await _move(api, people.sarthak, task, "fix_on_priority")
    await _move(api, people.sarthak, other, "fix_on_priority")
    assert (await _move(api, people.rakesh, task, answer)).status_code == 200
    open_bells = (await db_session.execute(text("SELECT action_payload->>'feedback_id' FROM notifications WHERE type = 'feedback_needs_you' AND dismissed_at IS NULL"))).scalars().all()
    assert open_bells == [str(other)]


async def test_only_the_approver_can_approve_and_the_solution_is_kept_as_approved(api, db_session, people):
    task = await _task(db_session, people)
    await _move(api, people.sarthak, task, "fix_on_priority")
    assert (await _move(api, people.sarthak, task, "approve")).status_code == 403
    assert (await _move(api, people.annie, task, "approve")).status_code == 403
    assert (await _move(api, people.john, task, "approve")).status_code == 403
    assert (await _row(db_session, task)).stage == "waiting_approval"

    before = utc_now_naive()
    approved = await _move(api, people.rakesh, task, "approve")
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["stage"] == "ready" and body["approved_solution"] == SOLUTION and body["approved_by"] == "Rakesh V"
    row = await _row(db_session, task)
    assert before + timedelta(hours=23, minutes=59) < row.due_at <= utc_now_naive() + timedelta(hours=24)

    # Approved means the text is fixed: changing it needs sending back first.
    assert (await api.patch(f"/api/v2/feedback/{task}", headers=people.rakesh, json={"proposed_solution": "Something else"})).status_code == 409
    assert (await _row(db_session, task)).approved_solution == SOLUTION


async def test_the_approvers_own_click_is_the_approval(api, db_session, people):
    task = await _task(db_session, people)
    moved = await _move(api, people.rakesh, task, "fix_on_priority")
    assert moved.json()["stage"] == "ready" and moved.json()["approved_by"] == "Rakesh V" and moved.json()["due_at"]
    assert await _sends(db_session, FEEDBACK_NEEDS_YOU) == []


async def test_the_roadmap_needs_approval_too_and_has_no_clock(api, db_session, people):
    task = await _task(db_session, people)
    assert (await _move(api, people.sarthak, task, "add_to_roadmap")).json()["stage"] == "roadmap"
    assert (await _move(api, people.sarthak, task, "approve")).status_code == 403
    assert (await _move(api, people.sarthak, task, "ask_approval")).json()["stage"] == "waiting_approval"
    assert "from the roadmap" in (await _sends(db_session, FEEDBACK_NEEDS_YOU))[0].body
    approved = await _move(api, people.rakesh, task, "approve")
    assert approved.json()["stage"] == "ready" and approved.json()["due_at"] is None

    direct = await _task(db_session, people, stage="roadmap", track="roadmap")
    assert (await _move(api, people.rakesh, direct, "approve")).json()["stage"] == "ready"


async def test_approving_needs_a_solution_or_a_comment_that_steers_it(api, db_session, people):
    task = await _task(db_session, people, solution=None)
    refused = await _move(api, people.rakesh, task, "fix_on_priority")
    assert refused.status_code == 422 and "solution" in refused.json()["detail"]
    assert (await _row(db_session, task)).stage == "review"

    await api.post(f"/api/v2/feedback/{task}/comments", headers=people.rakesh, json={"body": "Keep it in the address."})
    approved = await _move(api, people.rakesh, task, "fix_on_priority")
    assert approved.json()["stage"] == "ready" and approved.json()["approved_solution"] is None


async def test_send_back_returns_it_where_it_came_from_and_clears_the_approval(api, db_session, people):
    priority = await _task(db_session, people)
    await _move(api, people.rakesh, priority, "fix_on_priority")
    assert (await _move(api, people.sarthak, priority, "send_back")).status_code == 403
    back = await _move(api, people.rakesh, priority, "send_back")
    assert back.json()["stage"] == "review" and back.json()["approved_solution"] is None and back.json()["due_at"] is None

    roadmap = await _task(db_session, people, stage="roadmap", track="roadmap")
    await _move(api, people.sarthak, roadmap, "ask_approval")
    assert (await _move(api, people.rakesh, roadmap, "send_back")).json()["stage"] == "roadmap"


async def test_making_sarthak_an_approver_is_a_setting_not_a_code_change(api, db_session, people):
    task = await _task(db_session, people)
    await _move(api, people.sarthak, task, "fix_on_priority")
    assert (await _move(api, people.sarthak, task, "approve")).status_code == 403

    saved = await api.put("/api/v2/feedback/access", headers=people.rakesh, json={"viewers": ["annie@beacon.li"], "reviewers": ["sarthak@beacon.li"], "approvers": ["rakesh@beacon.li", "sarthak@beacon.li"]})
    assert saved.status_code == 200, saved.text
    assert (await _move(api, people.sarthak, task, "approve")).json()["stage"] == "ready"


# ── Who can do what ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("action", ["fix_on_priority", "add_to_roadmap", "ignore"])
async def test_annie_sees_but_cant_move_and_nobody_else_can_touch_it(api, db_session, people, action):
    task = await _task(db_session, people)
    assert (await _move(api, people.annie, task, action)).status_code == 403
    assert (await _move(api, people.john, task, action)).status_code == 403
    assert (await _move(api, people.ada, task, action)).status_code == 403
    assert (await _row(db_session, task)).stage == "review"


async def test_view_as_can_neither_move_comment_nor_read(api, db_session, people):
    task = await _task(db_session, people)
    viewing = people.viewing_as("john", "rakesh")
    assert (await _move(api, viewing, task, "fix_on_priority")).status_code == 403
    assert (await api.post(f"/api/v2/feedback/{task}/comments", headers=viewing, json={"body": "x"})).status_code == 403
    assert (await api.get(f"/api/v2/feedback/{task}/activity", headers=viewing)).status_code == 403
    assert (await api.get("/api/v2/feedback/access", headers=viewing)).status_code == 403


async def test_a_move_only_works_from_where_the_task_is(api, db_session, people):
    task = await _task(db_session, people, stage="ready")
    for action in ("fix_on_priority", "add_to_roadmap", "ask_approval", "approve", "ignore", "restore"):
        assert (await _move(api, people.rakesh, task, action)).status_code == 409, action
    assert (await api.post(f"/api/v2/feedback/{uuid.uuid4()}/move", headers=people.rakesh, json={"action": "ignore"})).status_code == 404
    assert (await api.post(f"/api/v2/feedback/{task}/move", headers=people.rakesh, json={"action": "nonsense"})).status_code == 422


async def test_every_move_records_who_and_when(api, db_session, people):
    task = await _task(db_session, people)
    await _move(api, people.sarthak, task, "add_to_roadmap")
    await _move(api, people.sarthak, task, "ask_approval")
    await _move(api, people.rakesh, task, "approve")
    history = (await api.get(f"/api/v2/feedback/{task}/activity", headers=people.annie)).json()
    assert [(entry["kind"], entry["actor"], entry["from_stage"], entry["to_stage"]) for entry in history] == [
        ("stage", "Sarthak A", "review", "roadmap"), ("stage", "Sarthak A", "roadmap", "waiting_approval"), ("stage", "Rakesh V", "waiting_approval", "ready"),
    ]  # fmt: skip
    assert all(entry["created_at"] for entry in history)


async def test_ignore_keeps_it_findable_and_restore_starts_it_again(api, db_session, people):
    task = await _task(db_session, people, stage="live", live_at=utc_now_naive(), approved_solution=SOLUTION, what_changed="x", branch="b")
    reopened = await _move(api, people.sarthak, task, "restore")
    assert reopened.json()["stage"] == "review" and reopened.json()["approved_solution"] is None and reopened.json()["live_at"] is None and reopened.json()["branch"] is None

    await _move(api, people.sarthak, task, "ignore")
    closed = (await api.get("/api/v2/feedback", headers=people.annie, params={"tab": "closed"})).json()
    assert [item["id"] for item in closed["items"]] == [str(task)] and closed["items"][0]["stage"] == "ignored"
    assert (await _move(api, people.sarthak, task, "restore")).json()["stage"] == "review"


async def test_reviewers_fill_in_the_task_and_each_change_is_recorded(api, db_session, people):
    task = await _task(db_session, people, solution=None)
    changed = await api.patch(f"/api/v2/feedback/{task}", headers=people.sarthak, json={"title": " Filter forgets ", "category": "bug", "proposed_solution": f" {SOLUTION} "})
    assert changed.status_code == 200, changed.text
    assert changed.json()["heading"] == "Filter forgets" and changed.json()["category"] == "bug" and changed.json()["proposed_solution"] == SOLUTION

    assert (await api.patch(f"/api/v2/feedback/{task}", headers=people.annie, json={"title": "No"})).status_code == 403
    assert (await api.patch(f"/api/v2/feedback/{task}", headers=people.sarthak, json={"category": "wish"})).status_code == 422
    history = (await api.get(f"/api/v2/feedback/{task}/activity", headers=people.annie)).json()
    # Saved together, they share a moment, so their order doesn't matter.
    assert sorted(entry["body"] for entry in history) == ["Changed the category", "Changed the solution", "Changed the title"]

    # Saving what's already there records nothing, and a blank title falls back to what they said.
    await api.patch(f"/api/v2/feedback/{task}", headers=people.sarthak, json={"category": "bug"})
    assert len((await api.get(f"/api/v2/feedback/{task}/activity", headers=people.annie)).json()) == 3
    assert (await api.patch(f"/api/v2/feedback/{task}", headers=people.sarthak, json={"title": ""})).json()["heading"] == "The filter forgets."


# ── Comments ─────────────────────────────────────────────────────────────────


async def test_whose_comment_steers_the_work(api, db_session, people):
    task = await _task(db_session, people)
    say = lambda headers, body: api.post(f"/api/v2/feedback/{task}/comments", headers=headers, json={"body": body})  # noqa: E731

    assert (await say(people.annie, "From Annie")).json()["steers"] is False
    assert (await say(people.sarthak, "From Sarthak, before")).json()["steers"] is True
    assert (await say(people.rakesh, "From Rakesh, before")).json()["steers"] is True
    await _move(api, people.rakesh, task, "fix_on_priority")
    # Once it's approved, only an approver's comment changes the work.
    assert (await say(people.sarthak, "From Sarthak, after")).json()["steers"] is False
    assert (await say(people.rakesh, "From Rakesh, after")).json()["steers"] is True

    assert (await say(people.john, "From John")).status_code == 403
    assert (await say(people.ada, "From Ada")).status_code == 403
    assert (await say(people.rakesh, "   ")).status_code == 422
    listed = (await api.get("/api/v2/feedback", headers=people.annie, params={"tab": "ready"})).json()["items"][0]
    assert listed["comments"] == 5


# ── Duplicates ───────────────────────────────────────────────────────────────


async def test_a_duplicate_folds_under_the_main_task_and_can_be_undone(api, db_session, people):
    main = await _task(db_session, people, said="The filter forgets.")
    copy = await _task(db_session, people, sender="ben", said="Filter resets when I go back")
    folded = await api.post(f"/api/v2/feedback/{copy}/duplicate", headers=people.sarthak, json={"of": str(main)})
    assert folded.status_code == 200, folded.text
    assert folded.json()["stage"] == "duplicate" and folded.json()["duplicate_of"] == {"id": str(main), "heading": "The filter forgets."}

    listed = (await api.get("/api/v2/feedback", headers=people.annie)).json()["items"]
    assert [item["id"] for item in listed] == [str(main)] and listed[0]["also_raised_by"] == ["Ben Rep"]

    undone = await _move(api, people.sarthak, copy, "restore")
    assert undone.json()["stage"] == "review" and undone.json()["duplicate_of"] is None
    assert (await api.get("/api/v2/feedback", headers=people.annie)).json()["items"][0]["also_raised_by"] == []


async def test_folding_keeps_one_main_task_and_refuses_what_makes_no_sense(api, db_session, people):
    main = await _task(db_session, people)
    middle = await _task(db_session, people, sender="ben")
    copy = await _task(db_session, people, sender="sarthak")
    closed = await _task(db_session, people, stage="ignored")
    duplicate = lambda task, of, headers=people.sarthak: api.post(f"/api/v2/feedback/{task}/duplicate", headers=headers, json={"of": str(of)})  # noqa: E731

    assert (await duplicate(copy, middle)).status_code == 200
    # Folding the middle one takes what's under it along, and a duplicate of a duplicate lands on the main task.
    assert (await duplicate(middle, main)).status_code == 200
    assert (await _row(db_session, copy)).duplicate_of_id == main
    other = await _task(db_session, people, sender="ada")
    assert (await duplicate(other, copy)).status_code == 200
    assert (await _row(db_session, other)).duplicate_of_id == main

    fresh = await _task(db_session, people)
    assert (await duplicate(fresh, fresh)).status_code == 422
    assert (await duplicate(fresh, closed)).status_code == 422
    assert (await duplicate(fresh, uuid.uuid4())).status_code == 422
    assert (await duplicate(fresh, main, people.annie)).status_code == 403
    assert (await _row(db_session, fresh)).stage == "review"
    options = (await api.get("/api/v2/feedback/open", headers=people.annie, params={"leave_out": str(fresh)})).json()
    assert {option["id"] for option in options} == {str(main)}


# ── Who can use the board ────────────────────────────────────────────────────


async def test_only_an_approver_changes_the_lists_and_each_change_is_logged(api, db_session, people):
    body = {"viewers": ["annie@beacon.li", "john.head@beacon.li"], "reviewers": ["sarthak@beacon.li"], "approvers": ["rakesh@beacon.li"]}
    assert (await api.put("/api/v2/feedback/access", headers=people.sarthak, json=body)).status_code == 403
    assert (await api.put("/api/v2/feedback/access", headers=people.annie, json=body)).status_code == 403
    assert (await api.put("/api/v2/feedback/access", headers=people.john, json=body)).status_code == 403
    assert (await api.get("/api/v2/feedback", headers=people.john)).status_code == 403

    saved = await api.put("/api/v2/feedback/access", headers=people.rakesh, json=body)
    assert saved.status_code == 200, saved.text
    assert (await api.get("/api/v2/feedback", headers=people.john)).status_code == 200
    logged = (await db_session.execute(text("SELECT actor_id, action, detail FROM access_events WHERE action = 'feedback_access'"))).all()
    assert len(logged) == 1 and logged[0].actor_id == people.ids["rakesh"] and logged[0].detail["after"]["viewers"] == body["viewers"]

    view = (await api.get("/api/v2/feedback/access", headers=people.annie)).json()
    assert view["can_edit"] is False and view["approvers"] == ["rakesh@beacon.li"]
    assert (await api.get("/api/v2/feedback/access", headers=people.rakesh)).json()["can_edit"] is True


async def test_the_lists_cant_be_emptied_of_approvers_or_reach_a_rep(api, db_session, people):
    nobody = await api.put("/api/v2/feedback/access", headers=people.rakesh, json={"viewers": [], "reviewers": [], "approvers": []})
    assert nobody.status_code == 422 and "approve" in nobody.json()["detail"]
    rep = await api.put("/api/v2/feedback/access", headers=people.rakesh, json={"viewers": ["ada.rep@beacon.li"], "reviewers": [], "approvers": ["rakesh@beacon.li"]})
    assert rep.status_code == 422 and "ada.rep@beacon.li" in rep.json()["detail"]
    stranger = await api.put("/api/v2/feedback/access", headers=people.rakesh, json={"viewers": ["nobody@example.com"], "reviewers": [], "approvers": ["rakesh@beacon.li"]})
    assert stranger.status_code == 422
    # A rep put on the list some other way still doesn't get in.
    await db_session.execute(text("UPDATE feedback_settings SET viewers = '[\"ada.rep@beacon.li\"]'::jsonb WHERE id = 1"))
    assert (await api.get("/api/v2/feedback", headers=people.ada)).status_code == 403


# ── Live, and telling whoever raised it ──────────────────────────────────────


async def test_going_live_tells_everyone_who_raised_it_once_each(api, db_session, people):
    main = await _task(db_session, people, stage="built", sender="ada", what_changed="The filter now stays.", where_to_check="/deals", commit_sha="abc1234")
    await _task(db_session, people, stage="duplicate", sender="ben", duplicate_of_id=main)
    await _task(db_session, people, stage="duplicate", sender="ada", duplicate_of_id=main)

    told = await board.mark_live(db_session, "Coordinator", [main], "6d21395bdeadbeef", "6d21395bdeadbeef", utc_now_naive())
    assert told == 2
    row = await _row(db_session, main)
    assert row.stage == "live" and row.live_at is not None and row.live_sha == "6d21395bdeadbeef"

    sends = await _sends(db_session, FEEDBACK_LIVE)
    assert sorted(send.recipients[0] for send in sends) == ["ada.rep@beacon.li", "ben.rep@beacon.li"]
    assert sends[0].subject == "What you raised is live: The filter forgets."
    assert "The filter now stays." in sends[0].body and "Where to see it: /deals" in sends[0].body and "You raised this." in sends[0].body
    assert '/deals"' in sends[0].html
    history = (await db_session.scalars(select(FeedbackActivityRecord).where(FeedbackActivityRecord.feedback_id == main))).all()
    assert [(entry.actor_label, entry.to_stage) for entry in history] == [("Coordinator", "live")]

    # It can't be told twice: it's no longer waiting to go live.
    with pytest.raises(Conflict):
        await board.mark_live(db_session, "Coordinator", [main], "6d21395bdeadbeef", "6d21395bdeadbeef", utc_now_naive())
    assert len(await _sends(db_session, FEEDBACK_LIVE)) == 2


@pytest.mark.parametrize("running", ["1111111aaaa", "", None])
async def test_it_wont_go_live_unless_the_build_named_is_the_one_running(db_session, people, running):
    task = await _task(db_session, people, stage="built")
    with pytest.raises(Conflict):
        await board.mark_live(db_session, "Coordinator", [task], "6d21395bdeadbeef", running, utc_now_naive())
    assert (await _row(db_session, task)).stage == "built"
    assert await _sends(db_session, FEEDBACK_LIVE) == []


async def test_a_short_build_id_matches_the_long_one_and_too_short_doesnt(db_session, people):
    task = await _task(db_session, people, stage="built")
    with pytest.raises(Conflict):
        await board.mark_live(db_session, "Coordinator", [task], "6d21", "6d21395bdeadbeef", utc_now_naive())
    assert await board.mark_live(db_session, "Coordinator", [task], "6d21395", "6d21395bdeadbeef", utc_now_naive()) == 1


async def test_someone_whos_left_isnt_told_and_it_doesnt_go_to_the_fallback_list(db_session, people):
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :id"), {"id": people.ids["ada"]})
    task = await _task(db_session, people, stage="built")
    assert await board.mark_live(db_session, "Coordinator", [task], "6d21395", "6d21395", utc_now_naive()) == 0
    assert await _sends(db_session, FEEDBACK_LIVE) == []


async def test_pausing_the_needs_you_rule_stops_its_bell_and_email(api, db_session, people):
    rule = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == "feedback_needs_you"))
    rule.enabled = False
    await db_session.flush()
    task = await _task(db_session, people)
    assert (await _move(api, people.sarthak, task, "fix_on_priority")).json()["stage"] == "waiting_approval"
    assert await _sends(db_session, FEEDBACK_NEEDS_YOU) == []
    assert (await db_session.scalar(text("SELECT count(*) FROM notifications WHERE type = 'feedback_needs_you'"))) == 0


async def test_silent_mode_doesnt_stop_these(api, db_session, people):
    await db_session.execute(text("UPDATE notification_settings SET intent_silent_mode = true WHERE id = 1"))
    task = await _task(db_session, people)
    await _move(api, people.sarthak, task, "fix_on_priority")
    assert len(await _sends(db_session, FEEDBACK_NEEDS_YOU)) == 1
    built = await _task(db_session, people, stage="built")
    assert await board.mark_live(db_session, "Coordinator", [built], "6d21395", "6d21395", utc_now_naive()) == 1


async def test_the_monday_roadmap_email_goes_to_approvers_and_only_with_something_to_say(db_session, people):
    await schedule._feedback_roadmap(db_session, await _settings(db_session), MONDAY_8AM_LA)
    assert await _sends(db_session, FEEDBACK_ROADMAP) == []

    rule = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == "feedback_roadmap"))
    rule.last_run_on = None
    await _task(db_session, people, stage="roadmap", said="Export to CSV")
    await _task(db_session, people, stage="review", said="Not on the roadmap")
    await db_session.flush()
    await schedule._feedback_roadmap(db_session, await _settings(db_session), MONDAY_8AM_LA)
    sends = await _sends(db_session, FEEDBACK_ROADMAP)
    assert [send.recipients for send in sends] == [["rakesh@beacon.li"]]
    assert sends[0].subject == "1 on the feedback roadmap" and "Export to CSV" in sends[0].body and "Not on the roadmap" not in sends[0].body

    # Once a Monday, and not on a Tuesday.
    await schedule._feedback_roadmap(db_session, await _settings(db_session), MONDAY_8AM_LA)
    rule.last_run_on = None
    await db_session.flush()
    await schedule._feedback_roadmap(db_session, await _settings(db_session), MONDAY_8AM_LA + timedelta(days=1))
    assert len(await _sends(db_session, FEEDBACK_ROADMAP)) == 1


async def _settings(db_session):
    from gtm.modules.notifications import settings as notification_settings

    return await notification_settings.load(db_session)


async def test_each_rule_is_seeded_and_the_release_note_says_so(db_session):
    rules = {rule.key: rule for rule in (await db_session.scalars(select(NotificationRuleRecord).where(NotificationRuleRecord.key.like("feedback_%")))).all()}
    assert set(rules) == {"feedback_received", "feedback_needs_you", "feedback_live", "feedback_roadmap"}
    assert all(rules[key].recipients == {"owner": True} and rules[key].enabled and rules[key].send_email for key in ("feedback_needs_you", "feedback_live", "feedback_roadmap"))
    assert rules["feedback_roadmap"].schedule == {"time": "08:00", "timezone": "America/Los_Angeles", "weekday": 0}
    notes = await db_session.scalar(text("SELECT notes_by_persona FROM release WHERE version = 'v4.2-fb-board'"))
    assert set(notes) == {"ae", "sdr", "admin"}
    lists = (await db_session.execute(text("SELECT viewers, reviewers, approvers, ai_read_enabled FROM feedback_settings WHERE id = 1"))).one()
    assert lists.approvers == ["rakesh@beacon.li"] and lists.reviewers == ["rakesh@beacon.li", "sarthak@beacon.li"] and "annie@beacon.li" in lists.viewers and lists.ai_read_enabled is False
