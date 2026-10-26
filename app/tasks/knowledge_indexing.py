"""Celery task: index one connection's selected Drive folder into Qdrant.

Indexing used to run inside the POST /knowledge/reindex request, downloading
every file whole into the API pod's memory (videos included) — an OOM risk for
the 1 GiB API pods, and a request that could run for many minutes. The API now
only enqueues this task and returns; the Settings panel polls
/knowledge/status, which reports ``indexing`` while a run holds the lock and
the last run's report afterwards.

Imports stay light at module level: the worker imports this module at start
(see the note in app/tasks/zippy_documents.py), and the indexer pulls in the
embeddings/Qdrant/Drive clients only when a run actually happens.
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from app.celery_app import celery_app
from app.config import settings
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)

INDEX_TIME_LIMIT = 3300
INDEX_LOCK_TTL = INDEX_TIME_LIMIT + 100
LAST_REPORT_TTL_SECONDS = 7 * 86400


def index_lock_name(connection_id: str) -> str:
    """single_run_lock name for one folder (Redis key is ``lock:<name>``)."""
    return f"knowledge_index:{connection_id}"


def last_report_key(connection_id: str) -> str:
    return f"knowledge_index:last_report:{connection_id}"


def _redis():
    import redis

    # Short timeouts: /knowledge/status reads these on every Settings and
    # Zippy-panel render, and must answer (as "not indexing") if Redis is down.
    return redis.Redis.from_url(
        settings.REDIS_URL, decode_responses=True, socket_connect_timeout=2, socket_timeout=2
    )


def is_indexing(connection_id: str, client=None) -> bool:
    """True while a run for this folder holds its lock (best-effort)."""
    import redis

    try:
        return bool((client or _redis()).exists(f"lock:{index_lock_name(connection_id)}"))
    except redis.RedisError:
        return False


def load_last_report(connection_id: str, client=None) -> Optional[dict]:
    """The last finished run's report, if Redis still has it (best-effort)."""
    import redis

    try:
        raw = (client or _redis()).get(last_report_key(connection_id))
    except redis.RedisError:
        return None
    if not raw:
        return None
    try:
        report = json.loads(raw)
    except ValueError:
        return None
    return report if isinstance(report, dict) else None


def _store_report(connection_id: str, report: dict) -> None:
    import redis

    try:
        _redis().set(last_report_key(connection_id), json.dumps(report), ex=LAST_REPORT_TTL_SECONDS)
    except redis.RedisError:
        logger.warning("Could not store knowledge index report for %s", connection_id)


@celery_app.task(
    name="app.tasks.knowledge_indexing.index_drive_folder",
    time_limit=INDEX_TIME_LIMIT,
    soft_time_limit=INDEX_TIME_LIMIT - 120,
)
def index_drive_folder(connection_id: str, force: bool = False) -> dict:
    """Index (or reindex) the Drive folder selected on ``connection_id``."""
    from app.core.locks import single_run_lock

    # Two runs on one folder would race the tracker rows (and double the
    # embedding spend); a Settings visit that re-triggers indexing while a
    # run is in flight is simply skipped.
    with single_run_lock(index_lock_name(connection_id), INDEX_LOCK_TTL) as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "indexing already running for this folder"}
        report = _run_async_task(_index(connection_id, force))
        _store_report(connection_id, report)
        return report


async def _index(connection_id: str, force: bool) -> dict:
    from app.database import task_session
    from app.models.user_email_connection import UserEmailConnection
    from app.services.knowledge_indexer import index_connection

    async with task_session() as session:
        connection = await session.get(UserEmailConnection, connection_id)
        if connection is None or not connection.is_active:
            return {"status": "skipped", "reason": "connection not found or inactive"}
        report = await index_connection(
            session,
            connection,
            client_id=settings.gmail_client_id,
            client_secret=settings.gmail_client_secret,
            force=force,
        )
        return {"status": "completed", **report.as_dict()}
