"""How a deal cycle draft reads, by the one check on everything that goes out, and where it goes from. These always go from the deal's person's own mailbox, never an outreach inbox."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle.models import DealDraftRecord
from gtm.modules.outreach import own_mailbox
from gtm.modules.outreach.message_check import Checked, check
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.identity import UserRecord

# Written with numbered questions and lettered options. The writer often drops the bold its template asks for, so the check holds the shape.
BOLD_ANSWERS = ("deal.intro_email",)


async def first_names(session: AsyncSession, addresses: set[str]) -> dict[str, str | None]:
    """Who's at these addresses. Two people sharing one is no one to greet by name."""
    if not addresses:
        return {}
    rows = (await session.execute(select(func.lower(ProspectRecord.email), ProspectRecord.first_name).where(func.lower(ProspectRecord.email).in_(addresses)))).all()
    found: dict[str, str | None] = {}
    for address, first in rows:
        found[address] = None if address in found and found[address] != first else first
    return found


def greeted(to: list[str] | None, names: dict[str, str | None]) -> str | None:
    """A greeting by name only when it's to one person."""
    return names.get(to[0].strip().lower()) if to and len(to) == 1 else None


def check_body(body: str | None, first_name: str | None, sender_name: str | None, prompt_key: str | None = None, *, signed: bool = False, edited: bool = False) -> Checked:
    return check(body, first_name=first_name, sender_name=sender_name, signed=signed, bold_answers=prompt_key in BOLD_ANSWERS, edited=edited)


async def check_draft(session: AsyncSession, row: DealDraftRecord) -> Checked:
    names = await first_names(session, {row.to_emails[0].strip().lower()} if row.to_emails and len(row.to_emails) == 1 else set())
    signs = await own_mailbox.main_signatures(session, [row.sender_id])
    return check_body(row.body, greeted(row.to_emails, names), await sender_name(session, row.sender_id), row.prompt_key, signed=row.sender_id in signs, edited=row.edited)


async def sender_name(session: AsyncSession, sender_id: uuid.UUID | None) -> str | None:
    return await session.scalar(select(UserRecord.name).where(UserRecord.id == sender_id)) if sender_id else None
