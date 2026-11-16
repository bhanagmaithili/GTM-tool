"""The audits the CRM computes itself (no Studio): they return the same ``{findings, summary}`` a Studio audit does, so findings and tasks follow one path."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.engagement import store
from gtm.modules.marketing_plan.audit_models import AuditRecord
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

QUIET = timedelta(days=14)
CAP = 300
ROLES = {"economic_buyer": "an economic buyer", "champion": "a champion"}


async def compute(session: AsyncSession, audit: AuditRecord) -> dict[str, Any]:
    if audit.key == "abm_coverage":
        return await abm_coverage(session)
    if audit.key == "assurance_schedule":
        from gtm.modules.marketing_plan import audits_assurance

        return await audits_assurance.schedule_findings(session)
    if audit.key == "reference_pool":
        from gtm.modules.marketing_plan import audits_advocacy

        return await audits_advocacy.reference_pool(session)
    raise Unprocessable("This report is not built yet.")


async def abm_coverage(session: AsyncSession) -> dict[str, Any]:
    """Tier 1 accounts with no touch from us in 14 days, and ones with no economic buyer or champion on the account."""
    if not await session.scalar(text("SELECT 1 FROM information_schema.columns WHERE table_name = 'companies' AND column_name = 'abm_tier'")):
        raise Unprocessable("The ABM tier field is not in this build yet.")
    now = utc_now_naive()
    accounts = (await session.execute(text("SELECT id, name FROM companies WHERE abm_tier = 'tier_1' AND deleted_at IS NULL ORDER BY lower(name) LIMIT :cap"), {"cap": CAP})).all()
    roles: dict[Any, set[str]] = {}
    if accounts:
        for company_id, role, persona in (await session.execute(text("SELECT company_id, buying_role, persona FROM contacts WHERE company_id = ANY(:ids)"), {"ids": [a.id for a in accounts]})).all():
            roles.setdefault(company_id, set()).add(role or persona or "")
    rows: list[dict[str, Any]] = []
    for account in accounts:
        found = await store.account(session, account.id, now)
        if not any(e.side == "rep" and e.kind != "meeting" and e.counts and now - e.at <= QUIET for e in found.events):
            rows.append({"title": f"No touch in 14 days: {account.name}", "detail": "Nobody has called, mailed or messaged this Tier 1 account in the last 14 days.", "severity": "medium"})
        for role, label in ROLES.items():
            if role not in roles.get(account.id, set()):
                rows.append({"title": f"No {role.replace('_', ' ')} on {account.name}", "detail": f"This Tier 1 account has no contact tagged as {label}.", "severity": "low"})
    return {"findings": rows, "summary": f"{len(accounts)} Tier 1 accounts checked, {len(rows)} findings.", "complete": len(accounts) < CAP}  # a capped list is not everything: nothing is closed then
