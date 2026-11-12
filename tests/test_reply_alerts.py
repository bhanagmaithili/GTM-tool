"""Reply alerts are delivered like every other alert, in the capture's own transaction, and never break the capture."""
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

from app.services import reply_alerts


class FakeSession:
    def __init__(self):
        self.savepoints = 0

    @asynccontextmanager
    async def _savepoint(self):
        self.savepoints += 1
        yield

    def begin_nested(self):
        return self._savepoint()


async def test_each_alert_becomes_a_notification_without_committing(monkeypatch):
    sdr, prospect = uuid4(), uuid4()
    sent = []
    alert = SimpleNamespace(user_id=sdr, kind="reply_received", title="Ada replied", body="Tuesday works.", dedup_key="alert:reply:m1", payload={"x": 1})

    async def fake_alerts(session, **kwargs):
        assert kwargs == {"contact_id": prospect, "received_by": None, "key": "m1", "subject": "Re: hi", "text": "Tuesday works.", "skip": (), "on_email": None}
        return [alert]

    async def fake_notify(session, **kwargs):
        sent.append(kwargs)

    monkeypatch.setattr("gtm.modules.alerts.replies.reply_alerts", fake_alerts)
    async def no_campaign(session, contact_id):
        return None

    monkeypatch.setattr("app.services.notifications.create_notification", fake_notify)
    monkeypatch.setattr(reply_alerts, "_campaign_side", no_campaign)
    session = FakeSession()
    told = await reply_alerts.tell_about_reply(session, contact_id=prospect, received_by=None, key="m1", subject="Re: hi", text="Tuesday works.")
    assert told == 1 and session.savepoints == 1
    assert sent == [{"user_id": sdr, "type": "reply_received", "title": "Ada replied", "body": "Tuesday works.", "action_payload": {"x": 1},
                     "dedup_key": "alert:reply:m1", "commit": False, "workspace": None}]  # fmt: skip


async def test_a_failing_alert_never_breaks_the_capture(monkeypatch):
    async def broken(session, **kwargs):
        raise RuntimeError("database hiccup")

    monkeypatch.setattr("gtm.modules.alerts.replies.reply_alerts", broken)
    assert await reply_alerts.tell_about_reply(FakeSession(), contact_id=uuid4(), received_by=None, key="m2") == 0


def test_a_reply_is_named_by_its_message_id_else_its_thread_and_time():
    contact = uuid4()
    assert reply_alerts.reply_key(SimpleNamespace(message_id="<abc@mail>", thread_id="t", date="d"), contact) == "<abc@mail>"
    assert reply_alerts.reply_key(SimpleNamespace(message_id=None, thread_id="t1", date="Tue"), contact) == f"{contact}:t1:Tue"
