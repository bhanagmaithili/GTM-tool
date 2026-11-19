"""
Centralized notification creation.

Detection code (webhooks, classifiers, schedulers) calls
`create_notification(...)` rather than INSERTing directly. This gives one
place to enforce idempotency (`dedup_key`) and to fan out to additional
delivery channels (browser push today, email / Slack later) without
touching every call site.

A Notification is *not* a Task. Tasks are durable work the rep owes;
Notifications are signals the system noticed that decay once
acknowledged. Surface a Notification when the rep needs to react in the
moment; create a Task when something needs to live on a backlog.
"""
from __future__ import annotations

import logging
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification

logger = logging.getLogger(__name__)


async def create_notification(
    session: AsyncSession,
    *,
    user_id: UUID,
    type: str,
    title: str,
    body: Optional[str] = None,
    action_payload: Optional[dict[str, Any]] = None,
    dedup_key: Optional[str] = None,
    push: bool = True,
    commit: bool = True,
    workspace: Optional[str] = None,
) -> Notification:
    """Create (or return existing) notification, then optionally queue a push.

    - When `dedup_key` is provided and a row already exists for
      (user_id, dedup_key), return that row unchanged. This makes the
      function safe to call from re-delivered webhooks.
    - `commit=False` only flushes, so the notification commits (or rolls
      back) with the caller's own work. Callers in the middle of a
      transaction should pass it; committing here used to commit their
      half-done work too. The default stays True because several callers
      (the reminder jobs, the records-added alerts) rely on it and never
      commit themselves.
    - `workspace`: Sales or Partnerships when the writer knows which bell it belongs in; else the workspace it is made in.
    - `push=True` (default) queues a browser push (app.tasks.push) so reps on
      a closed tab still see the alert, without the caller waiting on the
      push services. Push failures are logged and swallowed — the in-app
      notification row is the source of truth.
    """
    if dedup_key:
        existing = await _find_by_dedup_key(session, user_id, dedup_key)
        if existing:
            return existing

    notification = Notification(
        user_id=user_id,
        type=type,
        title=title,
        body=body,
        action_payload=action_payload,
        dedup_key=dedup_key,
        workspace=workspace,  # None: the workspace it is made in
    )
    try:
        # Savepoint: two deliveries of the same event can both pass the check
        # above; the (user_id, dedup_key) unique constraint stops the second
        # here without aborting the caller's transaction.
        async with session.begin_nested():
            session.add(notification)
            await session.flush()
    except IntegrityError:
        existing = await _find_by_dedup_key(session, user_id, dedup_key) if dedup_key else None
        if existing:
            return existing
        raise
    if commit:
        await session.commit()
        await session.refresh(notification)

    if push:
        from app.tasks.push import queue_push

        queue_push(
            user_id,
            {
                "title": title,
                "body": body or "",
                "data": {
                    "type": type,
                    "notification_id": str(notification.id),
                },
            },
        )

    return notification


async def _find_by_dedup_key(session: AsyncSession, user_id: UUID, dedup_key: str) -> Optional[Notification]:
    return (await session.execute(
        select(Notification).where(
            Notification.user_id == user_id,
            Notification.dedup_key == dedup_key,
        )
    )).scalars().first()


async def notify_records_added(
    session: AsyncSession,
    *,
    kind: str,
    count: int,
    actor_name: Optional[str] = None,
    owner_user_id: Optional[UUID] = None,
    detail: Optional[str] = None,
    dedup_key: Optional[str] = None,
) -> int:
    """Send an informational 'records added' alert to the assigned owner only.

    `kind` is "prospects" or "accounts". This used to also fan out to every
    admin, which meant every rep's upload pinged all admins — their bells filled
    with other people's actions. Now only the owner of the new records is
    notified (the actor already knows they performed the action). When
    `dedup_key` is given it's namespaced per-recipient so a re-run is idempotent.
    Returns the number of bell rows created.
    """
    if count <= 0 or not owner_user_id:
        return 0

    recipient_ids: set[UUID] = {owner_user_id}

    who = actor_name or "Someone"
    title = f"{count} {kind} added"
    body = detail or f"{who} added {count} {kind}."
    created = 0
    for rid in recipient_ids:
        await create_notification(
            session,
            user_id=rid,
            type="records_added",
            title=title,
            body=body,
            action_payload={"kind": kind, "count": count, "actor": who, "detail": detail, **({"url": f"/{kind}"} if kind in ("prospects", "accounts") else {})},
            dedup_key=f"{dedup_key}:{rid}" if dedup_key else None,
            push=False,  # informational — don't push-spam; the bell is enough
        )
        created += 1
    return created
