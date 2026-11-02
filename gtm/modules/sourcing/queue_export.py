"""A research queue as a file, in the column order of Beacon's "ICP & Intent Analysis" workbook (spec 18.3).

No contacts: Account Research doesn't carry them; the prospecting agent adds them later in the sales cycle (spec v1.7).
"""
from __future__ import annotations

import csv
import io
import uuid
from typing import Any

from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.sourcing.derive import NEGATIVE_SIGNALS, POSITIVE_SIGNALS, signal_lists
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.queue import MAX_EXPORT, QueueFilters, QueueSort, checked_scores, filtered, ordered
from gtm.platform.identity import UserRecord

HEADER = [
    "Company", "AE", "SDR", "Region", "Headquarters", "Category", "Core SoR / Complex Impl. Focus", "Revenue / Funding", "Classification", "ICP Fit Score", "Intent Score", "Fit Type", "Remarks",
    "Confidence", "ICP Why", "Intent Why",
    "[+] PS / implementation hiring", "[+] Leadership / org moves", "[+] PR / funding / expansion", "[+] Events / thought leadership", "[+] Reviews / case studies",
    "[-] Internal AI / agentic overlap", "[-] M&A / IPO / strategic constraints", "[-] PS / CS contraction", "[-] Build vs buy", "[-] AI acquisition for implementation",
    "Implementation Cycle Duration", "Implementation News", "Final Qual",
]  # fmt: skip


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _signal_cell(items: list[Any]) -> str:
    lines = []
    for item in items:
        if isinstance(item, dict):
            lines.append(" · ".join(str(part) for part in (item.get("detail"), item.get("date"), item.get("source_url")) if part))
        elif item:
            lines.append(str(item))
    return "; ".join(lines)


def _revenue_and_funding(research: dict[str, Any]) -> str:
    """Every figure Studio found, each with its source, even where they disagree."""
    parts = []
    for metric in research.get("revenue_metrics") or []:
        if isinstance(metric, dict) and metric.get("value"):
            described = " ".join(str(metric[key]) for key in ("value", "metric", "period") if metric.get(key))
            parts.append(f"{described} ({metric['source_name']})" if metric.get("source_name") else described)
    funding = _dict(research.get("funding"))
    if funding.get("total_raised"):
        parts.append(f"Raised {funding['total_raised']}")
    last = _dict(funding.get("last_round"))
    if last.get("type") or last.get("amount"):
        parts.append("Last round " + " ".join(str(last[key]) for key in ("type", "amount", "date") if last.get(key)))
    if not parts and research.get("money"):
        parts.append(str(research["money"]))
    return "; ".join(parts)


def _news(research: dict[str, Any]) -> str:
    return _signal_cell(research.get("implementation_news") or [])


async def _owners(session: AsyncSession, rows: list[SourcingAccountRecord]) -> tuple[dict[uuid.UUID, tuple[uuid.UUID | None, uuid.UUID | None]], dict[uuid.UUID, str]]:
    company_ids = {row.company_id for row in rows if row.company_id}
    companies = {found.id: (found.assigned_to_id, found.sdr_id) for found in (await session.execute(select(AccountRecord.id, AccountRecord.assigned_to_id, AccountRecord.sdr_id).where(AccountRecord.id.in_(company_ids)))).all()} if company_ids else {}
    people = {person for pair in companies.values() for person in pair if person} | {row.assigned_ae_id for row in rows if row.assigned_ae_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(people)))).tuples().all()) if people else {}
    return companies, names


async def rows_of(session: AsyncSession, filters: QueueFilters, sort: QueueSort) -> list[list[Any]]:
    rows = list((await session.scalars(ordered(filtered(select(SourcingAccountRecord), filters), sort).limit(MAX_EXPORT))).all())
    companies, names = await _owners(session, rows)
    scores = await checked_scores(session, rows)
    found = []
    for row in rows:
        research = row.research if isinstance(row.research, dict) else {}
        ae_id, sdr_id = companies.get(row.company_id, (None, None)) if row.company_id else (None, None)
        positive = signal_lists(research, "positive_signals", POSITIVE_SIGNALS)
        negative = signal_lists(research, "negative_signals", NEGATIVE_SIGNALS)
        found.append([
            row.company_name, names.get(row.assigned_ae_id or ae_id, ""), names.get(sdr_id, ""), row.region, row.hq, row.category, row.core_sor, _revenue_and_funding(research), row.verdict, row.icp_fit, scores.get(row.domain, row.intent), row.fit_type,
            research.get("reason"), row.confidence, research.get("icp_why"), research.get("intent_why"),
            *(_signal_cell(positive[name]) for name in POSITIVE_SIGNALS), *(_signal_cell(negative[name]) for name in NEGATIVE_SIGNALS),
            _dict(research.get("implementation_cycle")).get("summary"), _news(research), row.status,
        ])  # fmt: skip
    return found


def _safe(value: Any) -> Any:
    """Text from the web can start like a spreadsheet formula; a leading quote keeps it text."""
    return f"'{value}" if isinstance(value, str) and value[:1] in ("=", "+", "-", "@") else value


async def as_csv(session: AsyncSession, filters: QueueFilters, sort: QueueSort) -> tuple[str, int]:
    rows = await rows_of(session, filters, sort)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(HEADER)
    writer.writerows([[_safe(value) if value is not None else "" for value in row] for row in rows])
    return out.getvalue(), len(rows)


async def as_xlsx(session: AsyncSession, filters: QueueFilters, sort: QueueSort) -> tuple[bytes, int]:
    rows = await rows_of(session, filters, sort)
    book = Workbook(write_only=True)
    sheet = book.create_sheet("ICP & Intent Analysis")
    sheet.append(HEADER)
    for row in rows:
        # Written through the same guard, so a cell from the web can never run as a formula.
        sheet.append([_safe(value) for value in row])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue(), len(rows)
