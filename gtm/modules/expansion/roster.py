"""Go-live dates from the client roster (D42-4): read a sheet, say what each row would do, and only write when told to.

Columns (a header row): ``account`` and/or ``domain`` to find the customer, ``go_live`` (YYYY-MM-DD), optionally ``renewal`` (YYYY-MM-DD) and ``notes``.
Each row becomes a go-live milestone (and a renewal milestone when it has a date) tagged ``source = roster``. A roster milestone raises **no** play card by
itself: the daily check raises one only when a later moment (90 days, 180 days, a year, a renewal coming up) has just arrived, so loading history never floods the board.
Rows that find no customer, find an account with no Closed Won deal, or repeat a milestone already there are reported and left. ``apply=False`` (the default) writes nothing.
The apply is Data's, on Rakesh's word.
"""
from __future__ import annotations

import csv
import io
import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events.during_capture import match_account
from gtm.modules.expansion import service
from gtm.modules.expansion.models import ExpansionMilestoneRecord as Milestone
from gtm.platform.types import utc_now_naive


@dataclass
class RowResult:
    line: int
    account: str
    result: str  # added | exists | no account | not a customer | bad date | no date
    detail: str = ""


def _day(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "").strip()) if (value or "").strip() else None
    except ValueError:
        raise ValueError(value) from None


def parse(text: str) -> list[dict[str, str]]:
    return [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(io.StringIO(text))]


async def load(session: AsyncSession, rows: list[dict[str, str]], *, apply: bool = False) -> list[RowResult]:
    results: list[RowResult] = []
    for line, row in enumerate(rows, start=2):
        label = row.get("account") or row.get("domain") or "(blank)"
        try:
            live, renewal = _day(row.get("go_live")), _day(row.get("renewal"))
        except ValueError as bad:
            results.append(RowResult(line, label, "bad date", f"'{bad}' is not YYYY-MM-DD"))
            continue
        if live is None and renewal is None:
            results.append(RowResult(line, label, "no date", "needs a go_live or a renewal date"))
            continue
        account = await match_account(session, row.get("account"), (row.get("domain") or "").lower() or None)
        if account is None:
            results.append(RowResult(line, label, "no account", "no live account with that domain, or one with exactly that name"))
            continue
        if account.id not in await service.customers_of(session, {account.id}):
            results.append(RowResult(line, account.name, "not a customer", "no live Closed Won deal"))
            continue
        wanted = [(kind, title, happened, due) for kind, title, happened, due in (
            ("go_live", f"{account.name} went live", live, None), ("renewal", f"{account.name} renewal", None, renewal)) if (happened or due)]
        added = []
        for kind, title, happened, due in wanted:
            have = await session.scalar(select(Milestone.id).where(Milestone.account_id == account.id, Milestone.kind == kind, Milestone.happened_on.is_(happened) if happened is None else Milestone.happened_on == happened,
                                                                 Milestone.due_on.is_(due) if due is None else Milestone.due_on == due).limit(1))
            if have:
                continue
            added.append(kind)
            if apply:
                now = utc_now_naive()
                milestone = Milestone(id=uuid.uuid4(), account_id=account.id, kind=kind, title=title, happened_on=happened, due_on=due, notes=row.get("notes") or None, source="roster", created_at=now, updated_at=now)
                session.add(milestone)
                await session.flush()
                service.log(session, "milestone", milestone.id, None, "created", "loaded from the client roster")
        results.append(RowResult(line, account.name, "added" if added else "exists", ", ".join(added) if added else "already recorded"))
    return results
