"""The views and the run behind Propose Tier 1 changes (rules are in ``proposals``)."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.marketing_abm import proposals, service
from gtm.modules.marketing_abm.proposal_models import ProposalRowRecord
from gtm.modules.marketing_abm.schemas import ProposalList, ProposalRow
from gtm.modules.marketing_plan import audits_run
from gtm.modules.marketing_plan.audit_models import AuditRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable


async def _audit(session: AsyncSession) -> AuditRecord | None:
    return await session.scalar(select(AuditRecord).where(AuditRecord.key == proposals.KEY))


async def _view(session: AsyncSession, rows: list[ProposalRowRecord]) -> list[ProposalRow]:
    names = {a.id: a.name for a in await session.scalars(select(AccountRecord).where(AccountRecord.id.in_({r.replaces_id for r in rows if r.replaces_id})))} if rows else {}
    return [ProposalRow(id=r.id, action=r.action, company_id=r.company_id, account_name=r.account_name, domain=r.domain, replaces_name=names.get(r.replaces_id) if r.replaces_id else None,  # type: ignore[arg-type]
                        reason=r.reason, evidence_url=r.evidence_url, status=r.status) for r in rows]  # fmt: skip


async def listing(session: AsyncSession, actor: Actor) -> ProposalList:
    audit = await _audit(session)
    why = "Load audits first: Propose Tier 1 changes is not set up yet." if audit is None else audits_run.blocked(audit, await audits_run.enabled(session))
    try:
        await proposals.need_approver(session, actor)
        may = True
    except Forbidden:
        may = False
    return ProposalList(rows=await _view(session, await proposals.pending(session)), can_run=why is None, why_not=why, can_decide=may, tier1_count=await proposals.tier1_count(session), first_list=service.FIRST_LIST)


async def run(session: AsyncSession, actor: Actor) -> ProposalList:
    from gtm.modules.marketing_plan.access import is_marketing_admin

    if not (proposals.holds(actor) or is_marketing_admin(actor)):  # a run spends Studio: the same people who run any audit
        raise Forbidden("Only Tier 1 approvers and marketing admins ask Studio for suggestions.")
    audit = await _audit(session)
    if audit is None:
        raise Unprocessable("Load audits first: Propose Tier 1 changes is not set up yet.")
    await audits_run.start(session, audit, actor.user_id)
    return await listing(session, actor)


async def decide(session: AsyncSession, actor: Actor, row_id: uuid.UUID, approve: bool) -> ProposalRow:
    row = await proposals.decide(session, actor, row_id, approve)
    return (await _view(session, [row]))[0]
