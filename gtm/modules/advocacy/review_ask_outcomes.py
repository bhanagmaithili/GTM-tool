"""Review ask outcomes (D40-4, R-134): asks sent, answered, agreed and published, per month and per client, with a CSV for the sheet. Read-only; nothing is sent or changed.

An ask counts as *sent* when it is on the ask log (asked_on). *Answered* is any ending the customer gave (agreed, declined, or done); *agreed* includes the ones already done;
*published* is an ask marked done (the review is live); *no response* and *still open* are the two that nobody has closed with an answer.
"""
from __future__ import annotations

import csv
import io
import uuid
from datetime import date

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy import permissions
from gtm.modules.advocacy.models import AdvocacyAskRecord as Ask
from gtm.modules.advocacy.schemas import AdvocacyCustomerRef as CustomerRef
from gtm.modules.marketing.tables import companies

MAX_MONTHS = 24


class OutcomeCounts(BaseModel):
    asked: int = 0
    answered: int = 0
    agreed: int = 0
    published: int = 0
    declined: int = 0
    no_response: int = 0
    still_open: int = 0


class OutcomeMonth(OutcomeCounts):
    month: date


class OutcomeClient(OutcomeCounts):
    account: CustomerRef
    last_asked_on: date


class OutcomeCell(OutcomeCounts):
    """One client in one month: the row the CSV carries."""

    month: date
    account: CustomerRef


class OutcomeReport(BaseModel):
    since: date
    until: date
    kind: str
    totals: OutcomeCounts
    months: list[OutcomeMonth]
    clients: list[OutcomeClient]
    cells: list[OutcomeCell]


def _add(counts: OutcomeCounts, status: str) -> None:
    counts.asked += 1
    if status in ("agreed", "declined", "done"):
        counts.answered += 1
    if status in ("agreed", "done"):
        counts.agreed += 1
    counts.published += status == "done"
    counts.declined += status == "declined"
    counts.no_response += status == "no_response"
    counts.still_open += status == "asked"


def first_of_month(day: date, back: int = 0) -> date:
    index = day.year * 12 + day.month - 1 - back
    return date(index // 12, index % 12 + 1, 1)


async def outcomes(session: AsyncSession, months: int = 6, kind: str = "review", today: date | None = None) -> OutcomeReport:
    """Asks made in the last ``months`` calendar months (this one included), newest month first, empty months kept; ``kind`` 'all' counts every kind of ask."""
    today = today or permissions.today()
    months = max(1, min(months, MAX_MONTHS))
    since = first_of_month(today, months - 1)
    query = select(Ask).where(Ask.asked_on >= since, Ask.asked_on <= today)
    if kind != "all":
        query = query.where(Ask.kind == kind)
    rows = (await session.scalars(query.order_by(Ask.asked_on))).all()
    names: dict[uuid.UUID, str] = {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name))).all()} if rows else {}
    total = OutcomeCounts()
    by_month = {first_of_month(today, i): OutcomeMonth(month=first_of_month(today, i)) for i in range(months)}
    by_client: dict[uuid.UUID, OutcomeClient] = {}
    by_cell: dict[tuple[date, uuid.UUID], OutcomeCell] = {}
    for ask in rows:
        month = first_of_month(ask.asked_on)
        ref = CustomerRef(id=ask.account_id, name=names.get(ask.account_id, "An account"))
        client = by_client.setdefault(ask.account_id, OutcomeClient(account=ref, last_asked_on=ask.asked_on))
        cell = by_cell.setdefault((month, ask.account_id), OutcomeCell(month=month, account=ref))
        client.last_asked_on = max(client.last_asked_on, ask.asked_on)
        for counts in (total, by_month[month], client, cell):
            _add(counts, ask.status)
    clients = sorted(by_client.values(), key=lambda c: (-c.asked, c.account.name.lower()))
    cells = sorted(by_cell.values(), key=lambda c: (-c.month.toordinal(), c.account.name.lower()))
    return OutcomeReport(since=since, until=today, kind=kind, totals=total, months=sorted(by_month.values(), key=lambda m: m.month, reverse=True), clients=clients, cells=cells)


def _safe(value: str) -> str:
    """A client name that starts like a formula is read as text in a spreadsheet."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def to_csv(report: OutcomeReport) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Month", "Client", "Asked", "Answered", "Agreed", "Published", "Declined", "No response", "Still open"])
    for c in report.cells:
        writer.writerow([c.month.strftime("%Y-%m"), _safe(c.account.name), c.asked, c.answered, c.agreed, c.published, c.declined, c.no_response, c.still_open])
    return out.getvalue()
