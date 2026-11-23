"""The Lead Inbox's four tabs and the Assigned tab's two tags (Rakesh, 24 Nov 2026). Derived only: stored statuses in inbound_leads.status never change.

NEW = pending (waiting for a person). ASSIGNED = marketing_lead + accepted + converted (an SDR has it). CLOSED = not_a_fit + rejected. DUPLICATES = duplicate.
Tests are a filter, not a tab. Each Assigned lead carries one tag: "pending" (a new account Annie has not approved for account research and prospecting) or
"active" (already in the pipeline, with a deal, an owner, prospecting under way, or approved in account research). Read only: nothing here writes.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.intake import account_state
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import SourcingAccountRecord as Row
from gtm.modules.sourcing.vocabulary import AGENCY_REVIEW, OPEN_STATUSES, REVIEW_CAPABILITY, may_review
from gtm.platform import workspace

log = logging.getLogger(__name__)
Tab = Literal["new", "assigned", "closed", "duplicates"]
Tag = Literal["pending", "active"]
STATUSES: dict[str, tuple[str, ...]] = {"new": ("pending",), "assigned": ("marketing_lead", "accepted", "converted"), "closed": ("not_a_fit", "rejected"), "duplicates": ("duplicate",)}
WAITING = (AGENCY_REVIEW, *OPEN_STATUSES)  # a sourcing row in one of these is still waiting for Annie
POOL = 2000  # the most Assigned leads one page of tags is worked out for


@dataclass
class Derived:
    tag: Tag
    why: str
    ae_id: uuid.UUID | None = None
    ae: str | None = None
    section: str | None = None  # the sourcing section whose row approving would move: set only when approving is possible


def counts(grouped: list[tuple[str, bool, int]], tests: str) -> dict[str, int]:
    """Leads per tab for (status, is_test, count) rows, honouring the Tests filter; plus how many tests there are."""
    shown = lambda is_test: tests == "include" or (tests == "only") == bool(is_test)  # noqa: E731
    out = {tab: sum(n for status, is_test, n in grouped if status in statuses and shown(is_test)) for tab, statuses in STATUSES.items()}
    out["tests"] = sum(n for _, is_test, n in grouped if is_test)
    return out


def closed_by(lead: Lead) -> Literal["agent", "person"] | None:
    """Who closed a Closed lead: the qualifying agent (no person on the decision) or a person."""
    if lead.status not in STATUSES["closed"]:
        return None
    return "person" if lead.decided_by_id else "agent"


def allowed_sections(actor) -> set[str]:  # noqa: ANN001
    """The sourcing sections this person may approve in: the same capability the Account Research queue checks."""
    return {section for section in REVIEW_CAPABILITY if may_review(actor.can, section)}


def _section(lead: Lead) -> str:
    return "partner" if lead.side == "partnership" else "sales"


async def rows_of(session: AsyncSession, leads: list[Lead]) -> dict[uuid.UUID, Row]:
    """The sourcing row each lead is waiting on or went through: its own (source_id lead:<id>), else the company's row in the lead's section."""
    domains = {(lead.domain or "").strip().lower() for lead in leads} - {""}
    found = (await session.scalars(select(Row).where(Row.is_test.is_(False), or_(Row.source_id.in_([f"lead:{lead.id}" for lead in leads]), Row.domain.in_(domains))).order_by(Row.created_at.desc()))).all()
    own = {row.source_id: row for row in found if (row.source_id or "").startswith("lead:")}
    by_company: dict[tuple[str, str], Row] = {}
    for row in found:
        by_company.setdefault((row.section, row.domain), row)
    out = {}
    for lead in leads:
        if row := own.get(f"lead:{lead.id}") or by_company.get((_section(lead), (lead.domain or "").strip().lower())):
            out[lead.id] = row
    return out


async def derive(session: AsyncSession, leads: list[Lead]) -> dict[uuid.UUID, Derived]:
    """Each lead's tag, set-based. A lookup that fails reads as nothing known (every lead 'pending', nothing approvable), never an error."""
    if not leads:
        return {}
    try:
        async with session.begin_nested():
            states = await account_state.states_for(session, leads)
            rows = await rows_of(session, leads)
            accounts = {s.account_id for s in states.values() if s.account_id}
            others: dict[uuid.UUID, int] = dict((await session.execute(
                select(ProspectRecord.company_id, func.count()).where(ProspectRecord.company_id.in_(accounts), func.coalesce(ProspectRecord.source_detail, "").not_like("lead:%"),
                func.coalesce(ProspectRecord.source, "") != "marketing_lead", func.coalesce(ProspectRecord.enrichment_data["source"].astext, "") != "marketing_lead").group_by(ProspectRecord.company_id)
            )).all()) if accounts else {}  # fmt: skip
            partner = dict((await session.execute(select(W.company_id, W.status).where(W.company_id.in_(accounts), W.workspace.in_((workspace.PARTNER,))))).all()) if accounts else {}
    except Exception:  # noqa: BLE001
        log.exception("lead tags could not be worked out")
        return {lead.id: Derived("pending", "The account could not be checked.") for lead in leads}
    return {lead.id: _one(lead, states[lead.id], rows.get(lead.id), others, partner) for lead in leads}


def _one(lead: Lead, state: account_state.State, row: Row | None, others: dict[uuid.UUID, int], partner: dict) -> Derived:
    lead_deal = state.deals[0] if state.deals else None  # the deal owner stands in when the account itself has no owner
    base = {"ae_id": state.owner_id or (lead_deal.owner_id if lead_deal else None), "ae": state.owner or (lead_deal.owner if lead_deal else None)}
    waiting = row is not None and row.status in WAITING
    if lead.status == "converted":
        return Derived("active", "Approved and given to an AE.", **base)
    if state.deals or state.owner_id:
        return Derived("active", "The company has a deal or an owner." if state.deals else f"{state.owner} owns the account.", **base)
    if row is not None and not waiting and row.status != "ignored":
        return Derived("active", "Approved in account research.", **base)
    if state.account_id and (others.get(state.account_id) or (lead.side == "partnership" and partner.get(state.account_id) not in (None, "new"))):
        return Derived("active", "Prospecting is under way on this account.", **base)
    if waiting:
        return Derived("pending", "Waiting for account approval in account research.", section=row.section, **base)
    if row is not None:
        return Derived("pending", "Ignored in account research; nothing waits for approval.", **base)
    if lead.is_test or not (lead.domain or "").strip():  # a test lead is never reviewed, and a company with no web address has nothing to research
        return Derived("pending", "A test lead is never approved." if lead.is_test else "No company web address on the lead, so there is nothing to approve.", **base)
    return Derived("pending", "A new account: approving it adds it to account research and approves it.", section=_section(lead), **base)
