"""Put back people a wrong-number call made DND or do not contact. Shows who it would change unless told to apply.

How it happened: until 2 Nov the built-in "Invalid Number/Wrong Number" disposition set the prospect's status to DND, and
migration 191 (30 Oct) turned every DND status into do not contact ("Marked do not disturb"). A wrong number is about the
phone, not the person (Rakesh, 4 Nov), so it now marks only the phone invalid.

Who: a prospect whose status is DND, or who is do not contact with migration 191's reason, and who had a wrong-number call.
Never anyone with other evidence they shouldn't be contacted: a Do Not Contact/DNC call, an unsubscribe, an opt-out (any other
do-not-contact reason), a DND a person chose with a reason, or an account marked DND.

What --apply does to each: clears the DND status (it's worked out again from their deals, meetings and touches), clears do not
contact when migration 191 set it, and notes it on their timeline. Their phone stays invalid. A campaign that ended stays
ended: their rep decides whether to start one (no automatic restarts). The dry run is read-only (SELECTs). --apply waits for
Rakesh's own word.

    python -m gtm.tools.restore_wrong_number_dnd              # the list, changing nothing
    python -m gtm.tools.restore_wrong_number_dnd --apply      # put them back
"""
from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.vocabulary import WRONG_NUMBER
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive

MIGRATION_REASON = "Marked do not disturb"  # what migration 191 wrote for a DND status
DNC = "do_not_contact_dnc"
DND = "dnd"
SHOWN = 200

_CANDIDATES = text(
    """
    SELECT c.id, trim(concat_ws(' ', c.first_name, c.last_name)) AS name, co.name AS account, lower(coalesce(c.account_status, '')) AS status,
           c.account_status_reason AS status_reason, c.do_not_contact, c.do_not_contact_reason, c.call_disposition,
           lower(coalesce(c.sequence_status, '')) AS funnel, lower(coalesce(c.instantly_status, '')) AS email_status,
           lower(coalesce(co.account_status, '')) AS account_status
    FROM contacts c LEFT JOIN companies co ON co.id = c.company_id
    WHERE lower(coalesce(c.account_status, '')) = 'dnd' OR (c.do_not_contact AND c.do_not_contact_reason = :reason)
    """
)
# Every call disposition they were given, from the call log and from the disposition history, with who and when.
_CALLS = text(
    """
    SELECT a.contact_id, a.id::text AS call_id, a.created_at AS at, u.name AS rep, a.metadata->>'call_disposition' AS disposition
    FROM activities a LEFT JOIN users u ON u.id = a.created_by_id
    WHERE a.type = 'call' AND a.contact_id = ANY(:ids) AND a.metadata->>'call_disposition' IS NOT NULL
    UNION ALL
    SELECT h.contact_id, NULL, h.changed_at, u.name, h.to_disposition
    FROM contact_disposition_history h LEFT JOIN users u ON u.id = h.changed_by_id
    WHERE h.contact_id = ANY(:ids)
    """
)
# Other signs they shouldn't be contacted: an unsubscribe event, or a DND someone chose and wrote down a reason for.
_OTHER = text(
    """
    SELECT DISTINCT a.contact_id FROM activities a
    WHERE a.contact_id = ANY(:ids) AND (lower(coalesce(a.metadata->>'event', a.metadata->>'event_type', '')) LIKE '%unsub%'
           OR (a.type = 'note' AND a.content LIKE 'Status moved to dnd%'))
    """
)
_NOTE = text(
    "INSERT INTO activities (id, type, source, contact_id, content, metadata, created_at) VALUES (:id, 'note', 'system', :contact, :content, CAST(:metadata AS jsonb), :at)"
)


@dataclass
class Finding:
    id: uuid.UUID
    name: str
    account: str | None
    marked: str  # "DND", "do not contact" or both
    call_at: datetime
    rep: str | None
    call_id: str | None
    left_out: str | None = None

    def line(self) -> str:
        who = f"{self.name or 'No name'} ({self.account or 'no account'})"
        call = f"wrong-number call {self.call_at:%d %b %Y %H:%M} UTC by {self.rep or 'unknown rep'}" + (f", call {self.call_id}" if self.call_id else "")
        return f"{self.id}  {who}: {self.marked}; {call}" + (f"  [left as is: {self.left_out}]" if self.left_out else "")


def _why_not(row: Any, dispositions: set[str], other: bool) -> str | None:
    """Why this person stays as they are, or None when the wrong number is the only reason they're marked."""
    if DNC in dispositions or (row.call_disposition or "").lower() == DNC:
        return "a Do Not Contact/DNC call"
    if "unsubscribed" in (row.funnel, row.email_status):
        return "unsubscribed"
    if row.do_not_contact and row.do_not_contact_reason != MIGRATION_REASON:
        return f"do not contact: {row.do_not_contact_reason or 'no reason given'}"
    if (row.status_reason or "").strip():
        return f"DND chosen with a reason: {row.status_reason.strip()[:80]}"
    if other:
        return "an unsubscribe, or a DND chosen with a reason, on their timeline"
    if row.account_status == DND:
        return "their account is marked DND"
    return None


async def find(session: Any) -> tuple[list[Finding], list[Finding]]:
    """(to put back, left as is): everyone marked DND or do not contact after a wrong-number call."""
    rows = (await session.execute(_CANDIDATES, {"reason": MIGRATION_REASON})).all()
    ids = [row.id for row in rows]
    if not ids:
        return [], []
    calls: dict[uuid.UUID, list[Any]] = {}
    for call in (await session.execute(_CALLS, {"ids": ids})).all():
        calls.setdefault(call.contact_id, []).append(call)
    other = set((await session.scalars(_OTHER, {"ids": ids})).all())
    restore: list[Finding] = []
    kept: list[Finding] = []
    for row in rows:
        mine = calls.get(row.id, [])
        wrong = sorted((call for call in mine if (call.disposition or "").lower() == WRONG_NUMBER), key=lambda call: call.at)
        if not wrong:
            continue  # not this bug
        # The first wrong-number call is the one that set DND; the call log's entry, when there is one, names the call.
        first = next((call for call in wrong if call.call_id), wrong[0])
        marked = " and ".join(part for part in ("DND" if row.status == DND else "", "do not contact" if row.do_not_contact else "") if part)
        finding = Finding(id=row.id, name=row.name, account=row.account, marked=marked, call_at=first.at, rep=first.rep, call_id=first.call_id)
        finding.left_out = _why_not(row, {(call.disposition or "").lower() for call in mine}, row.id in other)
        (kept if finding.left_out else restore).append(finding)
    restore.sort(key=lambda item: item.call_at)
    return restore, kept


async def put_back(session: Any, findings: list[Finding], now: datetime) -> None:
    for finding in findings:
        person = await session.get(ProspectRecord, finding.id)
        if (person.account_status or "").lower() == DND:
            person.account_status, person.account_status_reason = None, None
        if person.do_not_contact and person.do_not_contact_reason == MIGRATION_REASON:
            person.do_not_contact, person.do_not_contact_reason, person.do_not_contact_at = False, None, None
        person.updated_at = now
        content = f"Do not contact removed: it came from a wrong-number call on {finding.call_at:%d %b %Y}, which says the phone is wrong, not the person. The number stays marked invalid."
        await session.execute(_NOTE, {"id": uuid.uuid4(), "contact": finding.id, "content": content, "metadata": json.dumps({"event": "wrong_number_dnd_restored", "call_id": finding.call_id}), "at": now})
    await session.commit()


async def run(session: Any, *, apply: bool) -> tuple[list[Finding], list[Finding], list[str]]:
    restore, kept = await find(session)
    if apply:
        await put_back(session, restore, utc_now_naive())
    lines = [f"Wrong number made them DND or do not contact ({'applied' if apply else 'dry run, nothing changed'}):",
             f"  {'Put back' if apply else 'Would put back'}: {len(restore)}. Left as is, other evidence: {len(kept)}."]  # fmt: skip
    lines.extend(f"    {finding.line()}" for finding in restore[:SHOWN])
    if len(restore) > SHOWN:
        lines.append(f"    ... and {len(restore) - SHOWN} more")
    if kept:
        lines.append("  Left as is:")
        lines.extend(f"    {finding.line()}" for finding in kept[:SHOWN])
    return restore, kept, lines


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        _, _, lines = await run(session, apply=apply)
        if not apply:
            await session.rollback()
    print("\n".join(lines))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Put them back. Only on Rakesh's word.")
    asyncio.run(main(parser.parse_args().apply))
