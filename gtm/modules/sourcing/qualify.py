"""The Sourcing 3 qualifier (spec 51.2 step 1): accounts that arrived without an ICP verdict get one, up to 20 domains a run.

The ``sourcing.qualify`` slot is seeded off (Rakesh, 4 Nov). Until an admin sets it up and turns it on, nothing queues and
an admin or Annie sets the verdict on the account instead. Payload: ``{"mode": "QUALIFY", "accounts": [{company_id, domain,
name}]}``. Result: ``{"accounts": [{domain, verdict, motion, tier, reason}]}``, read leniently. An account the result leaves
out, or with a verdict it doesn't know, is marked failed and waits for a person; nothing is ever qualified by default.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.accounts import icp_verdict
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.sourcing import returning
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.prospecting.sources import normalize_domain
from gtm.platform.types import utc_now_naive

SLOT = returning.SLOT
# The accounts that arrived ungated by an upload wait for a person while this is off (CRM Agent, 5 Nov: the 107 gated today aren't
# swept in). Returning accounts always go (sourcing/returning.py).
SWEEP_GATED = False
MODE = "QUALIFY"
BATCH = 20


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _verdict(value: Any) -> str | None:
    """Target, Needs review or Non-target, however Studio spells it."""
    wanted = (_text(value) or "").lower().replace("_", " ").replace("-", " ")
    return next((verdict for verdict in icp_verdict.VERDICTS if verdict.lower().replace("-", " ") == wanted), None)


def _one_of(value: Any, allowed: tuple[str, ...]) -> str | None:
    found = (_text(value) or "").upper()
    return found if found in allowed else None


async def plan(session: AsyncSession, now: datetime, *, allowed: bool) -> int:
    """One run for the next accounts waiting on a verdict, when the slot is on. Each is marked checking while it's out."""
    slot = await session.get(StudioJobSlotRecord, SLOT)
    if not allowed or slot is None or not slot.ready:
        return 0
    # One out at a time: an account is marked checking while it is, so it isn't sent twice.
    returning_ones = AccountRecord.id.in_(returning.queued_ids())
    waiting = or_(returning_ones, icp_verdict.gated()) if SWEEP_GATED else returning_ones
    accounts = (await session.scalars(
        select(AccountRecord).where(waiting, AccountRecord.icp_check.is_distinct_from(icp_verdict.CHECKING), AccountRecord.icp_check.is_distinct_from(icp_verdict.FAILED), AccountRecord.deleted_at.is_(None), ~AccountRecord.domain.endswith(UNRESOLVED_DOMAIN_SUFFIX))
        .order_by(AccountRecord.created_at).limit(BATCH)
    )).all()  # fmt: skip
    if not accounts:
        return 0
    for account in accounts:
        account.icp_check, account.updated_at = icp_verdict.CHECKING, now
    await returning.being_checked(session, [account.id for account in accounts])
    session.add(StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, queued_at=now, counts={"accounts": len(accounts)}, skipped=[],
        request={"mode": MODE, "company_ids": [str(account.id) for account in accounts]},
    ))  # fmt: skip
    await session.commit()
    return len(accounts)


async def build(session: AsyncSession, run: StudioRunRecord) -> dict[str, Any]:
    ids = [uuid.UUID(str(value)) for value in (run.request or {}).get("company_ids") or []]
    accounts = (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(ids), AccountRecord.deleted_at.is_(None)))).all() if ids else []
    if not accounts:
        raise StudioError("Those accounts have gone since this was queued.")
    return {"mode": MODE, "accounts": [{"company_id": str(account.id), "domain": account.domain, "name": account.name} for account in accounts]}


async def _queued(session: AsyncSession, run: StudioRunRecord) -> list[AccountRecord]:
    ids = [uuid.UUID(str(value)) for value in (run.request or {}).get("company_ids") or []]
    return list((await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(ids)).with_for_update())).all()) if ids else []


async def note_failure(session: AsyncSession, run: StudioRunRecord) -> None:
    """Nothing's coming: each account waits for a person to set its verdict."""
    for account in await _queued(session, run):
        if account.icp_check == icp_verdict.CHECKING:
            account.icp_check = icp_verdict.FAILED
            await returning.failed(session, account.id, utc_now_naive())


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    run.status, run.ended_at, run.error = status, now, error
    found: dict[str, dict[str, Any]] = {}
    raw = (output or {}).get("accounts") or (output or {}).get("results") or []
    for item in raw if isinstance(raw, list) else []:
        domain = normalize_domain(_text(item.get("domain")) or "") if isinstance(item, dict) else None
        if domain:
            found[domain] = item
    qualified = 0
    for account in await _queued(session, run):
        if account.icp_check != icp_verdict.CHECKING:
            continue  # someone set it by hand meanwhile
        item = found.get(normalize_domain(account.domain or "") or "")
        verdict = _verdict(item.get("verdict")) if item else None
        back = await returning.is_returning(session, account.id)
        if verdict is None:
            account.icp_check = icp_verdict.FAILED
            if back:
                await returning.failed(session, account.id, now)
            continue
        await icp_verdict.set_verdict(
            session, account, verdict, motion=_one_of(item.get("motion"), icp_verdict.MOTIONS), tier=_one_of(item.get("tier"), icp_verdict.TIERS), reason=_text(item.get("reason")), by=None, now=now,
            park=not back,
        )  # fmt: skip
        if back:
            await returning.decided(session, account.id, verdict, _text(item.get("reason")), now)
        qualified += 1
    run.ingested_at = now
    run.counts = {**(run.counts or {}), "qualified": qualified}
