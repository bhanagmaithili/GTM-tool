"""Agency accounts (spec 31.8): the ones with real intent go to Annie as `agency_review`, and she assigns, ignores or revisits them."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import AGENCY_TAG
from gtm.modules.migration import journal
from gtm.modules.migration.models import MigrationBatchRecord, MigrationJobRecord
from gtm.modules.migration.vocabulary import DONE, DRY_RUN_DONE, M5, NOT_STARTED, RUNNING
from gtm.modules.outreach.vocabulary import TASK_SOURCE
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.vocabulary import REVIEW_CAPABILITY
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord

AGENCY_REVIEW = "agency_review"
LOW_FIT = "agency_low_fit"
REVISIT_ACTION = "revisit_agency_account"
ANNIE = "annie@beacon.li"
_a = SourcingAccountRecord


def is_high(event: dict[str, Any]) -> bool:
    """Studio says high intent, or there's a buying signal."""
    alert = event.get("alert") if isinstance(event.get("alert"), dict) else {}
    return str(event.get("intent_level") or "").lower() == "high" or alert.get("kind") == "buying_signal"


async def to_annie(session: AsyncSession, batch: MigrationBatchRecord, company: AccountRecord, domain: str, event: dict[str, Any], now: datetime) -> None:
    """Into Annie's Account Research tab, with what was found as its evidence (spec 18)."""
    alert = event.get("alert") if isinstance(event.get("alert"), dict) else {}
    score = event.get("intent_score")
    score, trend = score if isinstance(score, int) else None, event.get("trend")
    research = {"company": company.name, "domain": domain, "reason": alert.get("why_now") or alert.get("title") or "High intent in the baseline check", "verdict": "Needs review", "key_signals": event.get("new_signals") or event.get("triggers") or [], "intent_level": event.get("intent_level"), "alert": alert}
    row = await session.scalar(select(_a).where(_a.section == "sales", _a.domain == domain, _a.is_test.is_(False)))
    if row is None:
        row = _a(id=uuid.uuid4(), section="sales", motion="M1", domain=domain, company_name=company.name, company_id=company.id, status=AGENCY_REVIEW, intent=score, intent_trend=trend, research=research, research_history=[], routing_notes=[{"motion": "M1", "reason": "High intent on an Agency account", "at": now.isoformat()}], review_loop_state="none", created_at=now, updated_at=now)
        session.add(row)
        await session.flush()
        journal.note_insert(session, batch, "sourcing_accounts", {"id": str(row.id)}, now)
        return
    await journal.update_row(session, batch, "sourcing_accounts", {"id": str(row.id)}, {"status": AGENCY_REVIEW, "intent": score, "intent_trend": trend, "research": research, "company_id": str(company.id), "updated_at": now.isoformat()}, now)
    await session.refresh(row)


async def tag_low(session: AsyncSession, batch: MigrationBatchRecord, company_id: uuid.UUID, now: datetime) -> None:
    """Nothing much: it stays with Agency and comes up on the warm schedule."""
    await journal.update_row(session, batch, "companies", {"id": str(company_id)}, {"priority_tag": AGENCY_TAG, "migration_batch_id": str(batch.id)}, now)


async def _row(session: AsyncSession, actor: Actor, row_id: uuid.UUID) -> SourcingAccountRecord:
    if not actor.can(REVIEW_CAPABILITY["sales"]):
        raise Forbidden("Only someone who reviews sales accounts can decide this.")
    row = await session.get(_a, row_id, with_for_update=True)
    if row is None or row.status != AGENCY_REVIEW:
        raise NotFound("That account isn't waiting for review any more.")
    return row


def _reviewed(row: SourcingAccountRecord, actor: Actor, now: datetime) -> None:
    row.reviewed_by_id, row.reviewed_at, row.updated_at = actor.user_id, now, now


async def assign(session: AsyncSession, actor: Actor, row_id: uuid.UUID, owner_id: uuid.UUID, now: datetime) -> None:
    """Sets the owner, so the account's eligible, and the next eligibility pass plans its prospecting."""
    row = await _row(session, actor, row_id)
    owner = await session.get(UserRecord, owner_id)
    if owner is None or not owner.is_active or owner.role not in ("ae", "sdr"):
        raise Unprocessable("Choose an active AE or SDR.")
    company = await session.get(AccountRecord, row.company_id) if row.company_id else None
    if company is None:
        raise Conflict("That account has no company in the CRM.")
    if owner.role == "ae":
        company.assigned_to_id, company.assigned_rep, company.assigned_rep_email = owner.id, owner.name, owner.email
    else:
        company.sdr_id = owner.id
        if company.assigned_to_id is not None and await session.scalar(text("SELECT role FROM users WHERE id = :id"), {"id": company.assigned_to_id}) == "agency":
            company.assigned_to_id, company.assigned_rep, company.assigned_rep_email = None, None, None
    company.updated_at = now
    row.status, row.assigned_ae_id, row.assigned_at = "assigned", owner.id, now
    _reviewed(row, actor, now)
    job = await session.get(MigrationJobRecord, M5, with_for_update=True)
    if job is not None and job.status in (DRY_RUN_DONE, RUNNING, DONE):
        job.status, job.finished_at, job.updated_at = NOT_STARTED, None, now
    await session.commit()


async def ignore(session: AsyncSession, actor: Actor, row_id: uuid.UUID, now: datetime) -> None:
    row = await _row(session, actor, row_id)
    row.status, row.ignore_reason = "ignored", LOW_FIT
    _reviewed(row, actor, now)
    await session.commit()


async def revisit_task(session: AsyncSession, kind: str, entity: uuid.UUID, name: str, key: uuid.UUID, on: date, now: datetime) -> None:
    """A task comes up for Annie on that day. Asked again, it's the same task on the new day."""
    due = datetime(on.year, on.month, on.day)
    moved = await session.execute(text("UPDATE tasks SET due_at = :due, updated_at = :now WHERE system_key = :key AND status = 'open'"), {"due": due, "now": now, "key": f"migration:revisit:{key}"})
    if moved.rowcount:
        return
    annie = await session.scalar(select(UserRecord.id).where(UserRecord.email == ANNIE))
    await session.execute(
        text("INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, source, recommended_action, system_key, due_at, assigned_to_id, created_at, updated_at) VALUES (:id, :kind, :entity, 'system', :title, 'open', 'medium', :source, :action, :key, :due, :annie, :now, :now)"),
        {"id": uuid.uuid4(), "kind": kind, "entity": entity, "title": f"Revisit {name}"[:500], "source": TASK_SOURCE, "action": REVISIT_ACTION, "key": f"migration:revisit:{key}", "due": due, "annie": annie, "now": now},
    )


async def revisit(session: AsyncSession, actor: Actor, row_id: uuid.UUID, on: date, now: datetime) -> None:
    """It goes quiet on the warm schedule, and a task comes up for Annie on that day."""
    if on <= now.date():
        raise Unprocessable("Choose a day in the future.")
    row = await _row(session, actor, row_id)
    row.status, row.review_after = "ignored", on
    row.ignore_reason = "review_later"
    _reviewed(row, actor, now)
    company = await session.get(AccountRecord, row.company_id) if row.company_id else None
    if company is not None:
        company.priority_tag = AGENCY_TAG
    await revisit_task(session, "company" if row.company_id else "sourcing_account", row.company_id or row.id, row.company_name, row.id, on, now)
    await session.commit()
