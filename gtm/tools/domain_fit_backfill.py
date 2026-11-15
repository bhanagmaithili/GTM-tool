"""The dry run for "Check email domains with AI before flagging" (R25): today's flagged company and domain pairs, as a sheet. Nothing is stored.

Which: every (company, email domain) pair the word-for-word check flags as "at another company" for at least one person in an open campaign.
One row per pair: company, domain, how many of the account's people are on it, how many of those are in a campaign, whether the domain belongs to
another account, whether it is personal mail, whether it passes the free rule (two or more of the account's contacts use it), then the AI's answer,
confidence and reason when the pair has been asked (blank when not), and Apply. SSC Tech / sscinc.com comes first when it is there. The dry run
calls nobody: the AI columns are what is already in ``accepted_email_domains``, or what a person filled in from the agent's test.

--apply reads the file that was approved, never a fresh read: it writes only the rows whose "Apply" cell is "yes" and that carry an answer, into
``accepted_email_domains`` and nowhere else. It never writes a personal mail domain or another account's domain as accepted, never touches a pair
a person removed, and changes no person, account, campaign or hold. Run through the Data session, and only on Rakesh's own word.

    python -m gtm.tools.domain_fit_backfill --out /data/domain-fit-dry-run.xlsx          # the sheet, changing nothing
    python -m gtm.tools.domain_fit_backfill --apply /data/domain-fit-dry-run.xlsx        # write the rows marked Apply
"""
from __future__ import annotations

import argparse
import asyncio
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from openpyxl import Workbook, load_workbook
from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospect_runs import domain_fit
from gtm.modules.prospect_runs.domain_fit_models import AcceptedEmailDomainRecord as Row
from gtm.modules.prospect_runs.email_doubts import elsewhere
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.platform.account_check import IN_USE
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive

HEAD = ["Company", "Domain", "People", "In campaigns", "Another account's domain", "Personal mail", "Used by 2+ people (free rule)", "AI answer", "Confidence", "Reason", "Apply", "Company ID"]
FIRST = ("ssc", "sscinc.com")  # the pair Rakesh found: the sheet opens with it


@dataclass(frozen=True)
class Person:
    """One contact with an address, as the grouping needs it."""

    company_id: uuid.UUID
    company: str
    domain: str | None
    aliases: Any
    email: str
    in_campaign: bool


def _yes(value: bool) -> str:
    return "y" if value else "n"


def group(people: Iterable[Person], owned: dict[str, set[uuid.UUID]], answers: dict[tuple[uuid.UUID, str], Any]) -> list[list[Any]]:
    """The sheet's rows: flagged pairs with someone in an open campaign, SSC Tech / sscinc.com first, then by company and domain.
    ``answers`` are the rows already in the table, by pair. Apply is "yes" only for a pair the accept rule would take."""
    counts: dict[tuple[uuid.UUID, str], list[int]] = {}
    on_domain: dict[tuple[uuid.UUID, str], int] = {}
    names: dict[uuid.UUID, str] = {}
    for person in people:
        address = person.email.strip().lower()
        if "@" not in address:
            continue
        host = address.rsplit("@", 1)[1]
        on_domain[(person.company_id, host)] = on_domain.get((person.company_id, host), 0) + 1
        found = elsewhere(address, person.domain, person.aliases)
        if found is None:
            continue
        names[person.company_id] = person.company
        tally = counts.setdefault((person.company_id, found), [0, 0])
        tally[0] += 1
        tally[1] += person.in_campaign
    rows = []
    for (company_id, found), (total, campaign) in counts.items():
        if not campaign:
            continue
        other, personal, free = domain_fit.belongs_elsewhere(found, company_id, owned), domain_fit.never(found), on_domain.get((company_id, found), 0) >= IN_USE
        answer = answers.get((company_id, found))
        removed = answer is not None and answer.removed_at is not None
        apply = answer is not None and not removed and answer.verdict == domain_fit.PLAUSIBLE and answer.confidence in domain_fit.ACCEPTING and not other and not personal
        rows.append([
            names[company_id], found, total, campaign, _yes(other), _yes(personal), _yes(free and not personal),
            "removed by a person" if removed else (answer.verdict if answer else None), answer.confidence if answer else None, answer.reason if answer else None, "yes" if apply else "no", str(company_id),
        ])  # fmt: skip
    return sorted(rows, key=lambda row: (not (FIRST[0] in row[0].lower() and row[1] == FIRST[1]), row[0].lower(), row[1]))


async def _people(session: AsyncSession) -> list[Person]:
    """Every contact with an address at an account that has at least one person in an open campaign."""
    p, a, e = ProspectRecord, AccountRecord, EnrollmentRecord
    other = select(ProspectRecord.company_id).join(e, e.contact_id == ProspectRecord.id).where(e.status.in_(OPEN_ENROLLMENT))
    in_campaign = exists().where(e.contact_id == p.id, e.status.in_(OPEN_ENROLLMENT))
    found = (await session.execute(
        select(a.id, a.name, a.domain, a.additional_domains, func.lower(func.trim(p.email)), in_campaign).join(p, p.company_id == a.id)
        .where(p.email.like("%@%"), a.deleted_at.is_(None), a.id.in_(other))
    )).all()  # fmt: skip
    return [Person(*row) for row in found]


async def dry_run(session: AsyncSession, out: str) -> int:
    """Writes the sheet and returns how many pairs are in it. Reads only."""
    people = await _people(session)
    answers = {(row.company_id, row.domain): row for row in (await session.scalars(select(Row))).all()}
    book = Workbook()
    sheet = book.active
    sheet.title = "Flagged pairs"
    sheet.append(HEAD)
    rows = group(people, await domain_fit.owners(session), answers)
    for row in rows:
        sheet.append(row)
    book.save(out)
    await session.rollback()
    return len(rows)


async def apply(session: AsyncSession, path: str, now: datetime) -> int:
    """Writes the sheet's rows marked Apply, and only them, into the answers table. Returns how many pairs were written."""
    sheet = load_workbook(path, read_only=True).active
    rows = [dict(zip(HEAD, values, strict=False)) for values in sheet.iter_rows(min_row=2, values_only=True)]
    owned = await domain_fit.owners(session)
    written = 0
    for row in rows:
        verdict, confidence, _, _ = domain_fit.read_answer({"answer": row["AI answer"], "confidence": row["Confidence"]})
        if str(row["Apply"] or "").strip().lower() != "yes" or not row["Company ID"] or not row["Domain"] or str(row["AI answer"] or "").strip().lower() not in domain_fit.VERDICTS:
            continue
        company_id, domain = uuid.UUID(str(row["Company ID"])), str(row["Domain"]).strip().lower()
        company = await session.get(AccountRecord, company_id)
        if company is None or company.deleted_at is not None or (verdict == domain_fit.PLAUSIBLE and (domain_fit.never(domain) or domain_fit.belongs_elsewhere(domain, company_id, owned))):
            continue
        kept = await session.scalar(select(Row).where(Row.company_id == company_id, Row.domain == domain).with_for_update())
        if kept is not None and kept.removed_at is not None:
            continue  # a person's removal is final
        if kept is None:
            kept = Row(id=uuid.uuid4(), company_id=company_id, domain=domain)
            session.add(kept)
        reason = " ".join(str(row["Reason"]).split())[: domain_fit.REASON_CHARS] if row["Reason"] else None
        kept.verdict, kept.confidence, kept.reason, kept.answered_at, kept.domains_hash = verdict, confidence, reason, now, domain_fit.domains_hash(company.domain, company.additional_domains)
        written += 1
    await session.commit()
    return written


async def main(out: str | None, approved: str | None) -> None:
    async with get_session_factory()() as session:
        if approved:
            print(f"Wrote {await apply(session, approved, utc_now_naive())} company and domain pairs from {approved}.")
        else:
            print(f"{await dry_run(session, out or 'domain-fit-dry-run.xlsx')} flagged pairs listed. Nothing was stored.")
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", help="Where the sheet goes (the dry run).")
    parser.add_argument("--apply", metavar="SHEET", help="Write the rows of this approved sheet that are marked Apply.")
    args = parser.parse_args()
    asyncio.run(main(args.out, args.apply))
