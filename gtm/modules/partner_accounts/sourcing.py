"""A partner sourcing row becoming a partner account (spec 46.4, 46.6): assigning it writes Partnerships' own owner.

It never touches the company's sales AE or SDR, its contacts' owners or sales outreach: those are Sales'. What research
found about the partner (its types, platforms, practice, motion and tier) becomes the partner row's tags, unless someone
in Partnerships has already set them.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import motion as account_motion
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.accounts.partner_vocabulary import MOVED_TO_SALES
from gtm.modules.sourcing.models import SourcingSettingsRecord
from gtm.platform import workspace


def _names(values: Any, key: str) -> list[str]:
    """``["SAP"]`` or ``[{"platform": "SAP", ...}]``: the names, once each, in the order research gave them."""
    found = [str(item.get(key) if isinstance(item, dict) else item).strip() for item in values if item] if isinstance(values, list) else []
    return list(dict.fromkeys(name for name in found if name and name != "None"))


def tags_from(research: dict[str, Any] | None, motion: str | None, tier: str | None) -> dict[str, Any]:
    research = research if isinstance(research, dict) else {}
    practice = research.get("practice")
    return {
        "partner_types": _names(research.get("partner_types"), "type"), "platforms": _names(research.get("platforms"), "platform"),
        "practice": practice if isinstance(practice, dict) else None, "motion": motion, "tier": tier,
    }  # fmt: skip


async def own(session: AsyncSession, company_id: uuid.UUID, ae_id: uuid.UUID, research: dict[str, Any] | None, motion: str | None, tier: str | None, actor_id: uuid.UUID | None, now: datetime, sdr_id: uuid.UUID | None = None) -> W:
    """The company's partner row, now owned by ``ae_id``. A new row takes research's tags; an existing one keeps its own.
    With no SDR yet it takes the one chosen on the row, else Settings' default SDR for partner accounts (it may be the AE: Partnerships allows one person in both seats)."""
    row = await session.scalar(select(W).where(W.company_id == company_id, W.workspace == workspace.PARTNER).with_for_update())
    found = tags_from(research, motion, tier)
    carried = found.pop("motion")
    had_motion = row is not None and bool(row.motion)  # an existing row keeps its own, as before
    if row is None:
        row = W(id=uuid.uuid4(), company_id=company_id, workspace=workspace.PARTNER, created_by_id=actor_id, created_at=now, updated_at=now, **found)
        session.add(row)
        await session.flush()
    else:
        for name, value in found.items():
            if value and not getattr(row, name):
                setattr(row, name, value)
    if row.status == MOVED_TO_SALES:
        # It came back to Partnerships (A9b): the closed row opens again, owned by the new AE.
        row.status, row.status_reason = None, None
    if carried and not had_motion and (company := await session.get(AccountRecord, company_id)) is not None:
        # The motion goes through accounts/motion.py: history, and a person's value stays (a machine never overwrites it).
        await account_motion.set_motion(session, company, workspace.PARTNER, carried, actor_id, "Carried from the partner sourcing result", machine=True, now=now)
    row.ae_id, row.updated_at = ae_id, now
    if row.sdr_id is None:
        settings = await session.get(SourcingSettingsRecord, 1)
        chosen = sdr_id or (settings.partner_default_sdr_id if settings else None)
        row.sdr_id = chosen
    return row
