"""POST /zippy/messages/{id}/actions/{id}/confirm|cancel — the only Zippy writes.

The proposal lives on the assistant message; confirming claims it (so a
double click can't apply twice), applies it through zippy_actions and records
the outcome on the card. Route functions are called directly with fakes.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import BackgroundTasks, HTTPException

from app.api.v1.endpoints import zippy as zippy_endpoint
from app.services import zippy_actions


class FakeSession:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    def add(self, obj):
        pass

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def _message(status="pending"):
    return SimpleNamespace(
        id=uuid4(),
        artifacts=[{
            "type": "pending_action", "action_id": "a1", "kind": "deal_update", "status": status,
            "deal_id": str(uuid4()), "payload": {"stage": "poc_agreed"}, "changes": [],
        }],
    )


@pytest.fixture
def wired(monkeypatch):
    message = _message()

    async def load(session, message_id, user_id):
        return message

    monkeypatch.setattr(zippy_endpoint, "_load_message_for_update", load)
    monkeypatch.setattr(zippy_endpoint, "flag_modified", lambda obj, key: None)
    applied = []

    async def apply(session, *, user, action):
        applied.append(action["status"])
        return {"deal_name": "Acme", "stage_changed": True, "from_stage": "demo_done", "to_stage": "poc_agreed"}

    monkeypatch.setattr(zippy_actions, "apply_action", apply)
    return message, applied


def _user():
    return SimpleNamespace(id=uuid4(), name="Rep", email="rep@beacon.li")


def _confirm(message, background=None):
    return asyncio.run(zippy_endpoint.confirm_action(
        message.id, "a1", FakeSession(), _user(), background or BackgroundTasks()
    ))


def test_confirm_claims_applies_and_records_the_result(wired):
    message, applied = wired
    background = BackgroundTasks()
    response = _confirm(message, background)
    assert response.action["status"] == "applied"
    assert applied == ["applying"]  # claimed before applying
    assert message.artifacts[0]["result"]["to_stage"] == "poc_agreed"
    # A confirmed stage move sends the same alert a manual move does.
    assert len(background.tasks) == 1


def test_second_confirm_is_rejected(wired):
    message, applied = wired
    _confirm(message)
    with pytest.raises(HTTPException) as exc:
        _confirm(message)
    assert exc.value.status_code == 409
    assert applied == ["applying"]


def test_failed_apply_is_recorded_on_the_card(wired, monkeypatch):
    message, _ = wired

    async def apply(session, *, user, action):
        raise zippy_actions.ActionError("This deal no longer exists.")

    monkeypatch.setattr(zippy_actions, "apply_action", apply)
    with pytest.raises(HTTPException) as exc:
        _confirm(message)
    assert exc.value.status_code == 422
    assert message.artifacts[0]["status"] == "failed"
    assert message.artifacts[0]["error"] == "This deal no longer exists."


def test_cancel_only_from_pending(wired):
    message, applied = wired
    response = asyncio.run(zippy_endpoint.cancel_action(message.id, "a1", FakeSession(), _user()))
    assert response.action["status"] == "cancelled"
    with pytest.raises(HTTPException) as exc:
        _confirm(message)
    assert exc.value.status_code == 409
    assert applied == []


def test_unknown_action_is_404(wired):
    message, _ = wired
    with pytest.raises(HTTPException) as exc:
        asyncio.run(zippy_endpoint.confirm_action(message.id, "nope", FakeSession(), _user(), BackgroundTasks()))
    assert exc.value.status_code == 404


def test_send_rejects_oversized_or_non_image_attachments():
    def send(**kw):
        payload = zippy_endpoint.SendMessageRequest(message="read this", **kw)
        return asyncio.run(zippy_endpoint.send_message(payload, FakeSession(), _user()))

    with pytest.raises(HTTPException) as exc:
        send(image_base64="A" * (zippy_endpoint.MAX_IMAGE_BASE64_CHARS + 1), image_media_type="image/png")
    assert exc.value.status_code == 413
    with pytest.raises(HTTPException) as exc:
        send(image_base64="AAAA", image_media_type="application/pdf")
    assert exc.value.status_code == 415


def test_send_passes_the_browser_timezone(monkeypatch):
    seen = {}

    async def run_turn(session, **kwargs):
        seen.update(kwargs)
        return SimpleNamespace(
            conversation_id=uuid4(), message_id=uuid4(), content="ok", citations=[], artifacts=[],
            created_at=__import__("datetime").datetime.utcnow(),
        )

    monkeypatch.setattr(zippy_endpoint, "run_turn", run_turn)
    payload = zippy_endpoint.SendMessageRequest(message="remind me tomorrow", timezone="Asia/Kolkata")
    asyncio.run(zippy_endpoint.send_message(payload, FakeSession(), _user()))
    assert seen["timezone_name"] == "Asia/Kolkata"
