"""Who owns what, checked every morning (Rakesh, 15 Nov 2026): no live account without an AE and an SDR, and no open deal whose owner differs from its account's.

Worked out each time it's read from the accounts, their Partnerships rows and the deals; nothing is stored, so a row is gone the moment someone assigns through the usual
screens. Sales accounts are judged on ``companies``, Partnerships accounts on ``company_workspace``. Marketing's own owners are a separate lane and aren't read.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import String, case, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.partner_only import partner_only_ids
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES
from gtm.modules.analytics.vocabulary import is_test_deal
from gtm.modules.dealcycle.closed import closed_stages
from gtm.modules.meetings.work import customer_only_accounts
from gtm.modules.ownershiphealth.schemas import HealthCounts, HealthRow, Issue, OwnershipHealth, Side
from gtm.modules.sourcing.vocabulary import UNASSIGNED_STATUSES
from gtm.platform import workspace

_companies = table("companies", column("id", UUID), column("name", String), column("deleted_at"), column("merged_into_id", UUID), column("account_status", String), column("assigned_to_id", UUID), column("sdr_id", UUID))
_partner = table("company_workspace", column("company_id", UUID), column("workspace", String), column("ae_id", UUID), column("sdr_id", UUID), column("status", String))
_deals = workspace.both_table("deals", column("id", UUID), column("name", String), column("company_id", UUID), column("stage", String), column("pipeline_type", String), column("workspace", String), column("assigned_to_id", UUID), column("sdr_id", UUID), column("deleted_at"))
_backlog = table("sourcing_accounts", column("company_id", UUID), column("section", String), column("status", String), column("is_test"))
_users = table("users", column("id", UUID), column("name", String))

PARTNER_CLOSED = ("moved_to_sales", *sorted(INACTIVE_STATUSES))
LABELS: dict[str, str] = {
    "no_owner": "No owner at all", "no_ae": "No AE", "no_sdr": "No SDR", "deal_owner_differs": "Deal owner differs from the account's AE", "deal_sdr_differs": "Deal SDR differs from the account's SDR",
}


def _live(c: Any = _companies.c) -> tuple[Any, ...]:
    """A live account: not deleted, not merged away, not parked as not a fit or do not contact."""
    return (c.deleted_at.is_(None), c.merged_into_id.is_(None), func.coalesce(c.account_status, "").not_in(tuple(INACTIVE_STATUSES)))


def _still_in_backlog(section: str):
    """Accounts still waiting in sourcing's backlog are meant to be unowned: only ones that left it are judged."""
    return _companies.c.id.not_in(select(_backlog.c.company_id).where(_backlog.c.company_id.is_not(None), _backlog.c.section == section, _backlog.c.is_test.is_(False), _backlog.c.status.in_(UNASSIGNED_STATUSES)))


def _link(side: Side, account_id: uuid.UUID, deal_id: uuid.UUID | None) -> str:
    base = "/partners" if side == workspace.PARTNER else ""
    return f"{base}/deals/{deal_id}" if deal_id else f"{base}/accounts/{account_id}"


def _account_issue(ae: uuid.UUID | None, sdr: uuid.UUID | None) -> Issue | None:
    return "no_owner" if not ae and not sdr else "no_ae" if not ae else "no_sdr" if not sdr else None


def _suggest(issue: str, side: str, account_id: uuid.UUID, names: dict, owners: dict[tuple[uuid.UUID, str, str], set]) -> str:
    """Only when one person owns every open deal on the account in that role: the one guess worth showing."""
    roles = ("ae", "sdr") if issue == "no_owner" else (("ae",) if issue == "no_ae" else ("sdr",))
    parts = []
    for role in roles:
        found = owners.get((account_id, side, role), set())
        if len(found) == 1:
            parts.append(f"{names.get(next(iter(found)), 'Someone')} owns the open deal as {role.upper()}: suggest them as the account's {role.upper()}")
    return "; ".join(parts)


async def _accounts(session: AsyncSession) -> list[Any]:
    sales = (await session.execute(
        select(_companies.c.id, _companies.c.name, _companies.c.assigned_to_id.label("ae"), _companies.c.sdr_id.label("sdr"), _companies.c.id.in_(customer_only_accounts()).label("customer"))
        .where(*_live(), _companies.c.id.not_in(partner_only_ids()), _still_in_backlog("sales"), or_(_companies.c.assigned_to_id.is_(None), _companies.c.sdr_id.is_(None)))
    )).all()  # fmt: skip
    partner = (await session.execute(
        select(_companies.c.id, _companies.c.name, _partner.c.ae_id.label("ae"), _partner.c.sdr_id.label("sdr"))
        .join(_partner, (_partner.c.company_id == _companies.c.id) & (_partner.c.workspace == workspace.PARTNER))
        .where(*_live(), func.coalesce(_partner.c.status, "").not_in(PARTNER_CLOSED), _still_in_backlog("partner"), or_(_partner.c.ae_id.is_(None), _partner.c.sdr_id.is_(None)))
    )).all()  # fmt: skip
    return [*((row, workspace.SALES) for row in sales), *((row, workspace.PARTNER) for row in partner)]


async def _open_deals(session: AsyncSession) -> list[Any]:
    on_partner = _deals.c.workspace == workspace.PARTNER
    return (await session.execute(
        select(
            _deals.c.id, _deals.c.name, _deals.c.stage, _deals.c.workspace, _deals.c.assigned_to_id.label("deal_ae"), _deals.c.sdr_id.label("deal_sdr"), _companies.c.id.label("account_id"), _companies.c.name.label("account_name"),
            case((on_partner, _partner.c.ae_id), else_=_companies.c.assigned_to_id).label("ae"), case((on_partner, _partner.c.sdr_id), else_=_companies.c.sdr_id).label("sdr"),
        )
        .join(_companies, _companies.c.id == _deals.c.company_id)
        .outerjoin(_partner, (_partner.c.company_id == _companies.c.id) & (_partner.c.workspace == workspace.PARTNER))
        .where(_deals.c.deleted_at.is_(None), _deals.c.pipeline_type == "deal", _deals.c.stage.not_in(await closed_stages(session)), *_live())
    )).all()  # fmt: skip


async def build(session: AsyncSession) -> OwnershipHealth:
    names = dict((await session.execute(select(_users.c.id, _users.c.name))).all())
    deals = [row for row in await _open_deals(session) if not is_test_deal(row.name)]
    owners: dict[tuple[uuid.UUID, str, str], set] = {}
    for deal in deals:
        for role, who in (("ae", deal.deal_ae), ("sdr", deal.deal_sdr)):
            if who:
                owners.setdefault((deal.account_id, deal.workspace, role), set()).add(who)
    rows: list[HealthRow] = []
    for account, side in await _accounts(session):
        issue = _account_issue(account.ae, account.sdr)
        if issue is None:
            continue
        # A customer with an AE and no SDR has nothing left to prospect: shown for information, not counted.
        info = side == workspace.SALES and issue == "no_sdr" and bool(account.customer)
        rows.append(HealthRow(
            account_id=account.id, account_name=account.name, side=side, issue=issue, issue_label=LABELS[issue], ae_name=names.get(account.ae), sdr_name=names.get(account.sdr),
            suggested_fix=_suggest(issue, side, account.id, names, owners), link=_link(side, account.id, None), info=info,
        ))  # fmt: skip
    for deal in deals:
        for issue, mine, theirs in (("deal_owner_differs", deal.deal_ae, deal.ae), ("deal_sdr_differs", deal.deal_sdr, deal.sdr)):
            if mine and theirs and mine != theirs:
                role = "AE" if issue == "deal_owner_differs" else "SDR"
                rows.append(HealthRow(
                    account_id=deal.account_id, account_name=deal.account_name, side=deal.workspace, issue=issue, issue_label=LABELS[issue], ae_name=names.get(deal.ae), sdr_name=names.get(deal.sdr),
                    deal_id=deal.id, deal_name=deal.name, stage=deal.stage, deal_owner_name=names.get(deal.deal_ae), deal_sdr_name=names.get(deal.deal_sdr),
                    suggested_fix=f"{names.get(mine, 'Someone')} is the deal's {role} and {names.get(theirs, 'someone')} the account's: change the deal or the account, whichever is wrong.", link=_link(deal.workspace, deal.account_id, deal.id),
                ))  # fmt: skip
    order = {key: at for at, key in enumerate(LABELS)}
    rows.sort(key=lambda row: (row.side, order[row.issue], row.account_name.lower()))
    counted = [row for row in rows if not row.info]
    by_issue: dict[str, int] = {}
    for row in counted:
        by_issue[row.issue] = by_issue.get(row.issue, 0) + 1
    homeless = await session.scalar(select(func.count()).select_from(_deals).where(_deals.c.deleted_at.is_(None), _deals.c.pipeline_type == "deal", _deals.c.company_id.is_(None), _deals.c.stage.not_in(await closed_stages(session)))) or 0
    counts = HealthCounts(accounts=len({(row.account_id, row.side) for row in counted if not row.deal_id}), deals=len({row.deal_id for row in counted if row.deal_id}), by_issue=by_issue)
    return OwnershipHealth(rows=rows, counts=counts, deals_without_account=homeless)
