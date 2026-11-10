"""Which deal a new meeting belongs to, when its account has more than one open (one deal per account, Rakesh 10 Nov).

The account's open deals are told apart by thread: every unlabelled deal is the account's own deal, and each distinct separate label is a
thread of its own. With one thread, the meeting goes to the most recently worked of its deals (a duplicate left behind is not a thread).
With several, the invite decides: a label or deal name in the title, or the invitees against each deal's people, and only a clear winner
counts. If it still isn't clear, the Sales owner is asked which deal it is for, and the meeting waits for the answer instead of landing
on a guess.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import tell
from gtm.modules.dealcycle.vocabulary import BELL_NUDGE
from gtm.modules.deals.models import DealRecord
from gtm.platform.identity import UserRecord

_activities = table("activities", column("deal_id", UUID), column("created_at", DateTime))
_links = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID))
_people = table("contacts", column("id", UUID), column("email", String))
_FILLER = {"beacon", "deal", "the", "and", "with", "meeting", "call", "intro", "demo", "x"}


def thread_of(deal: DealRecord) -> str:
    return (deal.separate_label or "").strip().lower()


def _words(text: str | None) -> set[str]:
    return {word for word in re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split() if len(word) > 2 and word not in _FILLER}


async def last_worked(session: AsyncSession, deals: list[DealRecord]) -> dict[uuid.UUID, datetime]:
    """When each deal was last touched: its newest activity (an edit to the deal itself says less), or the deal when nobody has logged any."""
    rows = (await session.execute(select(_activities.c.deal_id, func.max(_activities.c.created_at)).where(_activities.c.deal_id.in_([deal.id for deal in deals])).group_by(_activities.c.deal_id))).all()
    seen = {deal_id: at for deal_id, at in rows}
    return {deal.id: seen.get(deal.id) or deal.updated_at or deal.created_at or datetime.min for deal in deals}


async def _by_context(session: AsyncSession, row: Any, account_name: str, deals: list[DealRecord]) -> DealRecord | None:
    """The one deal the invite points to: the title names its label or name, or most of the invitees are its people. A tie is no answer."""
    title = _words(row.title) - _words(account_name)
    invited = {str(person.get("email") or "").strip().lower() for person in (row.attendees if isinstance(row.attendees, list) else []) if isinstance(person, dict)} - {""}
    known: dict[uuid.UUID, set[str]] = {}
    if invited:
        for deal_id, email in (await session.execute(select(_links.c.deal_id, func.lower(_people.c.email)).join(_people, _people.c.id == _links.c.contact_id).where(_links.c.deal_id.in_([deal.id for deal in deals])))).all():
            known.setdefault(deal_id, set()).add(email or "")
    scored = []
    for deal in deals:
        named = len(title & (_words(deal.separate_label) | (_words(deal.name) - _words(account_name))))
        people = len(invited & known.get(deal.id, set()))
        scored.append((named * 2 + people, deal))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return scored[0][1] if scored[0][0] > 0 and (len(scored) == 1 or scored[0][0] > scored[1][0]) else None


async def choose(session: AsyncSession, row: Any, account: Any, deals: list[DealRecord], now: datetime) -> DealRecord | None:
    """The open deal this meeting goes on, or None after asking the Sales owner which (once per meeting)."""
    if len({thread_of(deal) for deal in deals}) == 1:
        worked = await last_worked(session, deals)
        return max(deals, key=lambda deal: worked[deal.id])
    found = await _by_context(session, row, account.name, deals)
    if found is not None:
        return found
    owner_id = account.assigned_to_id or deals[0].assigned_to_id
    if owner_id is not None and await session.get(UserRecord, owner_id) is not None:
        names = "; ".join(f"{deal.name}{f' ({deal.separate_label})' if deal.separate_label else ''}" for deal in deals)
        await tell.nudge(session, owner_id, BELL_NUDGE, f"Which deal is this meeting for? {account.name}", f"\"{row.title}\" could belong to any of these open deals: {names}. Link it to the right one on the meeting's page.", None, now, dedupe=f"which-deal:{row.id}", path=f"/meetings/{row.id}")
    return None
