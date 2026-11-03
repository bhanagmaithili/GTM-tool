"""Zippy write actions are proposals until the user confirms them.

update_deal / create_task used to write the moment the model called them, so a
prompt-injected email or Drive file could change a deal; "ask first" lived only
in the system prompt. They now build a pending action, and the confirm path
applies it the way the normal API does (stage history and activity attributed
to the confirming user, milestone, broadcast). Soft-deleted deals are never
proposed or applied. Pure-logic tests with fakes; no database.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services import zippy_actions
from app.services.zippy_actions import ActionError


class _Result:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class FakeSession:
    def __init__(self, deal=None, contact=None, company=None):
        self.deal = deal
        self.contact = contact
        self.company = company
        self.added = []
        self.commits = 0
        self.statements = []

    async def execute(self, stmt):
        sql = str(stmt)
        self.statements.append(sql)
        if "FROM deals" in sql:
            return _Result(self.deal)
        if "FROM companies" in sql:
            return _Result(self.company)
        return _Result(None)

    async def get(self, model, ident):
        if model.__name__ == "Contact":
            return self.contact
        if model.__name__ == "Company":
            return self.company
        return None

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.commits += 1


def _deal(**kw):
    base = dict(
        id=uuid4(), name="Acme Platform", stage="demo_done", company_id=None, next_step=None,
        next_step_due_at=None, value=Decimal("1000"), close_date_est=None, description=None,
        tags=[], qualification={}, deleted_at=None, stage_entered_at=None, updated_at=None,
    )
    base.update(kw)
    return SimpleNamespace(**base)


@pytest.fixture
def stages(monkeypatch):
    valid = {"demo_done", "poc_agreed", "demo_scheduled", "closed_won", "closed_lost"}

    async def resolve(session, stage, default=None):
        candidate = str(stage or "").strip().lower()
        return candidate if candidate in valid else default

    monkeypatch.setattr("app.services.deal_stages.resolve_valid_deal_stage", resolve)


# ── proposals write nothing ───────────────────────────────────────────────────


def test_deal_update_is_only_proposed(stages):
    deal = _deal()
    session = FakeSession(deal=deal)
    action = asyncio.run(zippy_actions.propose_deal_update(
        session, {"deal_id": str(deal.id), "stage": "poc_agreed", "value": 150000}
    ))
    assert action["type"] == zippy_actions.PENDING_ACTION_TYPE
    assert action["status"] == zippy_actions.STATUS_PENDING
    assert action["payload"] == {"stage": "poc_agreed", "value": "150000"}
    assert {c["field"] for c in action["changes"]} == {"stage", "value"}
    # Nothing written, nothing committed, the deal object untouched.
    assert session.added == [] and session.commits == 0
    assert deal.stage == "demo_done"


def test_soft_deleted_deal_is_never_proposed(stages):
    session = FakeSession(deal=None)  # the live-deal query filters deleted_at
    with pytest.raises(ActionError):
        asyncio.run(zippy_actions.propose_deal_update(session, {"deal_id": str(uuid4()), "value": 1}))
    assert "deleted_at IS NULL" in session.statements[0]


def test_unknown_stage_is_rejected(stages):
    deal = _deal()
    with pytest.raises(ActionError):
        asyncio.run(zippy_actions.propose_deal_update(FakeSession(deal=deal), {"deal_id": str(deal.id), "stage": "won-ish"}))


def test_closed_lost_needs_a_close_reason(stages):
    deal = _deal()
    with pytest.raises(ActionError, match="close_reason"):
        asyncio.run(zippy_actions.propose_deal_update(FakeSession(deal=deal), {"deal_id": str(deal.id), "stage": "closed_lost"}))
    action = asyncio.run(zippy_actions.propose_deal_update(
        FakeSession(deal=deal), {"deal_id": str(deal.id), "stage": "closed_lost", "close_reason": "budget"}
    ))
    assert action["payload"]["close_reason"] == "budget"


def test_due_dates_keep_the_users_offset():
    deal = _deal()
    action = asyncio.run(zippy_actions.propose_deal_update(
        FakeSession(deal=deal), {"deal_id": str(deal.id), "next_step_due_at": "2026-06-08T09:00:00+05:30"}
    ))
    assert action["payload"]["next_step_due_at"] == "2026-06-08T03:30:00"


def test_task_is_only_proposed_and_needs_a_live_record():
    contact = SimpleNamespace(first_name="Ann", last_name="Lee")
    session = FakeSession(contact=contact)
    action = asyncio.run(zippy_actions.propose_task_create(
        session, {"title": "Send pricing", "entity_type": "contact", "entity_id": str(uuid4())}
    ))
    assert action["kind"] == zippy_actions.KIND_TASK_CREATE
    assert action["entity_name"] == "Ann Lee"
    assert session.added == []

    with pytest.raises(ActionError):
        asyncio.run(zippy_actions.propose_task_create(
            FakeSession(deal=None), {"title": "Call", "entity_type": "deal", "entity_id": str(uuid4())}
        ))


# ── applying mirrors the deals / tasks API ────────────────────────────────────


@pytest.fixture
def apply_fakes(monkeypatch, stages):
    calls = {"transitions": [], "milestones": [], "broadcasts": [], "updates": []}

    async def record_transition(session, **kwargs):
        calls["transitions"].append(kwargs)

    async def record_milestone(session, **kwargs):
        calls["milestones"].append(kwargs)

    async def repo_update(self, obj, data):
        calls["updates"].append(dict(data))
        for key, value in data.items():
            setattr(obj, key, value)
        return obj

    monkeypatch.setattr("app.services.deal_stage_history.record_stage_transition", record_transition)
    monkeypatch.setattr("app.services.company_stage_milestones.record_deal_stage_milestone", record_milestone)
    monkeypatch.setattr("app.repositories.deal.DealRepository.update", repo_update)
    monkeypatch.setattr(
        "app.services.realtime.broadcaster.publish_deal_change",
        lambda kind, deal_id, stage=None: calls["broadcasts"].append((kind, stage)),
    )
    # What a stage asks of MEDDPICC has its own tests (tests/gtm/test_gtm_meddpicc_moves.py); here nothing's short.
    calls["short"] = []

    async def gates(session):
        return SimpleNamespace(label=lambda stage: stage.upper().replace("_", " "))

    monkeypatch.setattr("gtm.modules.meddpicc.readiness.load", gates)
    monkeypatch.setattr("gtm.modules.meddpicc.readiness.shortfalls", lambda *_: calls["short"])
    return calls


def _action_for(deal, payload, changes=()):
    return {"kind": zippy_actions.KIND_DEAL_UPDATE, "deal_id": str(deal.id), "payload": payload, "changes": list(changes)}


def test_confirmed_stage_change_is_recorded_like_a_manual_move(apply_fakes):
    user = SimpleNamespace(id=uuid4())
    deal = _deal()
    session = FakeSession(deal=deal)

    result = asyncio.run(zippy_actions.apply_deal_update(
        session, user=user, action=_action_for(deal, {"stage": "poc_agreed"})
    ))

    stage_activity = next(a for a in session.added if getattr(a, "type", None) == "stage_change")
    assert stage_activity.content == "Stage moved from demo_done to poc_agreed"
    assert stage_activity.created_by_id == user.id
    transition = apply_fakes["transitions"][0]
    assert transition["changed_by_id"] == user.id and transition["source"] == "zippy"
    assert apply_fakes["milestones"][0]["stage"] == "poc_agreed"
    assert apply_fakes["broadcasts"] == [("deal.stage_changed", "poc_agreed")]
    assert apply_fakes["updates"][0]["days_in_stage"] == 0
    assert result["stage_changed"] is True and result["from_stage"] == "demo_done"
    assert result["deal_link"] == f"/deals/{deal.id}"


def test_confirmed_field_changes_log_a_field_change_activity(apply_fakes):
    user = SimpleNamespace(id=uuid4())
    deal = _deal()
    session = FakeSession(deal=deal)

    asyncio.run(zippy_actions.apply_deal_update(
        session, user=user, action=_action_for(deal, {"next_step": "Send proposal", "value": "2500"})
    ))

    activity = next(a for a in session.added if getattr(a, "type", None) == "field_change")
    assert "Next step updated: Send proposal" in activity.content
    assert "Amount changed to $2500" in activity.content
    update = apply_fakes["updates"][0]
    # Same default as the drawer: a next step without a due date gets one.
    assert update["next_step_due_at"] > datetime.utcnow()
    assert apply_fakes["broadcasts"] == [("deal.updated", "demo_done")]


def test_closed_won_merges_the_close_reason_into_qualification(apply_fakes):
    deal = _deal(qualification={"meddpicc": {"m": 1}})
    asyncio.run(zippy_actions.apply_deal_update(
        FakeSession(deal=deal), user=SimpleNamespace(id=uuid4()),
        action=_action_for(deal, {"stage": "closed_won", "close_reason": "pricing"}),
    ))
    qualification = apply_fakes["updates"][0]["qualification"]
    assert qualification["close_reason"] == "pricing"
    assert qualification["meddpicc"] == {"m": 1}


def test_a_move_short_of_the_stages_meddpicc_is_refused_and_nothing_changes(apply_fakes):
    short = SimpleNamespace(problem=lambda: "Champion: Identified needed, you have Not started")
    apply_fakes["short"].append(short)
    with pytest.raises(ActionError, match="POC AGREED needs more MEDDPICC first: Champion: Identified needed"):
        asyncio.run(zippy_actions.apply_deal_update(FakeSession(deal=_deal()), user=SimpleNamespace(id=uuid4()), action=_action_for(_deal(), {"stage": "poc_agreed"})))
    assert apply_fakes["updates"] == [] and apply_fakes["transitions"] == []


def test_deal_deleted_after_the_proposal_is_not_updated(apply_fakes):
    with pytest.raises(ActionError):
        asyncio.run(zippy_actions.apply_deal_update(
            FakeSession(deal=None), user=SimpleNamespace(id=uuid4()),
            action=_action_for(_deal(), {"value": "1"}),
        ))
    assert apply_fakes["updates"] == []


def test_demo_reschedule_is_logged_like_the_deals_api(apply_fakes):
    deal = _deal(stage="demo_scheduled", close_date_est=date(2026, 6, 1))
    session = FakeSession(deal=deal)
    asyncio.run(zippy_actions.apply_deal_update(
        session, user=SimpleNamespace(id=uuid4()), action=_action_for(deal, {"close_date_est": "2026-06-09"})
    ))
    assert any(getattr(a, "type", None) == "demo_rescheduled" for a in session.added)


def test_confirmed_task_matches_a_manual_task():
    user = SimpleNamespace(id=uuid4())
    session = FakeSession(contact=SimpleNamespace(first_name="Ann", last_name="Lee"))
    result = asyncio.run(zippy_actions.apply_task_create(session, user=user, action={
        "title": "Send pricing", "entity_type": "contact", "entity_id": str(uuid4()),
        "due_at": "2026-06-04T12:30:00", "priority": "high",
    }))
    task = session.added[0]
    assert (task.task_type, task.source, task.assigned_role) == ("manual", "manual", None)
    assert task.created_by_id == user.id and task.assigned_to_id == user.id
    assert session.commits == 1
    assert result["title"] == "Send pricing"


# ── confirm/cancel state machine ──────────────────────────────────────────────


def test_only_pending_or_stale_claims_can_be_confirmed():
    now = datetime.utcnow()
    assert zippy_actions.can_claim({"status": "pending"}, now)
    assert not zippy_actions.can_claim({"status": "applied"}, now)
    assert not zippy_actions.can_claim({"status": "cancelled"}, now)
    assert not zippy_actions.can_claim({"status": "applying", "claimed_at": now.isoformat()}, now)
    stale = (now - zippy_actions.STALE_CLAIM - timedelta(seconds=1)).isoformat()
    assert zippy_actions.can_claim({"status": "applying", "claimed_at": stale}, now)


def test_with_action_returns_a_new_list():
    artifacts = [
        {"type": "pending_action", "action_id": "a1", "status": "pending"},
        {"type": "mom", "url": "/x"},
    ]
    updated = zippy_actions.with_action(artifacts, "a1", status="applied")
    assert updated is not artifacts
    assert artifacts[0]["status"] == "pending"
    assert zippy_actions.find_action(updated, "a1")["status"] == "applied"
    assert zippy_actions.find_action(updated, "missing") is None
