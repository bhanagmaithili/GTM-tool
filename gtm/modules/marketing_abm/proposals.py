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
from urllib.parse import urlparse

from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

KEY = "tier1_propose"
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
        if account is not None and await not_eligible(session, account, action):  # excluded, a customer, already (or not) Tier 1: not worth anyone's decision
            skipped += 1
            continue
        if replaces is not None and replaces.abm_tier != "tier_1":
            replaces = None
        same = select(ProposalRowRecord).where(ProposalRowRecord.action == action, ProposalRowRecord.account_name == name[:300])
        if account is not None:
            same = select(ProposalRowRecord).where(ProposalRowRecord.action == action, ProposalRowRecord.company_id == account.id)
        for old in await session.scalars(same):
            if old.status == "pending" or (old.status == "declined" and old.reason_hash == _hash(reason)):
                break
        else:
            session.add(ProposalRowRecord(run_id=run_id, action=action, company_id=account.id if account else None, account_name=(account.name if account else name)[:300], domain=(str(raw.get("domain") or "").strip() or None),
                                          replaces_id=replaces.id if replaces else None, reason=reason, evidence_url=web_link(raw.get("evidence_url"))))  # fmt: skip
            new += 1
            continue
        skipped += 1
    return new, skipped


async def _row(session: AsyncSession, row_id: uuid.UUID) -> ProposalRowRecord:
    row = await session.scalar(select(ProposalRowRecord).where(ProposalRowRecord.id == row_id).with_for_update())
    if row is None:
        raise NotFound("That suggestion doesn't exist.")
    if row.status != "pending":
        raise Conflict("That suggestion has already been decided.")
    return row


holds, tier1_count, need_approver, FIRST_LIST = service.holds, service.tier1_count, service.need_approver, service.FIRST_LIST  # one rule, in the service (tests set service.FIRST_LIST)


def web_link(value: object) -> str | None:
    """Only a web link is kept: Studio relays text from web pages, so anything else (javascript:, data:) is dropped."""
    text = str(value or "").strip()
    parts = urlparse(text)
    return text if parts.scheme in ("http", "https") and parts.netloc else None


async def not_eligible(session: AsyncSession, account: AccountRecord, action: str) -> str | None:
    """Why a suggestion cannot stand, or None. An excluded account, a customer and one already (or not) on Tier 1 are not suggested."""
    on = account.abm_tier == "tier_1"
    if action in ("add", "replace") and on:
        return "Already Tier 1."
    if action == "keep" and not on:
        return "Not Tier 1, so there is nothing to keep."
    if action in ("add", "replace"):
        if account.abm_excluded_reason:
            return f"Left out of the hunt list: {account.abm_excluded_reason}"
        from gtm.modules.expansion import service as expansion

        if account.id in await expansion.customers_of(session, {account.id}):
            return "A customer."
    return None


async def _setup_owner(session: AsyncSession, account: AccountRecord) -> uuid.UUID | None:
    """Who gets the Tier 1 setup tasks: the account's owner if they work in Marketing, else the ABM motion's lead, else the person approving (None)."""
    from gtm.modules.intent.reply_tasks import in_marketing
    from gtm.modules.marketing_plan.models import MotionRecord

    if (user := await in_marketing(session, account.assigned_to_id)) is not None:
        return user.id
    motion = await session.scalar(select(MotionRecord).where(MotionRecord.key == "abm"))
    for raw in (motion.lead_user_ids if motion else None) or []:
        try:
            if (user := await in_marketing(session, uuid.UUID(str(raw)))) is not None:
                return user.id
        except ValueError:
            continue
    return None


async def decide(session: AsyncSession, actor: Actor, row_id: uuid.UUID, approve: bool) -> ProposalRowRecord:
    """Decide one suggestion. An approval and every tier change it makes land in ONE transaction: nothing is half-applied, and the row stays locked until it commits."""
    await need_approver(session, actor)
    row = await _row(session, row_id)
    now = utc_now_naive()
    if approve:
        if row.company_id is None:
            raise Unprocessable("No single account matches this suggestion. Find the account first.")
        account = await session.get(AccountRecord, row.company_id)
        if account is None or account.deleted_at is not None:
            raise Unprocessable("That account no longer exists.")
        if why_not := await not_eligible(session, account, row.action):
            raise Unprocessable(f"This suggestion no longer stands: {why_not}")
        why = f"Approved suggestion ({row.action}): {row.reason}"[:2000]
        if row.action == "replace":
            old = await session.get(AccountRecord, row.replaces_id) if row.replaces_id else None
            if old is None or old.abm_tier != "tier_1":
                raise Unprocessable("This replacement does not name a Tier 1 account that makes way.")
            await service.apply_tier(session, actor, old.id, None, f"Replaced by {row.account_name}: {row.reason}"[:2000], commit=False)
        if row.action in ("add", "replace"):
            await service.apply_tier(session, actor, row.company_id, "tier_1", why, commit=False, assignee=await _setup_owner(session, account))
        row.status = "approved"
    else:
        row.status, row.reason_hash = "declined", _hash(row.reason)
    row.decided_by_id, row.decided_at = actor.user_id, now
    await session.commit()
    return row


async def pending(session: AsyncSession) -> list[ProposalRowRecord]:
    return list(await session.scalars(select(ProposalRowRecord).where(ProposalRowRecord.status == "pending").order_by(ProposalRowRecord.created_at.desc())))
