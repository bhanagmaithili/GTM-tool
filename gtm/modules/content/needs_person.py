"""Content pieces: approval steps that stop a piece being sent because a role has nobody behind it (X-6). Read-only; the Control panel's "Needs a person" queue lists them.

One row per (kind, role): "Comparison page approval: the product reviewer". Only roles an admin names a person for (product, client step, named answerer) can be empty for a whole kind, and only a required step
blocks sending, so an optional step is never listed. The admin picks the person in the same Approval settings "Who holds each role" uses; the row goes away at once. Generic: no name or kind is special-cased.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import chains, roles
from gtm.modules.marketing_plan.schemas import PlanUnassigned
from gtm.platform.identity import UserRecord

NAMESPACE = uuid.UUID("5c0a3f0e-6d0e-4a55-9b0d-2f3c5b1a7e11")


def row_id(kind: str, role: str) -> uuid.UUID:
    """The same row id every time, so the queue and the dialog agree on which one it is."""
    return uuid.uuid5(NAMESPACE, f"{kind}:{role}")


async def rows(session: AsyncSession) -> list[PlanUnassigned]:
    held = await chains.holders(session)
    active = set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_([uuid.UUID(v) for v in held.values()]), UserRecord.is_active.is_(True)))).all()) if held else set()
    out, seen = [], set()
    for kind, steps in sorted((await chains.stored(session)).items()):
        for step in steps:
            role = step.get("role")
            if role not in roles.HOLDER_ROLES or step.get("optional") or (role in held and uuid.UUID(held[role]) in active) or (kind, role) in seen:
                continue
            seen.add((kind, role))
            out.append(PlanUnassigned(kind="chain", id=row_id(kind, role), title=f"{kind.replace('_', ' ').capitalize()} approval: {step['label']}", motion_key="content", motion_name="Content approvals", channel=None,
                                      side="approver", role=role, role_label=roles.WORDS[role], due_at=None))  # fmt: skip
    return out
