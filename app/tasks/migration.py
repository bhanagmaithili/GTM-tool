"""
Celery task: the migration's CRM-only jobs (gtm.modules.migration). It does nothing until an admin confirms the database snapshot on
Settings → Migration. Instantly is only read from.
"""
from __future__ import annotations

from datetime import datetime

from app.celery_app import celery_app
from app.clients.instantly import InstantlyClient, InstantlyError
from app.config import settings
from app.tasks._runner import run_async_task as _run_async_task


class _InstantlyHistory:
    def __init__(self, client: InstantlyClient) -> None:
        self.client = client

    async def _page(self, read, *args, **kwargs) -> tuple[list[dict], str | None]:
        from gtm.modules.migration.history import SourceBusy

        try:
            result = await read(*args, **kwargs)
        except InstantlyError as error:
            if error.status_code == 429:
                raise SourceBusy from error
            raise
        return (result.get("items") or [], result.get("next_starting_after")) if isinstance(result, dict) else ([], None)

    async def campaigns(self) -> list[dict]:
        return await self.client.list_campaigns()

    async def leads(self, campaign_id: str, after: str | None) -> tuple[list[dict], str | None]:
        return await self._page(self.client.list_leads, campaign_id=campaign_id, limit=100, starting_after=after)

    async def emails(self, campaign_id: str, after: str | None) -> tuple[list[dict], str | None]:
        return await self._page(self.client.list_emails_page, campaign_id=campaign_id, starting_after=after)


async def _run() -> dict:
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.tasks.deal_cycle import ConnectionTokens
    from gtm.integrations.google_workspace import GoogleWorkspace
    from gtm.modules.migration.runner import tick
    from gtm.modules.sourcing.starts import start_queued

    db = create_async_engine(settings.DATABASE_URL, echo=False)
    sessions = sessionmaker(db, class_=AsyncSession, expire_on_commit=False)
    client = InstantlyClient()

    class Tokens:
        """Its own short session, as a refreshed token has to be saved whatever the job's transaction goes on to do."""

        async def access_token(self, user_id) -> str:
            async with sessions() as session:
                token = await ConnectionTokens(session).access_token(user_id)
                await session.commit()
                return token

    try:
        result = await tick(sessions, None if client.is_mock else _InstantlyHistory(client), datetime.utcnow(), google=GoogleWorkspace(Tokens()))
        # What this tick queued goes now, rather than waiting up to a minute for the sourcing tick.
        async with sessions() as session:
            result["runs_started"] = await start_queued(session)
        return result
    finally:
        await db.dispose()


@celery_app.task(name="app.tasks.migration.run_migration", bind=True, soft_time_limit=1500, time_limit=1560)
def run_migration(self) -> dict:
    return _run_async_task(_run())
