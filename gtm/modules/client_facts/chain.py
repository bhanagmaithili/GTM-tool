"""Approved facts: an optional chain of approval steps, set by an admin in the same Approval settings the content kinds use (X-6, D38-5).

Two chain kinds: "fact_new" for a fact that was never approved, "fact_edit" for one that was approved before and changed. A kind with no steps behaves as before: one approver. The chain starts the first
time someone tries to approve the draft (so imported drafts are covered), each step is a person or a role (resolved by the same function content pieces use), and an optional step with nobody behind it is skipped.
The same rules still apply at every step: the figure, the source, a live end date, and not its author (an admin may). Nothing here sends anything.
"""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.client_facts.models import ClientFactEventRecord as Event
from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

NEW, EDIT = "fact_new", "fact_edit"


async def prepare(session: AsyncSession, fact: Fact) -> None:
    """Start the chain for this draft if its kind has steps and it has none yet: the current step's person becomes the fact's approver."""
    if fact.chain or fact.status != "draft":
        return
    from gtm.modules.content import chains, roles  # here, not at the top: content's links import the facts service

    was_approved = (await session.scalar(select(func.count()).select_from(Event).where(Event.fact_id == fact.id, Event.kind == "approved"))) or 0
    steps = (await chains.stored(session)).get(EDIT if was_approved else NEW) or []
    held, chain = await chains.holders(session), []
    for s in steps:
        who = uuid.UUID(s["approver_id"]) if s.get("approver_id") else await roles.resolve(session, s["role"], account_id=fact.account_id, author_id=fact.created_by_id, holders=held)
        if who is None:
            if s.get("optional"):
                continue
            raise Unprocessable(_missing(s["role"], fact))
        chain.append({"label": s["label"], "approver_id": str(who), "role": s.get("role")})
    if chain:
        fact.chain, fact.chain_step, fact.approver_id = chain, 0, uuid.UUID(chain[0]["approver_id"])


def _missing(role: str, fact: Fact) -> str:
    from gtm.modules.content import roles

    if role == "account_owner":
        return "This step goes to the account owner, but this fact is not about an account that has one. Ask an admin to make that step optional or set an owner."
    return f"This step needs {roles.WORDS.get(role, role)}, and nobody is named for that role yet. Ask an admin to set it in Approval settings."


def advance(session: AsyncSession, actor: Actor, fact: Fact) -> bool:
    """Approve the current step. True when it was the last one (the fact is approved); False when it moved on to the next person and the fact stays a draft."""
    chain = fact.chain or []
    if chain and fact.chain_step < len(chain) - 1:
        session.add(Event(fact_id=fact.id, kind="step_approved", by_id=actor.user_id, body=chain[fact.chain_step]["label"], created_at=utc_now_naive()))
        fact.chain_step += 1
        fact.approver_id = uuid.UUID(chain[fact.chain_step]["approver_id"])
        fact.updated_at = utc_now_naive()
        return False
    if chain:
        fact.approver_id = None  # the last step's person was only the approver for that step: a later reopen starts its own chain
    fact.chain, fact.chain_step = None, 0
    return True


def reset(fact: Fact) -> None:
    """The fact changed (an approved one went back to draft, or a draft changed mid-chain): earlier approvals no longer count and its next approval starts the chain from the top."""
    if fact.chain:
        fact.approver_id = None  # it came from the chain: prepare() names the first step's person again
    fact.chain, fact.chain_step = None, 0


def step_text(fact: Fact) -> str | None:
    if not fact.chain or fact.status != "draft":
        return None
    return f"Step {fact.chain_step + 1} of {len(fact.chain)}: {fact.chain[fact.chain_step]['label']}"
