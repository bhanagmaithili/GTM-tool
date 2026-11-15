"""One deal per account (Rakesh, 10 Nov): the open deals a new deal would duplicate.

Matched by account, by domain (another account record with the same domain or an alias domain) and by shared people, not by name
alone, so "HireVue - Beacon" and a deal with another name are caught. A deal carrying a ``separate_label`` is a deliberate separate
thread: it does not stand in the way of the account's own (unlabelled) deal, and a new one with a different label is allowed.
Every way of making a deal asks this one question: the form, converting a prospect, and the meeting-booked bell.

It reads the deals of the workspace it's asked in (``deals`` is a scoped table): a Sales deal never stands in the way of a partner deal at the same company, nor the
reverse (Rakesh, 14 Nov). A partner deal in one of the partner pipeline's closed stages (Lost, Dormant, Not a fit, On hold) is closed here too.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import select

from app.models.company import Company
from app.models.deal import Deal, DealContact
from app.repositories.deal import DealRepository
from gtm.modules.dealcycle.closed import closed_stages

LABEL_MAX = 40
_PLACEHOLDER = ".unknown"


@dataclass(frozen=True)
class OpenDeal:
    id: UUID
    name: str
    stage: str
    created_at: datetime | None
    label: str | None
    why: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"id": str(self.id), "name": self.name, "stage": self.stage, "created_at": self.created_at.isoformat() if self.created_at else None,
                "separate_label": self.label, "why": self.why}


def clean_label(value: str | None) -> str | None:
    """A separate deal's label: a few words, or None."""
    text = " ".join((value or "").split())[:LABEL_MAX]
    return text or None


def _words(name: str | None) -> set[str]:
    return {w for w in re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).split() if w not in {"beacon", "deal", "the"}}


async def _same_domain_accounts(session, company: Company) -> dict[UUID, str]:
    """Other account records that are this account by its domain or an alias domain (a rebrand, a second record)."""
    domains = {d.strip().lower() for d in [company.domain, *(company.additional_domains or [])] if d and not d.strip().lower().endswith(_PLACEHOLDER)}
    if not domains:
        return {}
    rows = (await session.execute(select(Company.id, Company.name).where(Company.deleted_at.is_(None), Company.id != company.id, func.lower(Company.domain).in_(domains)))).all()
    return {row[0]: row[1] for row in rows}


async def open_deals_for_account(session, user, *, company_id: UUID | None, name: str | None = None, contact_ids: tuple[UUID, ...] | list[UUID] = ()) -> list[OpenDeal]:
    """Every open deal of this account (or an account with its domain, or with one of these people on it), newest first."""
    if company_id is None:
        return []
    company = await session.get(Company, company_id)
    others = await _same_domain_accounts(session, company) if company is not None else {}
    clauses = [Deal.company_id.in_([company_id, *others])]
    if contact_ids:
        clauses.append(Deal.id.in_(select(DealContact.deal_id).where(DealContact.contact_id.in_(list(contact_ids)))))
    base = DealRepository.visible_to(user) if user is not None else DealRepository.unscoped_for_background_job("one deal per account: a prospect converted by the system joins the account's open deal").where(Deal.deleted_at.is_(None))
    rows = (await session.execute(
        base.where(Deal.pipeline_type == "deal", Deal.stage.not_in(await closed_stages(session)), or_(*clauses)).order_by(Deal.created_at.desc())
    )).scalars().all()
    wanted = _words(name)
    found = []
    for deal in rows:
        why = ["same account"] if deal.company_id == company_id else [f"same domain as {others[deal.company_id]}"] if deal.company_id in others else ["shared contact"]
        if wanted and _words(deal.name) and len(wanted & _words(deal.name)) / len(wanted | _words(deal.name)) >= 0.5:
            why.append("similar name")
        found.append(OpenDeal(deal.id, deal.name, deal.stage, deal.created_at, deal.separate_label, why))
    return found


def blockers(existing: list[OpenDeal], label: str | None) -> list[OpenDeal]:
    """The open deals a new one would duplicate. Without a label that is every unlabelled one (the account's own deal); with a label,
    only one with the same label."""
    if not label:
        return [d for d in existing if not d.label]
    return [d for d in existing if (d.label or "").strip().lower() == label.lower()]
