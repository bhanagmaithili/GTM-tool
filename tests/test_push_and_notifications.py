"""Notifications queue their push instead of sending inline, can join the
caller's transaction, and push delivery drops dead or unsafe subscriptions."""
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.api.v1.endpoints import push as push_endpoint
from app.core.url_safety import UnsafeURLError
from app.models.notification import Notification
from app.models.push_subscription import PushSubscription
from app.services import notifications
from app.services import push as push_service


class _NotifySession:
    def __init__(self, existing=None, flush_error=None):
        self.existing = existing
        self.flush_error = flush_error
        self.added = []
        self.commit = AsyncMock()
        self.refresh = AsyncMock()

    def add(self, obj):
        self.added.append(obj)

    @asynccontextmanager
    async def begin_nested(self):
        yield

    async def flush(self):
        if self.flush_error:
            raise self.flush_error

    async def execute(self, _stmt):
        existing = self.existing
        return SimpleNamespace(scalars=lambda: SimpleNamespace(first=lambda: existing))


@pytest.fixture
def queued(monkeypatch):
    queue = Mock()
    monkeypatch.setattr("app.tasks.push.queue_push", queue)
    inline = AsyncMock(side_effect=AssertionError("push must not be sent inline"))
    monkeypatch.setattr(push_service, "send_to_user", inline)
    return queue


async def test_push_is_queued_not_sent_inline(queued):
    session = _NotifySession()
    user_id = uuid4()
    note = await notifications.create_notification(session, user_id=user_id, type="next_step_due", title="Due")
    queued.assert_called_once()
    assert queued.call_args.args[0] == user_id
    assert queued.call_args.args[1]["data"]["notification_id"] == str(note.id)
    session.commit.assert_awaited_once()  # default keeps committing for existing callers


async def test_commit_false_leaves_the_transaction_to_the_caller(queued):
    session = _NotifySession()
    await notifications.create_notification(session, user_id=uuid4(), type="records_added", title="x",
                                            push=False, commit=False)
    assert len(session.added) == 1
    session.commit.assert_not_awaited()
    queued.assert_not_called()


async def test_concurrent_duplicate_returns_the_winner(queued):
    winner = Notification(id=uuid4(), user_id=uuid4(), type="next_step_due", title="Due", dedup_key="k")
    session = _NotifySession(flush_error=IntegrityError("INSERT", {}, Exception("uq_notifications_user_dedup")))
    calls = iter([None, winner])

    async def execute(_stmt):
        found = next(calls)
        return SimpleNamespace(scalars=lambda: SimpleNamespace(first=lambda: found))

    session.execute = execute
    note = await notifications.create_notification(session, user_id=winner.user_id, type="next_step_due",
                                                   title="Due", dedup_key="k", commit=False)
    assert note is winner
    queued.assert_not_called()


# ── delivery ────────────────────────────────────────────────────────────────

def _sub(endpoint="https://fcm.googleapis.com/fcm/send/abc"):
    return PushSubscription(id=uuid4(), user_id=uuid4(), endpoint=endpoint, p256dh="k", auth="a")


@pytest.mark.parametrize("status, removed", [(400, 1), (403, 1), (404, 1), (410, 1), (429, 0), (500, 0), (None, 0)])
async def test_dead_subscriptions_are_pruned(monkeypatch, status, removed):
    sub = _sub()
    monkeypatch.setattr(push_service, "vapid_configured", lambda: True)
    monkeypatch.setattr(push_service.asyncio, "to_thread", AsyncMock(return_value=(False, status)))
    session = SimpleNamespace(
        execute=AsyncMock(return_value=SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [sub]))),
        add=Mock(), commit=AsyncMock(),
    )
    summary = await push_service.send_to_user(session, sub.user_id, {"type": "test"})
    assert summary["removed"] == removed
    assert session.execute.await_count == 1 + removed  # the DELETE only when pruning


def test_private_endpoint_is_never_posted_to(monkeypatch):
    monkeypatch.setattr(push_service, "vapid_configured", lambda: True)
    monkeypatch.setattr(push_service, "ensure_public_http_url", Mock(side_effect=UnsafeURLError("private")))
    webpush = Mock()
    monkeypatch.setattr(push_service, "webpush", webpush, raising=False)
    ok, status = push_service._send_one(_sub("http://10.0.0.5/push"), {"type": "test"})
    assert (ok, status) == (False, push_service._UNSAFE_ENDPOINT)
    webpush.assert_not_called()


def test_dns_blip_skips_the_send_but_keeps_the_device(monkeypatch):
    monkeypatch.setattr(push_service, "vapid_configured", lambda: True)
    monkeypatch.setattr(push_service, "ensure_public_http_url",
                        Mock(side_effect=UnsafeURLError("fcm.googleapis.com does not resolve")))
    assert push_service._send_one(_sub(), {"type": "test"}) == (False, None)


@pytest.mark.parametrize("endpoint", ["http://fcm.googleapis.com/fcm/send/abc", "https://10.0.0.5/push"])
async def test_subscribe_rejects_unsafe_endpoints(monkeypatch, endpoint):
    async def check(url):
        if "10.0.0.5" in url:
            raise UnsafeURLError("10.0.0.5 resolves to a non-public address")
        return url

    monkeypatch.setattr(push_endpoint, "ensure_public_http_url_async", check)
    session = SimpleNamespace(execute=AsyncMock(), add=Mock(), commit=AsyncMock())
    payload = push_endpoint.SubscriptionPayload(endpoint=endpoint, keys={"p256dh": "k", "auth": "a"})
    with pytest.raises(HTTPException) as exc:
        await push_endpoint.subscribe(payload, SimpleNamespace(id=uuid4()), session)
    assert exc.value.status_code == 422
    session.execute.assert_not_awaited()


def test_queue_push_never_raises(monkeypatch):
    from app.tasks import push as push_task

    publish = Mock(side_effect=ConnectionError("redis down"))
    monkeypatch.setattr(push_task.send_push_notification, "apply_async", publish)
    push_task.queue_push(uuid4(), {"title": "x"})
    assert publish.call_args.kwargs == {"retry": False}


def test_push_task_is_registered_for_the_worker():
    """app.tasks.push is not in celery_app.include yet; cadence_scheduler (which
    is) imports it so a worker can run queued pushes."""
    from app.tasks import cadence_scheduler

    assert "app.tasks.push.send_push_notification" in cadence_scheduler.celery_app.tasks
