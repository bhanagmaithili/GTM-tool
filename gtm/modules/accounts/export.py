"""The account list as CSV: the list's filters and order, its columns, then each import's own columns.

Imports keep every uploaded row on the account (``enrichment_sources.import.raw_row``),
so marketing gets their file back with where each account stands now.
"""
from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, String, column, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import repo
from gtm.modules.rep_tags import service as rep_tags
from gtm.modules.accounts.agents import sourcing_facts
from gtm.modules.accounts.marketing import is_shared
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.repo import AccountFilters, ListRow
from gtm.modules.accounts.schemas import AccountSort
from gtm.modules.accounts.vocabulary import DISPOSITION_LABELS, LANE_LABELS, STATUS_LABELS, TIER_LABELS, UNRESOLVED_DOMAIN_SUFFIX, engagement_of
from gtm.modules.deals import stages
from gtm.platform import workspace

MAX_ROWS = 10_000
_deals = workspace.table(
    "deals",
    column("company_id", UUID), column("stage", String), column("pipeline_type", String), column("is_marketing_lead", Boolean), column("deleted_at"),
)  # fmt: skip

HEADER = [
    "Account ID", "Account", "Domain", "Other domains", "Industry", "Headquarters", "Employees", "Funding stage",
    "ARR estimate (USD)", "Sourcing 1 tier", "Sourcing 1 fit", "Old ICP score", "Old ICP fit", "Intent 1 score", "Intent 1 trend", "Recotap score", "Recotap intent", "Journey stage",
    "Status", "Disposition", "Lane", "Priority", "Events", "Deal stages", "MQL", "AE", "AE email", "SDR",
    "SDR email", "Prospects", "Last touch (UTC)", "Source", "Marketing channel", "Rep feedback", "Added (UTC)",
    "Updated (UTC)",
]  # fmt: skip


def _cell(value: Any) -> str:
    """Text for one cell; a leading = + - @ is quoted so spreadsheets don't run it as a formula."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    text = str(value)
    return f"'{text}" if text[:1] in ("=", "+", "-", "@") else text


def _raw_row(account: AccountRecord) -> dict[str, Any]:
    sources = account.enrichment_sources if isinstance(account.enrichment_sources, dict) else {}
    block = sources.get("import") if isinstance(sources.get("import"), dict) else {}
    raw = block.get("raw_row") if isinstance(block, dict) else None
    return raw if isinstance(raw, dict) else {}


async def _extras(session: AsyncSession, ids: list[uuid.UUID]) -> tuple[dict, set]:
    if not ids:
        return {}, set()
    pipeline = await stages.load(session)
    deal_stages: dict[uuid.UUID, list[str]] = {}
    mql: set[uuid.UUID] = set()
    deals = await session.execute(
        select(_deals).where(_deals.c.company_id.in_(ids), _deals.c.deleted_at.is_(None), _deals.c.pipeline_type == "deal")
    )
    for deal in deals.all():
        label = pipeline.label(deal.stage)
        labels = deal_stages.setdefault(deal.company_id, [])
        if label and label not in labels:
            labels.append(label)
        if deal.is_marketing_lead:
            mql.add(deal.company_id)
    return deal_stages, mql


def _line(row: ListRow, deal_stages: list[str], is_mql: bool, marketing_view: bool) -> list[Any]:
    a = row.account
    intent = engagement_of(row.intent_score)
    facts = sourcing_facts(row.agents)
    shared = is_shared(a)
    # The stored AE name is the account's own (sourcing) AE: Marketing Inbound shows a shared account's marketing pair only.
    stored_ae = (None, None) if marketing_view and shared else (a.assigned_rep, a.assigned_rep_email)
    return [
        a.id, a.name, "" if a.domain.endswith(UNRESOLVED_DOMAIN_SUFFIX) else a.domain, "; ".join(a.additional_domains or []),
        a.industry or facts["industry"], a.headquarters or facts["headquarters"], a.employee_count if a.employee_count is not None else facts["employee_count"],
        a.funding_stage or facts["funding_stage"], a.arr_estimate, row.agents.tier, row.agents.fit, a.icp_score, TIER_LABELS.get(a.icp_tier or "", a.icp_tier),
        row.agents.intent_score, row.agents.intent_trend, row.intent_score, intent.title() if intent else "", row.journey_stage, STATUS_LABELS.get(row.status or "", row.status),
        DISPOSITION_LABELS.get(a.disposition or "", a.disposition), LANE_LABELS.get(a.recommended_outreach_lane or "", a.recommended_outreach_lane),
        a.priority_tag, "; ".join(a.events or []), "; ".join(deal_stages), "Yes" if is_mql else "No",
        row.owner.name if row.owner else stored_ae[0], row.owner.email if row.owner else stored_ae[1],
        row.sdr.name if row.sdr else None, row.sdr.email if row.sdr else None, row.prospects, row.last_touch_at,
        "Marketing" if a.lead_origin == "marketing" else "Shared" if shared else "Sales", a.marketing_channel, a.rep_feedback,
        a.created_at, a.updated_at,
    ]  # fmt: skip


async def export_csv(session: AsyncSession, filters: AccountFilters, sort: AccountSort) -> str:
    rows, _ = await repo.list_page(session, filters, sort, MAX_ROWS, 0)
    deal_stages, mql = await _extras(session, [row.account.id for row in rows])
    raw_rows = [_raw_row(row.account) for row in rows]
    # Tag names: the viewer's own and the team's shared ones, never anyone's private tag.
    tags = (await rep_tags.names_on(session, filters.viewer_id, account_ids=[row.account.id for row in rows]))[0] if filters.viewer_id else {}
    # The file's columns, in the order they first appear, after the account's own.
    file_columns = list(dict.fromkeys(key for raw in raw_rows for key in raw))

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(HEADER + ["Tags"] + [f"File: {name}" for name in file_columns])
    for row, raw in zip(rows, raw_rows, strict=True):
        account_id = row.account.id
        line = _line(row, deal_stages.get(account_id, []), account_id in mql, filters.origin == "marketing")
        writer.writerow([_cell(value) for value in line] + [tags.get(account_id, "")] + [_cell(raw.get(name)) for name in file_columns])
    return buffer.getvalue()
