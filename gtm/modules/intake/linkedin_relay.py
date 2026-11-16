"""LinkedIn lead form rows into the lead inbox (item 24, 16 Nov 2026).

The lead sheet's Apps Script already posts each row to /api/v1/linkedin-leads, which makes a Marketing Inbound prospect. With ``lead_automation.linkedin_relay_on``
(ships OFF) the same row is also relayed here as a lead, so it is qualified, assigned and followed up like any other, with its campaign.

It runs after the sheet's own handling has finished and can never change its answer: every problem is swallowed and logged, and the session is rolled back.
One lead per sheet row: the row id (a Row ID / id column if the sheet has one, else a hash of the email and date) is kept on the lead and a resend is skipped.
A duplicate *contact* still makes a lead; the same person already waiting in the inbox within 30 days is the intake's own repeat rule.
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake import automation, service
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.schemas import LeadIn

log = logging.getLogger(__name__)
FORM = "LinkedIn lead form"


def _pick(raw: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = raw.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def row_id(raw: dict[str, Any]) -> str:
    given = _pick(raw, "row_id", "Row ID", "row", "Row", "id", "ID")
    if given:
        return given[:200]
    basis = "|".join([_pick(raw, "email", "Email").lower(), _pick(raw, "date", "Date"), _pick(raw, "company", "Company").lower()])
    return "h-" + hashlib.sha1(basis.encode()).hexdigest()[:20]


def to_lead(raw: dict[str, Any], channel: str) -> LeadIn:
    campaign = channel.partition(":")[2].strip() or None
    return LeadIn(
        email=_pick(raw, "email", "Email") or None, first_name=_pick(raw, "first_name", "First Name") or None, last_name=_pick(raw, "last_name", "Last Name") or None,
        company=_pick(raw, "company", "Company") or None, message=_pick(raw, "ai_summary", "AI Summary") or None, form=_pick(raw, "form", "Form", "Form Name") or FORM,
        channel=channel, lead_type="content_download", campaign=_pick(raw, "campaign", "Campaign") or campaign, asset=_pick(raw, "asset", "Asset") or None,
        utm_source="linkedin", utm_medium="paid", sheet_row_id=row_id(raw),
    )  # fmt: skip


async def relay(session: AsyncSession, raw: dict[str, Any], channel: str) -> str:
    """Returns "off", "skipped" (already relayed), "relayed" or "failed". Never raises."""
    try:
        if not (await automation.load(session)).linkedin_relay_on:
            return "off"
        rid = row_id(raw)
        if await session.scalar(select(Lead.id).where(Lead.raw["sheet_row_id"].astext == rid).limit(1)):
            return "skipped"
        result = await service.receive(session, [to_lead(raw, channel or f"other:{FORM}")], channel=channel or f"other:{FORM}")
        return "relayed" if result.ids else "skipped" if result.duplicates else "failed"
    except Exception as error:  # noqa: BLE001 - the sheet's own answer must not change
        log.warning("LinkedIn relay failed: %s", error)
        try:
            await session.rollback()
        except Exception:  # noqa: BLE001
            pass
        return "failed"
