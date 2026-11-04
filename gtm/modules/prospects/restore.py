"""Restore: an admin takes back a prospect's rejection (Rakesh, 3 Nov verdict: the CRM had no prospect undo).

The person goes back to "Waiting for review" with nothing of the rejection left (its reason, its suppression), and
whoever decides them is worked out by spec 51's rule (prospects/deciders.py) as for anyone waiting. A note on their
timeline says who restored them, what the rejection said, and why, so the rejection isn't lost.

A person rejected because their account is Not a fit isn't restored one by one: undoing Not a fit brings them back.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import icp_verdict, not_a_fit
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects.deciders import WAITING
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden

_NOTE = text("INSERT INTO activities (id, type, source, contact_id, content, created_by_id, metadata, created_at) VALUES (:id, 'note', 'prospect_review', :contact, :content, :by, CAST(:metadata AS jsonb), :at)")


class RestoreSkip(BaseModel):
    id: uuid.UUID
    name: str | None
    reason: str


class Restored(BaseModel):
    restored: int
    skipped: list[RestoreSkip] = []
    # Restored, but their account still waits for its ICP verdict, so they show in no queue until it has one.
    waiting_on_verdict: list[str] = []


def may_restore(actor: Actor) -> bool:
    return not actor.impersonated_by and actor.is_admin


async def why_not(session: AsyncSession, contact: ProspectRecord | None) -> str | None:
    """Why this person can't be restored, or None when they can."""
    if contact is None:
        return "They don't exist or were deleted."
    if contact.prospect_status != "rejected":
        return "Already waiting for review." if contact.prospect_status == WAITING else f"They aren't rejected ({contact.prospect_status or 'no status'})."
    if contact.do_not_contact:
        return "They asked not to be contacted, so they stay out."
    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    if account is not None and account.account_status == not_a_fit.STATUS:
        return "Their account is Not a fit. Undo that to bring its people back."
    return None


async def restore_one(session: AsyncSession, contact: ProspectRecord, by: uuid.UUID, now: datetime, note: str | None = None) -> None:
    """Back to waiting for review. The caller has checked ``why_not``."""
    was = contact.rejected_reason
    contact.prospect_status, contact.rejected_reason, contact.prospect_suppressed_until, contact.updated_at = WAITING, None, None, now
    said = " ".join((note or "").split())
    content = "Restored to Waiting for review by an admin." + (f" Was rejected: {was}." if was else "") + (f" Why: {said}" if said else "")
    await session.execute(_NOTE, {"id": uuid.uuid4(), "contact": contact.id, "content": content[:2000], "by": by, "metadata": json.dumps({"event": "prospect_restored", "rejected_reason": was, "note": said or None}), "at": now})


async def restore(session: AsyncSession, actor: Actor, ids: list[uuid.UUID], now: datetime, note: str | None = None) -> Restored:
    """Restore each person who can be; anyone who can't is named with why, not an error."""
    if not may_restore(actor):
        raise Forbidden("Restoring a rejected prospect is for admins.")
    await bind_actor(session, actor.user_id)
    result = Restored(restored=0)
    for prospect_id in dict.fromkeys(ids):
        contact = await session.get(ProspectRecord, prospect_id, with_for_update=True)
        reason = await why_not(session, contact)
        if reason:
            result.skipped.append(RestoreSkip(id=prospect_id, name=contact.name if contact else None, reason=reason))
            continue
        await restore_one(session, contact, actor.user_id, now, note)
        result.restored += 1
        if await icp_verdict.is_gated(session, contact.company_id):
            result.waiting_on_verdict.append(contact.name)
    await session.commit()
    return result
