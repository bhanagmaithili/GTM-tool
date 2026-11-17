"""Celery task: the hourly check of pieces staged in a tool (a Brevo draft, a Gmail draft): was it sent, is the post still up. Read-only toward the tool.

Every publish slot is OFF until an admin turns it on; with all of them off the first query ends it. It never posts, sends or creates anything.
"""
from __future__ import annotations

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task


@celery_app.task(name="app.tasks.tool_publish.check_tool_publish_status", bind=True, soft_time_limit=240, time_limit=300)
def check_tool_publish_status(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.content import tool_publish_flow

    async with task_session() as session:
        counts = await tool_publish_flow.check_all(session)
        await session.commit()
        return counts
