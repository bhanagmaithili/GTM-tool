"""The one-off move (spec 6.4): deals in the Backlog stage become Account Backlog rows, then the stage is retired.

Each deal goes to Trash rather than being erased, its open tasks dismissed as deleting a deal does, and its history is
carried in the row's past context. A deal with no company has no domain to key a row on, so it stays where it is, and
the stage is only retired once nothing is left in it. Running it again finds nothing more to do.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Integer, String, column, select, table, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.sourcing import past_context
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.vocabulary import SECTION_OF
from gtm.platform import access_log

STAGE = "backlog"
_settings = table("workspace_settings", column("id", Integer), column("deal_stage_settings", JSON))
_tasks = table("tasks", column("entity_type", String), column("entity_id", UUID), column("status", String), column("updated_at"))


@dataclass
class Plan:
    deals: int = 0
    rows_to_add: list[str] = field(default_factory=list)
    rows_existing: list[str] = field(default_factory=list)
    left_in_stage: list[str] = field(default_factory=list)
    retired: bool = False

    def lines(self) -> list[str]:
        return [
            f"Deals in the Backlog stage: {self.deals}",
            f"Rows to add to Account Backlog: {len(self.rows_to_add)}",
            f"Already in a queue (a routing note is added): {len(self.rows_existing)}",
            f"Left in the stage, with no company to key a row on: {len(self.left_in_stage)} {self.left_in_stage or ''}".rstrip(),
            f"Stage retires once these move: {'yes' if self.retired else 'no'}",
        ]


def _domain_of(company: AccountRecord) -> str:
    """The real domain, or the account's placeholder one (acme.unknown): it's still the one record for that company."""
    return root_domain(company.domain) or (company.domain or "").strip().lower()


def _fit_from_score(score: int | None) -> int | None:
    return None if score is None else max(0, min(10, round(score / 10)))


async def _deals(session: AsyncSession) -> list[DealRecord]:
    return list((await session.scalars(select(DealRecord).where(DealRecord.stage == STAGE, DealRecord.deleted_at.is_(None)).order_by(DealRecord.created_at))).all())


async def _retire_stage(session: AsyncSession) -> None:
    stored = await session.scalar(select(_settings.c.deal_stage_settings).where(_settings.c.id == 1))
    stages: list[dict[str, Any]] = [
        {"id": stage.id, "label": stage.label, "group": stage.group, "color": stage.hex}
        for stage in deal_stages.normalize_stages(stored)
        if stage.id != STAGE
    ]
    await session.execute(update(_settings).where(_settings.c.id == 1).values(deal_stage_settings=stages))


async def run(session: AsyncSession, *, motion: str, apply: bool, now: datetime, actor_id: uuid.UUID | None = None) -> Plan:
    """What the move would do; with ``apply``, does it and commits."""
    deals = await _deals(session)
    plan = Plan(deals=len(deals))
    company_ids = {deal.company_id for deal in deals if deal.company_id}
    companies = {company.id: company for company in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(company_ids)))).all()} if company_ids else {}
    section = SECTION_OF[motion]
    # Read before the deals go to Trash, because past context leaves out deleted deals.
    contexts = await past_context.build(session, set(companies))
    moved: list[DealRecord] = []
    placed: dict[str, SourcingAccountRecord] = {}
    counted: set[str] = set()
    for deal in deals:
        company = companies.get(deal.company_id) if deal.company_id else None
        domain = _domain_of(company) if company else ""
        if not company or not domain:
            plan.left_in_stage.append(deal.name)
            continue
        moved.append(deal)
        row = placed.get(domain) or await session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.section == section, SourcingAccountRecord.domain == domain, SourcingAccountRecord.is_test.is_(False)))
        note = {"motion": motion, "reason": "Moved from the Backlog deal stage", "deal_id": str(deal.id), "deal": deal.name, "at": now.isoformat()}
        if row is not None:
            if domain not in counted:
                plan.rows_existing.append(domain)
                counted.add(domain)
            if apply and not any(existing.get("deal_id") == str(deal.id) for existing in row.routing_notes or []):
                row.routing_notes = [*(row.routing_notes or []), note]
            continue
        if domain in counted:
            continue  # A second deal on a company a dry run already counted.
        counted.add(domain)
        plan.rows_to_add.append(domain)
        if apply:
            row = SourcingAccountRecord(
                section=section, motion=motion, domain=domain, company_name=company.name, company_id=company.id, status="backlog", research={}, research_history=[], routing_notes=[note],
                past_context=contexts.get(company.id), icp_fit=_fit_from_score(company.icp_score), review_loop_state="none", backlog_at=deal.stage_entered_at or deal.created_at or now, created_at=now, updated_at=now,
            )  # fmt: skip
            session.add(row)
            placed[domain] = row
    plan.retired = not plan.left_in_stage
    if not apply:
        return plan
    for deal in moved:
        deal.deleted_at, deal.updated_at = now, now
    if moved:
        await session.execute(update(_tasks).where(_tasks.c.entity_type == "deal", _tasks.c.entity_id.in_([deal.id for deal in moved]), _tasks.c.status == "open").values(status="dismissed", updated_at=now))
    if plan.retired:
        await _retire_stage(session)
    await access_log.record(session, actor_id=actor_id, action="backlog_migration", summary=f"Moved {len(moved)} Backlog deals to Account Backlog", detail={"rows_added": len(plan.rows_to_add), "left": plan.left_in_stage, "retired": plan.retired})
    await session.commit()
    return plan
