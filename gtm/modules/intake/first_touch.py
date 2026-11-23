"""First touch at assignment: the lead's campaign, asset and UTMs (inbound_leads.attribution) are written onto its account and prospect.

Uses the first-touch columns migration 527 made (companies / contacts .marketing_attribution); no new column. A first touch already there is never
overwritten, a test lead writes nothing, and a failure never undoes the decision or the assignment (it is logged and skipped). The caller commits.
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intake import activity, domain_match
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.prospects.models import ProspectRecord

log = logging.getLogger(__name__)


async def apply(session: AsyncSession, lead: Lead, *, account_id: uuid.UUID | None = None, prospect_id: uuid.UUID | None = None,
                actor_id: uuid.UUID | None = None, agent: str | None = None) -> dict[str, bool]:  # fmt: skip
    """Fill the account's and the prospect's empty first touch from the lead. Returns which of the two were filled."""
    filled = {"account": False, "prospect": False}
    data = {key: value for key, value in (lead.attribution or {}).items() if value}
    if not data or lead.is_test:
        return filled
    try:
        async with session.begin_nested():
            account = await _account(session, lead, account_id)
            person = await _prospect(session, lead, prospect_id)
            for kind, row in (("account", account), ("prospect", person)):
                if row is not None and not row.marketing_attribution:
                    row.marketing_attribution = dict(data)
                    filled[kind] = True
            await session.flush()
    except Exception:  # noqa: BLE001  never costs the decision
        log.exception("lead %s: first touch was not written", lead.id)
        return {"account": False, "prospect": False}
    if any(filled.values()):
        named = " and ".join(kind for kind, done in filled.items() if done)
        summary = ", ".join(f"{key.replace('_', ' ')} {value}" for key, value in data.items() if key in ("campaign", "asset", "utm_source", "utm_medium", "utm_campaign"))
        activity.add(session, lead.id, "accepted_by_hand" if actor_id else "assigned", f"First touch written on the {named}" + (f": {summary}." if summary else "."), actor_id=actor_id, agent=agent, detail={"first_touch": filled})
    return filled


async def _account(session: AsyncSession, lead: Lead, account_id: uuid.UUID | None) -> AccountRecord | None:
    found = await session.get(AccountRecord, account_id or lead.account_id) if (account_id or lead.account_id) else None
    if found is None and (domain := (lead.domain or "").strip().lower()):
        found = await domain_match.find_one(session, domain)
    return found if found is not None and found.deleted_at is None and found.merged_into_id is None else None


async def _prospect(session: AsyncSession, lead: Lead, prospect_id: uuid.UUID | None) -> ProspectRecord | None:
    if prospect_id or lead.prospect_id:
        return await session.get(ProspectRecord, prospect_id or lead.prospect_id)
    email = (lead.email or "").strip().lower()
    return await session.scalar(select(ProspectRecord).where(func.lower(ProspectRecord.email) == email).order_by(ProspectRecord.created_at).limit(1)) if email else None
