"""What the CRM learned from a rep's edits: their own rules to OK or turn off, a reset, and the one global switch (admins)."""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import rep_learning
from gtm.modules.outreach import settings as outreach_settings_module
from gtm.modules.outreach.models import RepStyleNoteRecord
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound

router = APIRouter(prefix="/outreach/rep-learning", tags=["outreach"])
_n = RepStyleNoteRecord


class LearnedRule(BaseModel):
    id: uuid.UUID
    message_type: str
    text: str
    evidence: int
    status: Literal["proposed", "active", "off"]


class RepLearningView(BaseModel):
    user_id: uuid.UUID
    enabled: bool
    can_switch: bool
    edits_kept: int
    rules: list[LearnedRule]


class RuleAnswer(BaseModel):
    status: Literal["proposed", "active", "off"]


class SwitchChange(BaseModel):
    enabled: bool


def _whose(actor: Actor, user_id: uuid.UUID | None) -> uuid.UUID:
    """Your own, or for an admin, anyone's. Never another rep's to a rep."""
    if user_id is not None and user_id != actor.user_id and not actor.is_admin:
        raise Forbidden("This is someone else's writing.")
    return user_id or actor.user_id


async def _view(session: AsyncSession, actor: Actor, user_id: uuid.UUID) -> RepLearningView:
    rows = (await session.scalars(select(_n).where(_n.kind == rep_learning.RULE, _n.user_id == user_id).order_by(_n.message_type, _n.evidence.desc()))).all()
    return RepLearningView(
        user_id=user_id, enabled=rep_learning.enabled(await outreach_settings_module.state_of(session)), can_switch=actor.is_admin, edits_kept=await rep_learning.counts(session, user_id),
        rules=[LearnedRule(id=row.id, message_type=row.message_type, text=row.text or "", evidence=row.evidence, status=row.status or rep_learning.PROPOSED) for row in rows],  # type: ignore[arg-type]
    )  # fmt: skip


@router.get("", response_model=RepLearningView)
async def get_rep_learning(session: DbSession, actor: CurrentActor, user_id: uuid.UUID | None = None) -> RepLearningView:
    return await _view(session, actor, _whose(actor, user_id))


@router.post("/rules/{rule_id}", response_model=RepLearningView)
async def answer_rule(rule_id: uuid.UUID, body: RuleAnswer, session: DbSession, actor: CurrentActor) -> RepLearningView:
    """OK a proposed rule so the agent is told it, or turn it off. Only the rep's own, or an admin."""
    row = await session.get(_n, rule_id)
    if row is None or row.kind != rep_learning.RULE:
        raise NotFound("That rule has gone.")
    _whose(actor, row.user_id)
    row.status = body.status
    await session.commit()
    return await _view(session, actor, row.user_id)


@router.post("/reset", response_model=RepLearningView)
async def reset_rep_learning(session: DbSession, actor: CurrentActor, user_id: uuid.UUID | None = None) -> RepLearningView:
    """Forget everything learned from one rep's edits: the kept edits and the rules."""
    whose = _whose(actor, user_id)
    await session.execute(delete(_n).where(_n.user_id == whose))
    await session.commit()
    return await _view(session, actor, whose)


@router.put("/switch", response_model=RepLearningView)
async def switch_rep_learning(body: SwitchChange, session: DbSession, actor: CurrentActor) -> RepLearningView:
    """The one global off switch. Off, nobody's rules or examples are sent to the agent, and nothing already learned is lost."""
    if not actor.is_admin:
        raise Forbidden("Only an admin can switch this.")
    await outreach_settings_module.save_state(session, {rep_learning.STATE_KEY: {"enabled": body.enabled}})
    await session.commit()
    return await _view(session, actor, actor.user_id)
