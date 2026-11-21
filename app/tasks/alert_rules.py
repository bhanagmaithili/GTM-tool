"""
Celery task: run the alert rules the Head of Sales switched on, and deliver what's due.

Hourly. The rules live in the rebuilt app (gtm.modules.alerts, Settings → Alerts); this job turns each
alert into an in-app notification and a phone push through the same service every other alert uses,
once per person and alert (its dedup key), and creates the review task a rule asks for alongside it.
Every rule starts switched off, so this does nothing until someone turns one on.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from app.celery_app import celery_app
from app.config import settings
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.alert_rules.run_alert_rules", bind=True, soft_time_limit=600, time_limit=900)
def run_alert_rules(self) -> dict:
    return _run_async_task(_deliver())


async def _deliver() -> dict:
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker
    from sqlmodel import select

    from app.models.notification import Notification
    from app.models.task import Task
    from app.services.notifications import create_notification
    from gtm.modules.alerts.catalog import BY_KEY
    from gtm.modules.alerts.engine import due_alerts

    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    SessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    sent = tasks = 0
    try:
        async with SessionLocal() as session:
            alerts = await due_alerts(session)
            for alert in alerts:
                seen = await session.execute(
                    select(Notification.id).where(Notification.user_id == alert.user_id, Notification.dedup_key == alert.dedup_key).limit(1)
                )
                if seen.first():
                    continue
                await create_notification(
                    session, user_id=alert.user_id, type=alert.kind, title=alert.title, body=alert.body,
                    action_payload=alert.payload or None, dedup_key=alert.dedup_key, commit=False,
                    push=BY_KEY[alert.kind].push if alert.kind in BY_KEY else True,  # a rule marked push=False stays in the bell
                )
                sent += 1
                if alert.task:
                    now = datetime.utcnow()
                    session.add(Task(
                        entity_type=alert.task.entity_type, entity_id=alert.task.entity_id, task_type="manual", title=alert.task.title,
                        description=alert.task.description, status="open", priority="high", source="alert_rule",
                        assigned_to_id=alert.user_id, due_at=now + timedelta(days=alert.task.due_in_days),
                    ))
                    tasks += 1
            told, closed = await _approvals_on_the_bell(session)
            await session.commit()
        logger.info("alert_rules: %d due, %d sent, %d tasks, %d approvals told, %d closed", len(alerts), sent, tasks, told, closed)
        return {"due": len(alerts), "sent": sent, "tasks": tasks, "approvals_told": told, "approvals_closed": closed}
    finally:
        await engine.dispose()


async def _approvals_on_the_bell(session) -> tuple[int, int]:  # noqa: ANN001
    """Every event approval waiting on someone is on that person's bell (in-app only: no push, no email), whether or not the "An event approval is waiting" rule is on.

    Once per approval, step and round. One that has since been answered, withdrawn or moved on is closed (only the rows made here, marked in their payload).
    """
    from datetime import UTC
    from datetime import datetime as _dt

    from sqlalchemy import select as _select
    from sqlalchemy import update as _update

    from app.services.notifications import create_notification
    from gtm.modules.events import approval_mine
    from gtm.modules.inbox.service import NOTIFICATIONS as N
    from gtm.platform import workspace

    told = 0
    wanted = await approval_mine.to_tell(session)
    for user, w, key, space in wanted:
        row = w.approval
        known = [key] + ([approval_mine.OLD_RULE_KEY.format(id=row.id, step=row.step)] if space != approval_mine.MARKETING else [])
        if (await session.execute(_select(N.c.id).where(N.c.user_id == user, N.c.dedup_key.in_(known)).limit(1))).first():
            continue
        what = f"{row.kind} approval" + (f" for {row.description}" if row.description else "")
        await create_notification(session, user_id=user, type="approval_waiting", title=f"Approval waiting: {w.event_name}", body=f"A {what} is waiting for your answer.",
                                  action_payload={"url": f"/approvals/{row.id}", "approval_id": str(row.id), approval_mine.MARK: True}, dedup_key=key, commit=False, push=False,
                                  workspace=space if space in workspace.WORKSPACES else approval_mine.MARKETING)
        told += 1
    live = {(u, k) for u, _, k, _ in wanted}
    open_rows = (await session.execute(_select(N.c.id, N.c.user_id, N.c.dedup_key).where(N.c.type == "approval_waiting", N.c.accepted_at.is_(None), N.c.dismissed_at.is_(None),
                                                                                       N.c.action_payload["pending_approval"].astext == "true"))).all()  # fmt: skip
    gone = [i for i, user, key in open_rows if (user, key) not in live]
    if gone:
        await session.execute(_update(N).where(N.c.id.in_(gone)).values(accepted_at=_dt.now(UTC).replace(tzinfo=None)))
    return told, len(gone)
