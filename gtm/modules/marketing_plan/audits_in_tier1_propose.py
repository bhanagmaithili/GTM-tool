"""tier1_propose: the hunt list (Tier 1 accounts) and the candidate pool, so the agent proposes from what we hold. ``hunt_list`` [{account, domain, tier, owner, signals}], ``candidates`` (accounts not on the list, not excluded, not customers; at most CAP).

The callback text asks for ``proposals`` [{action: keep|replace|add, account, domain, reason, replaces, evidence_url}] (what ``marketing_abm.proposals.take_in`` reads). An empty hunt list still runs: the agent proposes from scratch, from the candidates.
Read-only: nothing is written or sent from here.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from gtm.modules.accounts.models import AccountRecord

CAP = 100
CALLBACK = "Answer with {proposals:[{action: keep|replace|add, account, domain, reason, replaces (the Tier 1 account it takes the place of, for replace), evidence_url}], summary}. Propose from hunt_list and candidates only; give a plain reason for each."


def _signals(account: AccountRecord) -> list[str]:
    raw = account.intent_signals
    if isinstance(raw, dict):
        return [str(k)[:60] for k in list(raw)[:5]]
    return [str(x)[:60] for x in raw[:5]] if isinstance(raw, list) else []


def _row(account: AccountRecord, tier: str) -> dict[str, Any]:
    return {"account": account.name, "domain": account.domain, "tier": tier, "owner": account.assigned_rep, "signals": _signals(account)}


async def inputs(session: AsyncSession, subject: dict | None, event: dict | None) -> tuple[dict[str, Any], str | None]:
    live = AccountRecord.deleted_at.is_(None)
    hunt = list(await session.scalars(select(AccountRecord).options(undefer(AccountRecord.intent_signals)).where(live, AccountRecord.abm_tier == "tier_1").order_by(AccountRecord.name).limit(CAP)))
    # An empty hunt list is NOT a reason to skip: a person pressed "run proposals" and the agent proposes the first list from the candidates (it is asked to PROPOSE, not to check).
    pool = select(AccountRecord).options(undefer(AccountRecord.intent_signals)).where(live, AccountRecord.abm_tier.is_(None), AccountRecord.abm_excluded_reason.is_(None), AccountRecord.account_status.is_distinct_from("customer")).order_by(AccountRecord.icp_verdict_tier.nulls_last(), AccountRecord.name).limit(CAP)
    return {"hunt_list": [_row(a, "tier_1") for a in hunt], "candidates": [_row(a, "candidate") for a in await session.scalars(pool)], "callback": CALLBACK}, None
