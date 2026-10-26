"""Browser push delivery off the request path.

create_notification used to send pushes inline — up to 5 s per registered
device, one after another — inside whatever request or webhook raised the
notification. It now queues this task instead; the bell row is already saved,
so a slow or failed push never holds up (or fails) the caller.

The "ring my mobile" and "send test notification" endpoints still send
inline: there the push *is* the request, and the UI shows the delivery counts.
"""
from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


async def _send(user_id: str, payload: dict[str, Any]) -> dict[str, int]:
    from app.database import task_session
    from app.services.push import send_to_user

    async with task_session() as session:
        return await send_to_user(session, UUID(user_id), payload)


@celery_app.task(
    name="app.tasks.push.send_push_notification",
    ignore_result=True,
    # A push is only useful while the alert is fresh; never retry for long.
    soft_time_limit=60,
    time_limit=90,
)
def send_push_notification(user_id: str, payload: dict[str, Any]) -> dict[str, int]:
    return _run_async_task(_send(user_id, payload))


def queue_push(user_id: UUID, payload: dict[str, Any]) -> None:
    """Best-effort enqueue — the in-app notification is the source of truth.

    retry=False: if the broker is unreachable, give up at once rather than
    hold the caller through Celery's publish retries for a push.
    """
    try:
        send_push_notification.apply_async((str(user_id), payload), retry=False)
    except Exception:
        logger.exception("Could not queue push for user %s", user_id)
