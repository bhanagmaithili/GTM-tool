"""Propose Tier 1 changes (C25-1). A Studio run (audit key ``tier1_propose``) answers {proposals:[{account, domain?, action: keep|replace|add, reason, evidence_url?, replaces?}]}.

Rows are kept as suggestions only. An admin or the marketing head approves or declines each one; only an approval changes a tier, through the ordinary ``set_tier`` (so the
tier log keeps who and why). While fewer than FIRST_LIST accounts are Tier 1, only an admin who holds the approver permission approves (Rakesh reviews the first forty). Who may approve is the ``tier1_approve`` permission: the CEO by role, anyone else only by a grant by name. A declined suggestion stays quiet
unless its reason changes. Nothing is sent and no outside tool is called.
"""
from __future__ import annotations

import hashlib
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.marketing_abm import service
from gtm.modules.marketing_abm.proposal_models import ProposalRowRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

KEY = "tier1_propose"
FIRST_LIST = 40
ACTIONS = ("keep", "replace", "add")


def _hash(text: str) -> str:
    return hashlib.sha1(text.strip().encode()).hexdigest()


async def _find(session: AsyncSession, name: str | None, domain: str | None) -> AccountRecord | None:
    """The account a suggestion names: by domain first, else by exact name; None when there is no single match."""
    if domain:
        d = domain.strip().lower().removeprefix("www.")
        found = (await session.scalars(select(AccountRecord).where(AccountRecord.deleted_at.is_(None), func.lower(AccountRecord.domain) == d))).all()
        if len(found) == 1:
            return found[0]
    if name:
        found = (await session.scalars(select(AccountRecord).where(AccountRecord.deleted_at.is_(None), func.lower(AccountRecord.name) == name.strip().lower()))).all()
        if len(found) == 1:
            return found[0]
    return None


async def take_in(session: AsyncSession, run_id: uuid.UUID, out: dict[str, Any]) -> tuple[int, int]:
    """Keep what a run suggested. Returns (new, skipped). A row for the same account and action that is already pending, or that was declined with the same reason, is skipped."""
    rows = out.get("proposals") if isinstance(out.get("proposals"), list) else out.get("findings") if isinstance(out.get("findings"), list) else []
    new = skipped = 0
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        action = str(raw.get("action") or "").strip().lower()
        name = str(raw.get("account") or raw.get("title") or "").strip()
        reason = str(raw.get("reason") or raw.get("detail") or "").strip()
        if action not in ACTIONS or not name or not reason:
            skipped += 1
            continue
        account = await _find(session, name, raw.get("domain"))
        replaces = await _find(session, str(raw.get("replaces") or "") or None, raw.get("replaces_domain")) if action == "replace" else None
        same = select(ProposalRowRecord).where(ProposalRowRecord.action == action, ProposalRowRecord.account_name == name[:300])
        if account is not None:
            same = select(ProposalRowRecord).where(ProposalRowRecord.action == action, ProposalRowRecord.company_id == account.id)
        for old in await session.scalars(same):
            if old.status == "pending" or (old.status == "declined" and old.reason_hash == _hash(reason)):
                break
        else:
            session.add(ProposalRowRecord(run_id=run_id, action=action, company_id=account.id if account else None, account_name=(account.name if account else name)[:300], domain=(str(raw.get("domain") or "").strip() or None),
                                          replaces_id=replaces.id if replaces else None, reason=reason, evidence_url=(str(raw.get("evidence_url") or "").strip() or None)))  # fmt: skip
            new += 1
            continue
        skipped += 1
    return new, skipped


async def tier1_count(session: AsyncSession) -> int:
    return int(await session.scalar(select(func.count()).select_from(AccountRecord).where(AccountRecord.abm_tier == "tier_1", AccountRecord.deleted_at.is_(None))) or 0)


async def _row(session: AsyncSession, row_id: uuid.UUID) -> ProposalRowRecord:
    row = await session.scalar(select(ProposalRowRecord).where(ProposalRowRecord.id == row_id).with_for_update())
    if row is None:
        raise NotFound("That suggestion doesn't exist.")
    if row.status != "pending":
        raise Conflict("That suggestion has already been decided.")
    return row


CAPABILITY = "tier1_approve"


def holds(actor: Actor) -> bool:
    """The CEO by role; everyone else, admins included, only by a personal grant made by name in Settings."""
    return actor.role == "ceo" or CAPABILITY in actor.capabilities


async def need_approver(session: AsyncSession, actor: Actor) -> None:
    if not holds(actor):
        raise Forbidden("Only people named as Tier 1 approvers in Settings (and the CEO) approve or decline these.")
    if not actor.is_admin and await tier1_count(session) < FIRST_LIST:
        raise Forbidden(f"The first {FIRST_LIST} Tier 1 accounts are approved by an admin.")


async def decide(session: AsyncSession, actor: Actor, row_id: uuid.UUID, approve: bool) -> ProposalRowRecord:
    await need_approver(session, actor)
    row = await _row(session, row_id)
    now = utc_now_naive()
    if approve:
        if row.company_id is None:
            raise Unprocessable("No single account matches this suggestion. Find the account first.")
        why = f"Approved suggestion ({row.action}): {row.reason}"[:2000]
        if row.action == "replace":
            if row.replaces_id is None:
                raise Unprocessable("This replacement does not name which Tier 1 account makes way.")
            await service.apply_tier(session, actor, row.replaces_id, None, f"Replaced by {row.account_name}: {row.reason}"[:2000])
        if row.action in ("add", "replace"):
            await service.apply_tier(session, actor, row.company_id, "tier_1", why)
        row = await _row_again(session, row_id)
        row.status = "approved"
    else:
        row.status, row.reason_hash = "declined", _hash(row.reason)
    row.decided_by_id, row.decided_at = actor.user_id, now
    await session.commit()
    return row


async def _row_again(session: AsyncSession, row_id: uuid.UUID) -> ProposalRowRecord:
    """``set_tier`` commits, which ends the row lock: take the row again before marking it."""
    row = await session.scalar(select(ProposalRowRecord).where(ProposalRowRecord.id == row_id).with_for_update())
    assert row is not None
    return row


async def pending(session: AsyncSession) -> list[ProposalRowRecord]:
    return list(await session.scalars(select(ProposalRowRecord).where(ProposalRowRecord.status == "pending").order_by(ProposalRowRecord.created_at.desc())))
