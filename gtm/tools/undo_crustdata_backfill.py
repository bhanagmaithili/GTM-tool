"""Put back what crustdata_backfill wrote, from its journal. Shows what it would do unless told to apply.

For each journalled unit this restores the fields the run changed, but only a field whose provenance still says ``crustdata`` and that differs from the journalled prior value: anything a person typed or changed
since is left alone. For an account it also removes the intent signals the run wrote and clears a motion the run set (only while the account still holds exactly that motion). The raw Crustdata answer kept on the
account/person and the provider log (the credits were spent) are left as they are. For track F it removes the people the run created, unless someone has edited them or put them in a sequence since.

    python -m gtm.tools.undo_crustdata_backfill JOURNAL.jsonl              # what it would put back (the default)
    python -m gtm.tools.undo_crustdata_backfill JOURNAL.jsonl --apply
"""
from __future__ import annotations

import argparse
import asyncio
import uuid
from decimal import Decimal

from sqlalchemy import delete, func, select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts import service as accounts
from gtm.modules.accounts.models import AccountMotionChange, AccountRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.prospects.service import PROVENANCE_KEY, provenance_of
from gtm.platform import workspace as workspaces
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive
from gtm.tools import crustdata_journal as journal

SOURCE = "crustdata"
EXTRA = {"email": ("email_verified", "email_status"), "phone": ("phone_source", "phone_type", "phone_status")}


def _same(current: object, prior: object) -> bool:
    return str(current) == str(prior) if isinstance(current, Decimal) else current == prior


async def _undo_find(session: object, event: dict, apply_it: bool) -> list[str]:
    """People track F created: removed only while nobody has touched them (never edited, in no sequence). Anyone who has been is left in place and listed."""
    out = []
    for raw in event.get("created", []):
        person = await session.get(ProspectRecord, uuid.UUID(raw))  # type: ignore[attr-defined]
        if person is None:
            continue
        enrolled = await session.scalar(select(func.count()).select_from(EnrollmentRecord).where(EnrollmentRecord.contact_id == person.id))  # type: ignore[attr-defined]
        if enrolled or person.version != 1:
            out.append(f"{raw}: left alone (someone has worked on this person since)")
            continue
        out.append(f"{raw}: {'removed' if apply_it else 'would remove'} (found for {event.get('domain')})")
        if apply_it:
            await session.delete(person)  # type: ignore[attr-defined]
    return out


async def run(path: str, apply_it: bool) -> list[str]:
    first: dict[tuple[str, str], dict] = {}
    for event in journal.read(path):
        if event.get("event") == "unit" and (event.get("prior") is not None or event.get("kind") == "find"):
            first.setdefault((event["kind"], event["id"]), event)  # the first look is the real "before"
    lines: list[str] = []
    async with get_session_factory()() as session:
        for (kind, raw_id), event in first.items():
            prior = event.get("prior")
            if kind == "find":
                lines.extend(await _undo_find(session, event, apply_it))
            elif kind == "account":
                company = await session.get(AccountRecord, uuid.UUID(raw_id))
                if company is None:
                    lines.append(f"{raw_id}: gone")
                    continue
                marks, put_back = accounts.provenance_of(company), []
                for name in ("industry", "employee_count", "headquarters", "description", "funding_stage", "tech_stack", "arr_estimate"):
                    mark = marks.get(name)
                    if name not in event.get("changed", []) or mark is None or mark.source != SOURCE or _same(getattr(company, name), prior.get(name)):
                        continue
                    put_back.append(name)
                    if apply_it:
                        value = prior.get(name)
                        setattr(company, name, Decimal(value) if name == "arr_estimate" and value is not None else value)
                        company.updated_at = utc_now_naive()
                if event.get("motion_set") and company.motion == event["motion_set"] and not prior.get("motion"):
                    put_back.append("motion")
                    if apply_it:
                        # set_motion never lets a machine clear a motion (and a person's clear would mark it a person's): the run's own machine value goes back to empty, with its history line.
                        now = utc_now_naive()
                        session.add(AccountMotionChange(id=uuid.uuid4(), company_id=company.id, workspace=workspaces.SALES, from_motion=company.motion, to_motion=None, changed_by_id=None, changed_at=now, reason="Undo of the Crustdata backfill"))
                        company.motion, company.motion_set_by_id, company.motion_set_at, company.updated_at = None, None, None, now
                if event.get("signals"):
                    put_back.append(f"{len(event['signals'])} signals")
                    if apply_it:
                        await session.execute(delete(IntentSignalRecord).where(IntentSignalRecord.id.in_([uuid.UUID(s) for s in event["signals"]]), IntentSignalRecord.source == SOURCE))
                if put_back:
                    lines.append(f"{raw_id}: {'put back' if apply_it else 'would put back'} {', '.join(put_back)}")
            else:
                person = await session.get(ProspectRecord, uuid.UUID(raw_id))
                if person is None:
                    lines.append(f"{raw_id}: gone")
                    continue
                marks, changed = provenance_of(person), []
                for name in event.get("changed", []):
                    mark = marks.get(name)
                    if name not in ("email", "phone", "linkedin_url", "title", "seniority") or getattr(person, name) == prior.get(name):
                        continue
                    if mark is None or mark.source != SOURCE:
                        lines.append(f"{raw_id}: {name} left alone (changed by a person since)")
                        continue
                    changed.append(name)
                    if apply_it:
                        setattr(person, name, prior.get(name))
                        for extra in EXTRA.get(name, ()):
                            if extra in prior and prior[extra] is not None:
                                setattr(person, extra, prior[extra])
                        data = dict(person.enrichment_data or {})
                        data[PROVENANCE_KEY] = {k: v for k, v in (data.get(PROVENANCE_KEY) or {}).items() if k != name}
                        data["review_flags"] = {k: v for k, v in (data.get("review_flags") or {}).items() if k != name}
                        person.enrichment_data = data
                        person.updated_at = utc_now_naive()
                if changed:
                    lines.append(f"{raw_id}: {'put back' if apply_it else 'would put back'} {', '.join(changed)}")
        if apply_it:
            await session.commit()
        else:
            await session.rollback()
    lines.append(f"{len(first)} units in the journal.")
    return lines


async def main(path: str, apply_it: bool) -> None:
    print("\n".join(await run(path, apply_it)))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("journal")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.journal, args.apply))
