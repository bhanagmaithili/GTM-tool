"""Events accounts review: the alert stays in the bell (no browser push), and a row whose account was deleted can't be approved."""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from sqlalchemy import select, update

from app.models.notification import Notification
from gtm.modules.alerts import catalog
from gtm.modules.alerts.schemas import Alert
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events.accounts_flags import DELETED_WORDS
from gtm.modules.events.accounts_models import EventAccountRecord
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_accounts import NOW
from tests.gtm.test_gtm_events_accounts_review import url
from tests.gtm.test_gtm_events_accounts_review_bulk import group, staged


async def run_job(monkeypatch, db_session, alerts):
    """Run the hourly delivery job on the test session with these alerts due; returns the pushes that were queued."""
    import sqlalchemy.ext.asyncio as aio
    import sqlalchemy.orm as orm

    import app.tasks.push as push
    from app.tasks.alert_rules import _deliver

    class Engine:
        async def dispose(self):
            return None

    @asynccontextmanager
    async def session_cm():
        yield db_session

    async def fake_due(session, now=None):
        return alerts

    pushes = []
    monkeypatch.setattr(aio, "create_async_engine", lambda *a, **k: Engine())
    monkeypatch.setattr(orm, "sessionmaker", lambda *a, **k: session_cm)
    monkeypatch.setattr("gtm.modules.alerts.engine.due_alerts", fake_due)
    monkeypatch.setattr(push, "queue_push", lambda user_id, payload: pushes.append((user_id, payload["data"]["type"])))
    await _deliver()
    return pushes


async def test_the_review_alert_is_bell_only_and_every_other_rule_still_pushes(db_session, monkeypatch):
    assert catalog.BY_KEY["event_accounts_review"].push is False
    assert [r.key for r in catalog.RULES if r.key not in ("event_accounts_review", "event_hot_lead", "approval_waiting") and not r.push] == []  # the default is unchanged: every other rule pushes (the hot-lead alert is the second bell-only rule, the event approval waiting rule the third)
    assert catalog.BY_KEY["checklist_overdue"].push is True
    user = await make_user(db_session, role="admin")
    alerts = [Alert(user_id=user, kind=kind, title=kind, body="b", dedup_key=f"alert:{kind}:{uuid.uuid4()}") for kind in ("event_accounts_review", "checklist_overdue")]
    pushes = await run_job(monkeypatch, db_session, alerts)
    rows = {n.type for n in (await db_session.scalars(select(Notification).where(Notification.user_id == user))).all()}
    assert rows == {"event_accounts_review", "checklist_overdue"}  # both reach the bell
    assert pushes == [(user, "checklist_overdue")]  # only the other rule pushes


async def test_a_row_whose_account_was_deleted_is_not_approvable(api, db_session):
    token, event, by = await staged(api, db_session)
    gone = by["Fresh Co"]
    row_id = gone.id
    await db_session.execute(update(AccountRecord).where(AccountRecord.id == gone.account_id).values(deleted_at=NOW))
    await db_session.commit()
    # The reasons panel does not crash and says what to do; Approve is not offered.
    res = await api.get(url(event, f"/{gone.id}/review/detail"), headers=token)
    assert res.status_code == 200, res.text
    detail = res.json()
    assert detail["can_approve_now"] is False and detail["rule"] == DELETED_WORDS
    assert [(f["key"], f["label"], f["blocking"]) for f in detail["flags"]] == [("account_deleted", "This account was deleted. Link another account or ignore it.", True)]
    # One by one: refused with a clear 422, and the row stays waiting.
    one = await api.post(url(event, f"/{gone.id}/approve"), json={}, headers=token)
    assert one.status_code == 422 and "was deleted" in one.text
    # The counts treat it as flagged, not eligible; the other fresh account is still fine.
    queue = (await api.get(url(event, "/review?state=pending"), headers=token)).json()
    assert (group(queue, "new_to_beacon")["pending"], group(queue, "new_to_beacon")["eligible"]) == (6, 1) and queue["pending"] == 10
    # Bulk: the stale count (2, as before) answers 409; with the fresh one the deleted row is skipped with a reason.
    assert (await api.post(url(event, "/review/approve-group"), json={"group": "new_to_beacon", "expected_count": 2}, headers=token)).status_code == 409
    done = (await api.post(url(event, "/review/approve-group"), json={"group": "new_to_beacon", "expected_count": 1}, headers=token)).json()
    assert done["approved"] == 1 and {s["row"]: s["reason"] for s in done["skipped"]}[str(row_id)] == "the account was deleted"
    await db_session.commit()
    db_session.expire_all()
    assert (await db_session.get(EventAccountRecord, row_id)).review_state == "pending"
