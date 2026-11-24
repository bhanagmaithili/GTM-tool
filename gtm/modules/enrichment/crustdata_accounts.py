"""Crustdata's company answer written onto an account, and the third-source step for an account enrich that MoltSets/Apollo left empty.

Written by the usual rule (accounts.apply_enrichment): blanks filled, a person's own edit never overwritten, values a provider set before refreshed, the raw answer kept under
enrichment_sources["crustdata"] with fetched_at, the ICP score recomputed. The revenue estimate also goes to ``arr_estimate`` (its midpoint) but only while that is blank, with its provenance.
No column is added. Each call is a row in the provider log (field "company", no contact), credits rounded up to whole credits.
"""
from __future__ import annotations

import math
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import service as accounts
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.enrichment import providers
from gtm.modules.prospecting.sources import CompanyFacts

PROVIDER = "crustdata"
FIELD = "company"


def revenue_range(facts: CompanyFacts) -> tuple[float | None, float | None]:
    found = facts.raw.get("revenue_estimate_usd") if isinstance(facts.raw.get("revenue_estimate_usd"), dict) else {}
    low, high = found.get("low"), found.get("high")
    return (float(low) if isinstance(low, int | float) else None, float(high) if isinstance(high, int | float) else None)


async def write_company(session: AsyncSession, account_id: uuid.UUID, facts: CompanyFacts, *, now: datetime, credits: float = 0.0, run_id: uuid.UUID | None = None, by: uuid.UUID | None = None) -> list[str]:
    """Apply one company answer; returns the account fields that changed."""
    values = {"industry": facts.industry, "employee_count": facts.employee_count, "headquarters": facts.headquarters, "description": facts.description, "funding_stage": facts.funding_stage, "tech_stack": list(facts.technologies) or None}
    changed = await accounts.apply_enrichment(session, account_id, values, source=PROVIDER, raw=facts.raw)
    low, high = revenue_range(facts)
    account = await session.get(AccountRecord, account_id)
    if account is not None and account.arr_estimate is None and low is not None and high is not None:
        account.arr_estimate = Decimal(str(round((low + high) / 2)))
        accounts.mark_provenance(account, ["arr_estimate"], PROVIDER)
        changed.append("arr_estimate")
    providers.record(session, PROVIDER, FIELD, None, "found" if changed else "kept", now, run_id=run_id, credits=math.ceil(credits - 1e-9) if credits > 0 else 0, reason=None if changed else "Nothing new to write", by=by, estimated=False)
    return changed


def record_none(session: AsyncSession, now: datetime, *, run_id: uuid.UUID | None = None, by: uuid.UUID | None = None, reason: str | None = "Crustdata had no company for this domain") -> None:
    providers.record(session, PROVIDER, FIELD, None, "none", now, run_id=run_id, credits=0, reason=reason, by=by, estimated=False)


async def ask(session: AsyncSession, domain: str, now: datetime, *, run_id: uuid.UUID | None = None, by: uuid.UUID | None = None) -> tuple[CompanyFacts | None, float]:
    """The third step for an account: when the Crustdata switch is on, no cap or credit stop applies and a key is saved, ask for this domain. Returns (facts or None, credits charged).

    Nothing is written here: the caller applies the answer with ``write_company`` (so it can say which source it used). An error is a row in the provider log, never an exception.
    """
    from gtm.integrations.crustdata import CrustdataClient
    from gtm.modules.enrichment import crustdata_fill
    from gtm.modules.prospecting.crustdata_company import CrustdataSource
    from gtm.modules.prospecting.sources import ProviderUnavailable

    if not (await providers.load_settings(session)).crustdata_fill_on:
        return None, 0.0
    key = await crustdata_fill.saved_key(session)
    stopped = await crustdata_fill.stop_reason(session, now, run_id)
    if key is None or stopped:
        providers.record(session, PROVIDER, FIELD, None, "error", now, run_id=run_id, reason=stopped or "Crustdata isn't connected: no API key is saved.", by=by, estimated=False)
        return None, 0.0
    source = CrustdataSource(CrustdataClient(key))
    try:
        facts = await source.enrich(domain)
    except ProviderUnavailable as error:
        providers.record(session, PROVIDER, FIELD, None, "out_of_credits" if "out of credits" in str(error) else "error", now, run_id=run_id, reason=str(error)[:300], by=by, estimated=False)
        return None, 0.0
    if facts is None:
        record_none(session, now, run_id=run_id, by=by)
    return facts, source.spent
