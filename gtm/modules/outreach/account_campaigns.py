"""Campaigns at several accounts in one go, from the Accounts list: pause them all."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import pauses
from gtm.modules.outreach.schemas import PauseBody
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound


class PauseAccountsBody(PauseBody):
    """Pause every running campaign at several accounts at once, with one reason and comment."""

    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class AccountsCampaignsResult(BaseModel):
    """What a bulk action did across the picked accounts. ``skipped`` are the ones the rep may not change, or a step already sending."""

    done: int
    skipped: int
    accounts: int


async def _accounts(session: AsyncSession, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    found = list((await session.scalars(select(AccountRecord.id).where(AccountRecord.id.in_(list(dict.fromkeys(ids))), AccountRecord.deleted_at.is_(None)))).all())
    if not found:
        raise NotFound("Those accounts aren't in the CRM.")
    return found


async def pause_accounts(session: AsyncSession, actor: Actor, body: PauseAccountsBody, now: datetime) -> AccountsCampaignsResult:
    accounts = await _accounts(session, body.ids)
    done = skipped = 0
    for company_id in accounts:
        result = await pauses.pause_at(session, actor, company_id, body, now)
        done, skipped = done + result.paused, skipped + result.skipped
    await session.commit()
    return AccountsCampaignsResult(done=done, skipped=skipped, accounts=len(accounts))

