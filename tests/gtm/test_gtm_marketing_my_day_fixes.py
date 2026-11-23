"""My day (Marketing) fixes: tile == To approve rows == Review load 'Waiting for you'; verb-first titles and reasons per kind; test items hidden; the decision endpoint and decision tasks without a payload."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import text

from gtm.modules.content import queues
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.myday import marketing_items as items
from gtm.modules.myday import marketing_words as words
from gtm.modules.myday.marketing_team import team_load
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

NOW = datetime(2026, 11, 17, 12, 0)
URL = "/api/v2/marketing/my-day"
H = {workspace.HEADER: "marketing"}


@pytest.fixture(autouse=True)
def _marketing(db_session):
    workspace.scope(db_session, workspace.MARKETING)
    yield
    workspace.scope(db_session, workspace.SALES)


async def _person(session, role="marketing", name=None):
    user = await make_user(session, role=role, **({"name": name} if name else {}))
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **H}


async def _task(session, owner, title, due, *, source="manual", key=None, payload=None, status="open", created=None):
    tid = uuid.uuid4()
    await session.execute(text(
        "INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, source, system_key, due_at, assigned_to_id, created_by_id, action_payload, created_at, updated_at, workspace) "
        "VALUES (:id, 'marketing', :id, 'manual', :t, :s, 'medium', :src, :k, :due, :o, :o, CAST(:p AS jsonb), :n, :n, 'marketing')"),
        {"id": tid, "t": title, "s": status, "src": source, "k": key, "due": due, "o": owner, "p": json.dumps(payload or {}), "n": created or NOW})
    return tid


async def _piece(session, owner, title, status="in_review", approver=None, **more):
    p = Piece(id=uuid.uuid4(), kind="blog", title=title, status=status, owner_id=owner, author_id=owner, approver_id=approver, created_at=NOW, updated_at=datetime(2026, 11, 19, 9), **more)
    session.add(p)
    await session.flush()
    return p


async def test_tile_equals_to_approve_rows_equals_review_load_and_test_pieces_are_left_out(api, db_session):
    me, headers = await _person(db_session, name="Raghav")
    author, _ = await _person(db_session)
    for t in ("A", "B"):
        await _piece(db_session, author, t, approver=me)
    await _piece(db_session, author, "[TEST] c", approver=me)
    await _piece(db_session, author, "D", status="draft", approver=me)
    body = (await api.get(f"{URL}?tz=UTC", headers=headers)).json()
    rows = await queues.to_approve(db_session, me)
    load = (await api.get("/api/v2/content-sequences/review-load", headers=headers)).json()
    assert body["counts"]["to_approve"] == len(rows) == 2 == sum(r["in_review_mine"] for r in load["rows"])
    assert (await queues.counts(db_session, me))["to_approve"] == 2
    assert {t.approvals_waiting for t in await team_load(db_session) if t.user_id == me} == {2}


async def test_titles_are_verb_first_with_a_reason_per_kind(db_session):
    me = await make_user(db_session, role="marketing")
    seq = Sequence(id=uuid.uuid4(), name="Newsletter", start_date=date(2026, 11, 1), status="approved", owner_id=me)
    db_session.add(seq)
    await db_session.flush()
    theme = Step(id=uuid.uuid4(), sequence_id=seq.id, position=0, kind="theme_request")
    db_session.add(theme)
    run = Run(id=uuid.uuid4(), sequence_id=seq.id, period_start=date(2026, 11, 16))
    db_session.add(run)
    await db_session.flush()
    await _task(db_session, me, "Give the theme for Newsletter (2026-11-14)", NOW - timedelta(days=3), source="content_sequence", key=f"content_run:{run.id}:{theme.id}")
    await _task(db_session, me, "Approve the 8 content sequences", NOW + timedelta(days=1), created=datetime(2026, 11, 18, 8))
    await _task(db_session, me, "Brevo sync failed for 12 Nov 2026", NOW + timedelta(days=1), source="tool_sync", key="tool_sync_failed:brevo")
    await _task(db_session, me, "Decide HighRadius naming", NOW + timedelta(days=1))
    await _task(db_session, me, "Plain thing", NOW + timedelta(days=1))
    approver = await _piece(db_session, me, "How to cut time", approver=me, check_verdict="fail", check_raw={"checks": [{"id": str(i), "result": "fail" if i < 2 else "pass"} for i in range(12)]})
    out = {i.title: i for i in await items.my_items(db_session, me, "UTC", NOW)}
    t = out["Choose the theme: Newsletter"]
    assert t.reason == "3 days late. The agent drafts after you choose." and t.link is None and t.open_as == "task"
    s = out["Approve the 8 content sequences"]
    assert s.reason == "Drafting starts only after this. Waiting since 18 Nov." and s.link == "/marketing/sequences"
    f = out["Fix the Brevo sync"]
    assert f.link == "/settings/integrations" and "12 Nov 2026" in f.reason
    assert out["Decide: HighRadius naming"].open_as == "task" and out["Decide: HighRadius naming"].link is None
    assert out["Plain thing"].reason is None  # never "Added by <person> on <date>": that is not a reason
    p = out["Approve: How to cut time"]
    assert p.reason == "Blog · Checker: 2 of 12 checks failed · waiting since 19 Nov" and p.open_as == "piece" and p.open_id == str(approver.id)


async def test_test_items_are_hidden_and_old_tasks_still_listed_for_the_fold(db_session):
    me = await make_user(db_session, role="marketing")
    for title in ("[TEST] task", "TEST", "TEST-VERIFY check", "Testing the plan"):
        await _task(db_session, me, title, NOW + timedelta(days=1))
    await _piece(db_session, me, "TEST piece", status="draft")
    await _task(db_session, me, "Ancient", NOW - timedelta(days=30))
    got = {i.title: i for i in await items.my_items(db_session, me, "UTC", NOW)}
    assert set(got) == {"Testing the plan", "Ancient"}
    assert got["Ancient"].group == "overdue" and got["Ancient"].task_id is not None and got["Ancient"].due_on == date(2026, 10, 18)


async def test_decision_is_recorded_stores_and_closes_the_task(api, db_session):
    me, headers = await _person(db_session)
    payload = {"decision": {"question": "Name HighRadius?", "options": ["Name them", "Do not name them"], "place": {"url": "/marketing/permissions", "label": "Customer permissions"}}}
    tid = await _task(db_session, me, "Name the customer?", NOW, payload=payload)
    view = (await api.get(f"{URL}/tasks/{tid}/decision", headers=headers)).json()
    assert view["is_decision"] and view["options"] == ["Name them", "Do not name them"] and view["place_url"] == "/marketing/permissions" and view["decided"] is None
    assert (await api.post(f"{URL}/tasks/{tid}/decision", json={"option": "Other"}, headers=headers)).status_code == 422
    done = await api.post(f"{URL}/tasks/{tid}/decision", json={"option": "Do not name them", "note": "No consent"}, headers=headers)
    assert done.status_code == 200 and done.json()["decided"]["option"] == "Do not name them"
    row = (await db_session.execute(text("SELECT status, action_payload->'decision_result'->>'note' n FROM tasks WHERE id=:i"), {"i": tid})).one()
    assert row.status == "completed" and row.n == "No consent"
    assert "Decision recorded: Do not name them. No consent" in (await db_session.execute(text("SELECT string_agg(body, '|') FROM task_comments WHERE task_id=:i"), {"i": tid})).scalar_one()
    assert (await api.post(f"{URL}/tasks/{tid}/decision", json={"option": "Name them"}, headers=headers)).status_code == 422  # one answer only
    other, oh = await _person(db_session)
    t2 = await _task(db_session, me, "Another", NOW, payload=payload)
    assert (await api.post(f"{URL}/tasks/{t2}/decision", json={"option": "Name them"}, headers=oh)).status_code == 403


async def test_a_decision_task_without_a_payload_is_still_a_decision_with_no_options(api, db_session):
    me, headers = await _person(db_session)
    tid = await _task(db_session, me, "Decide HighRadius naming (no consent found)", NOW)
    view = (await api.get(f"{URL}/tasks/{tid}/decision", headers=headers)).json()
    assert view["is_decision"] and view["options"] == [] and view["decided"] is None
    assert (await api.post(f"{URL}/tasks/{tid}/decision", json={"option": "x"}, headers=headers)).status_code == 422
    plain = await _task(db_session, me, "Write the post", NOW)
    assert (await api.get(f"{URL}/tasks/{plain}/decision", headers=headers)).json()["is_decision"] is False


def test_words_are_pure_functions_of_the_kind():
    assert words.what_of("task", "Decision: x", None, None, {}, None) == "decision"
    assert words.what_of("content_step", "x", "content_sequence", None, {}, "agent") == "draft_by_hand"
    assert words.piece_words.__doc__ and words.checker_part("pass", []) is None


import pytest as _pytest  # noqa: E402

pytestmark = _pytest.mark.usefixtures("old_flow_pieces_listed")  # these tests predate the new-flow-only My day (P1)
