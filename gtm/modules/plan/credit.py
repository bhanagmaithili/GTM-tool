"""How a deal counts toward its AE's quota: first-year ACV when it isn't the deal value, and the CEO's part in it."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals.models import DealRecord
from gtm.modules.plan.rules import in_force
from gtm.modules.plan.schemas import DealCredit
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable


async def save(session: AsyncSession, actor: Actor, deal_id: uuid.UUID, body: DealCredit) -> DealCredit:
    deal = await session.get(DealRecord, deal_id)
    if deal is None or deal.deleted_at is not None:
        raise NotFound("Deal not found.")
    current = float(deal.first_year_acv) if deal.first_year_acv is not None else None
    # A field left out stays as it is: the stage move sends only the first-year ACV.
    acv = body.first_year_acv if "first_year_acv" in body.model_fields_set else current
    founder_role = body.founder_role if "founder_role" in body.model_fields_set else deal.founder_role
    manager = actor.can("manage_plan") and not actor.impersonated_by
    if not manager and (actor.impersonated_by or actor.user_id != deal.assigned_to_id):
        raise Forbidden("The deal's AE, admins and the Head of Sales set its first-year ACV.")
    if founder_role != deal.founder_role and not manager:
        raise Forbidden("Only admins and the Head of Sales set the CEO's part in a deal.")
    changed = (acv or None) != current
    if changed and not manager:
        # It's the AE's own attainment: they may set it while the deal is open, and never above the deal's value.
        _, plan = await in_force(session, datetime.now(UTC).date())
        if deal.stage == plan.won_stage:
            raise Forbidden("Once a deal is won, only admins and the Head of Sales change its first-year ACV.")
        if acv is not None and deal.value is None:
            raise Unprocessable("Give the deal its value first: its first-year ACV can't be more than that.")
        if acv is not None and acv > float(deal.value or 0):
            raise Unprocessable("First-year ACV can't be more than the deal's value.")
    await bind_actor(session, actor.user_id)
    deal.first_year_acv = Decimal(str(acv)) if acv is not None else None
    deal.founder_role = founder_role
    await session.commit()
    return DealCredit(first_year_acv=float(deal.first_year_acv) if deal.first_year_acv is not None else None, founder_role=deal.founder_role)  # type: ignore[arg-type]
