"""Which Partnerships accounts the partner intent runner watches, built the way Sales does it (watchlist.py) from Partnerships' own records.

Partner accounts are the companies with a Partnerships row (``company_workspace``) and a real domain. Segments come from the PARTNER pipeline:
an open partner deal stage is active, signed or enabled is client, a partner backlog/approved row is hot, an owned account with no open deal is
warm, an ownerless one longtail. Excluded as in Sales: do not target, Not a fit, DND, keep watching = no, junk. Used only while partner_intent_enabled is on.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord, CompanyWorkspaceRecord
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.intent.vocabulary import JUNK_TAG, RECENT_CLOSED_LOST_DAYS, is_watching
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.vocabulary import UNASSIGNED_STATUSES
from gtm.platform.workspace import ALL_WORKSPACES, PARTNER

SIGNED = frozenset({"p_signed", "p_enabled", "p_active"})
NO_DEAL = "no_deal"


def segment_of_partner_deal(stage: str, group: str | None, entered: date | None, today: date) -> str:
    """The partner pipeline's counterpart of segment_of_deal: open stages are active, signed ones are clients, closed ones wait their turn."""
    if stage in SIGNED:
        return "client"
    if group == "active":
        return "active"
    if stage in ("p_on_hold", "p_dormant"):
        return "warm"
    if stage == "p_lost":
        return "warm" if entered and today - entered < timedelta(days=RECENT_CLOSED_LOST_DAYS) else "longtail"
    return "longtail"


async def candidates(session: AsyncSession, today: date, make):
    """{domain: candidate} for Partnerships. ``make`` builds the watchlist's own candidate type, so this module needn't import it."""
    pipeline = await deal_stages.load_for(session, PARTNER)
    groups = {stage.id: stage.group for stage in pipeline.stages}
    accounts = (await session.execute(
        select(AccountRecord.id, AccountRecord.name, AccountRecord.domain, AccountRecord.disposition, CompanyWorkspaceRecord.status, CompanyWorkspaceRecord.ae_id, CompanyWorkspaceRecord.sdr_id)
        .join(CompanyWorkspaceRecord, CompanyWorkspaceRecord.company_id == AccountRecord.id)
        .where(CompanyWorkspaceRecord.workspace == PARTNER, AccountRecord.deleted_at.is_(None))
    )).all()  # fmt: skip
    found: dict = {}
    skip: set[str] = set()
    by_company = {}
    for row in accounts:
        domain = root_domain(row.domain)
        if not domain:
            continue
        if row.disposition == "do_not_target" or (row.status or "").lower() in INACTIVE_STATUSES:
            skip.add(domain)
            continue
        by_company[row.id] = domain
        found[domain] = make(domain, "warm" if row.ae_id or row.sdr_id else "longtail", NO_DEAL, row.id, row.name, reason="account")
    deals = (await session.execute(
        select(DealRecord.id, DealRecord.name, DealRecord.stage, DealRecord.stage_entered_at, DealRecord.created_at, DealRecord.do_not_target, DealRecord.tags, DealRecord.keep_watching, DealRecord.watch_until, DealRecord.company_id)
        .where(DealRecord.workspace == PARTNER, DealRecord.deleted_at.is_(None), DealRecord.pipeline_type == "deal", DealRecord.company_id.in_(list(by_company) or [None]))
        .execution_options(**ALL_WORKSPACES)
    )).all()  # fmt: skip
    for deal in deals:
        domain = by_company[deal.company_id]
        if deal.do_not_target or JUNK_TAG in (deal.tags or []) or not is_watching(deal.keep_watching, deal.watch_until, today):
            skip.add(domain)
            continue
        entered = (deal.stage_entered_at or deal.created_at).date() if (deal.stage_entered_at or deal.created_at) else None
        segment = segment_of_partner_deal(deal.stage, groups.get(deal.stage), entered, today)
        best = found.get(domain)
        if best is None or best.deal_id is None or _rank(segment) < _rank(best.segment):
            found[domain] = make(domain, segment, deal.stage, deal.company_id, deal.name, deal_id=deal.id, entered=entered)
    backlog = (await session.execute(
        select(SourcingAccountRecord.id, SourcingAccountRecord.domain, SourcingAccountRecord.company_name, SourcingAccountRecord.company_id, SourcingAccountRecord.status, SourcingAccountRecord.backlog_at)
        .where(SourcingAccountRecord.section == "partner", SourcingAccountRecord.status.in_(UNASSIGNED_STATUSES), SourcingAccountRecord.is_test.is_(False))
    )).all()  # fmt: skip
    for row in backlog:
        domain = root_domain(row.domain)
        best = found.get(domain) if domain else None
        if domain and domain not in skip and (best is None or best.deal_id is None):
            found[domain] = make(domain, "hot", row.status, row.company_id, row.company_name, sourcing_account_id=row.id, entered=row.backlog_at.date() if row.backlog_at else None, reason="approved")
    for domain in skip:
        found.pop(domain, None)
    return found


def _rank(segment: str) -> int:
    from gtm.modules.intent.vocabulary import SEGMENT_ORDER

    return SEGMENT_ORDER.index(segment)
