"""Restart the campaigns a wrong-number DND ended. Shows what it would do unless told to apply; --apply prints the same report.

How it happened: a wrong-number call set the person to DND, which ended their campaign as "do_not_contact". Revision 340 fixed
the cause, and restore_wrong_number_dnd.py put 381 people back on 4 Nov (each has a wrong_number_dnd_restored note naming the
call). Their campaigns stayed ended. Rakesh, 4 Nov: "can you restart the campaigns yourself".

Which: a stopped enrollment of a restored person whose stop reason is do_not_contact and which ended at or after the
wrong-number call. Nothing else: a campaign that ended for any other reason, or before the call, stays as it is.

What --apply does to each: it carries on at the step where it stopped, never from the start. That step is made again, due
now plus its normal spacing in the campaign's sending window, so nothing goes at once. Every email and LinkedIn step is a
draft for the rep to approve on Review & send, and calls and tasks are the rep's own: nothing is sent by itself. A note goes
on their timeline.

Left as is, with the reason: anyone who has since replied (or emailed in), opted out, unsubscribed, booked a meeting or was
otherwise stopped (rules.stop_now), been enrolled in another campaign, or is at a Not a fit account or rejected; a campaign
that's archived or not live, or sends by itself (not reviewed on Review & send); a rep who's gone; no step left.

    python -m gtm.tools.restart_wrong_number_campaigns              # the report, changing nothing
    python -m gtm.tools.restart_wrong_number_campaigns --apply      # restart them, and print the same report
"""
from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text, update

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import fit_hold
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, rules
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT, STOP_REASONS
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

RESTORED = "wrong_number_dnd_restored"
RESTARTED = "wrong_number_campaign_restarted"
STOP_REASON = "do_not_contact"
DONE_RUNS = ("sent", "done")
NOT_A_FIT = "not_a_fit"

# Each restored person, with the wrong-number call that made them DND (its time; the note's own when the call isn't found).
_RESTORED = text(
    """
    SELECT DISTINCT ON (n.contact_id) n.contact_id, coalesce(c.created_at, n.created_at) AS call_at, n.created_at AS restored_at
    FROM activities n LEFT JOIN activities c ON c.id::text = n.metadata->>'call_id'
    WHERE n.type = 'note' AND n.metadata->>'event' = :event AND n.contact_id IS NOT NULL
    ORDER BY n.contact_id, n.created_at
    """
)
# An email from them since the campaign ended: they wrote back, even if nothing marked the campaign replied.
_WROTE_IN = text(
    "SELECT 1 FROM activities WHERE type = 'email' AND contact_id = :contact AND created_at >= :since AND lower(coalesce(email_from, '')) = :email LIMIT 1"
)
_NOTE = text(
    "INSERT INTO activities (id, type, source, contact_id, content, metadata, created_at) VALUES (:id, 'note', 'system', :contact, :content, CAST(:metadata AS jsonb), :at)"
)


@dataclass
class Restart:
    enrollment_id: uuid.UUID
    contact_id: uuid.UUID
    name: str
    campaign: str
    rep: str
    step: int | None  # the step it carries on at
    of: int
    left_out: str | None = None

    def line(self) -> str:
        where = f"step {self.step} of {self.of}" if self.step else f"{self.of} steps"
        return f"{self.contact_id}  {self.name or 'No name'}: {self.campaign}, {where}, rep {self.rep}" + (f"  [left as is: {self.left_out}]" if self.left_out else "")


def _resume_after(enrollment: EnrollmentRecord, runs: list[RunRecord]) -> int:
    """The step to carry on after: the one before where it stopped, unless that step had already gone."""
    done = any(run.step_number == enrollment.current_step and run.status in DONE_RUNS for run in runs)
    return enrollment.current_step if done else enrollment.current_step - 1


async def _why_not(session: Any, enrollment: EnrollmentRecord, contact: ProspectRecord, sequence: SequenceRecord | None, rep: UserRecord | None, steps: int, after: int, conf: dict) -> str | None:
    if sequence is None or sequence.archived_at is not None or (sequence.status or "") != "active":
        return "the campaign is archived or not live"
    if not sequence.reviewed:
        return "the campaign sends by itself, not through Review & send"
    if rep is None or not rep.is_active:
        return "the rep is gone"
    if after >= steps:
        return "no step left to carry on at"
    if enrollment.replied_at:
        return "replied"
    if contact.email and await session.scalar(_WROTE_IN, {"contact": contact.id, "since": enrollment.stopped_at, "email": contact.email.lower()}):
        return "emailed in since it ended"
    later = await session.scalar(select(func.count()).where(
        EnrollmentRecord.contact_id == contact.id, EnrollmentRecord.id != enrollment.id,
        (EnrollmentRecord.status.in_(OPEN_ENROLLMENT)) | (EnrollmentRecord.enrolled_at >= enrollment.stopped_at)))  # fmt: skip
    if later:
        return "enrolled in another campaign since"
    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    if (account is not None and (account.account_status or "").lower() == NOT_A_FIT) or (contact.prospect_status or "").lower() == fit_hold.REJECTED:
        return "at a Not a fit account, or rejected"
    if (reason := await rules.stop_now(session, enrollment, conf)) is not None:
        return STOP_REASONS.get(reason, reason).lower()
    return None


async def find(session: Any) -> list[Restart]:
    """Every campaign the wrong-number DND ended, each with why it stays ended, or None when it carries on."""
    restored = {row.contact_id: row for row in (await session.execute(_RESTORED, {"event": RESTORED})).all()}
    if not restored:
        return []
    found = (await session.scalars(select(EnrollmentRecord).where(
        EnrollmentRecord.contact_id.in_(list(restored)), EnrollmentRecord.status == "stopped", EnrollmentRecord.stop_reason == STOP_REASON,
    ).order_by(EnrollmentRecord.stopped_at))).all()  # fmt: skip
    conf = await engine.settings(session)
    out: list[Restart] = []
    for enrollment in found:
        if enrollment.stopped_at is None or enrollment.stopped_at < restored[enrollment.contact_id].call_at:
            continue  # it ended before the wrong-number call, so not because of it
        contact = await session.get(ProspectRecord, enrollment.contact_id)
        sequence = await session.get(SequenceRecord, enrollment.sequence_id)
        rep = await session.get(UserRecord, enrollment.sender_id) if enrollment.sender_id else None
        steps = len(await engine.steps_of(session, enrollment.version_id))
        runs = list((await session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id))).all())
        after = _resume_after(enrollment, runs)
        item = Restart(enrollment.id, enrollment.contact_id, contact.name if contact else "", sequence.name if sequence else "Deleted campaign", rep.name if rep else "nobody", after + 1 if after < steps else None, steps)
        # Read-only: stop_now looks at the person, their account and what happened since it started, not at the enrollment's status.
        item.left_out = "the person is gone" if contact is None else await _why_not(session, enrollment, contact, sequence, rep, steps, after, conf)
        out.append(item)
    return out


async def restart(session: Any, items: list[Restart], now: datetime) -> int:
    """Carries each on at its stopped step, due now plus that step's spacing. Its drafts wait for the rep's approval."""
    conf = await engine.settings(session)
    started = 0
    for item in items:
        enrollment = await session.get(EnrollmentRecord, item.enrollment_id, with_for_update=True, populate_existing=True)
        if enrollment is None or enrollment.status != "stopped" or enrollment.stop_reason != STOP_REASON:
            item.left_out = "changed since it was read"
            continue
        runs = list((await session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id))).all())
        after = _resume_after(enrollment, runs)
        # A step has one run (uq_sequence_step_runs_step). The one ending cancelled stays as history, no longer tied to its step.
        await session.execute(update(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.status == "cancelled", RunRecord.step_number > after).values(step_id=None, updated_at=now))
        enrollment.status, enrollment.stop_reason, enrollment.stopped_at, enrollment.completed_at = "active", None, None, None
        run = await engine.schedule_next(session, enrollment, after=after, base=now, conf=conf)
        if run is None:
            item.left_out = "no step left to carry on at"  # schedule_next finished it: every step left was skipped
            continue
        item.step = run.step_number
        content = f"Campaign {item.campaign} carries on at step {run.step_number}: it ended only because a wrong-number call marked them do not contact. The rep approves each step on Review & send."
        await session.execute(_NOTE, {"id": uuid.uuid4(), "contact": item.contact_id, "content": content, "metadata": json.dumps({"event": RESTARTED, "enrollment_id": str(enrollment.id), "step": run.step_number}), "at": now})
        started += 1
    await session.commit()
    return started


def report(items: list[Restart], *, applied: bool) -> list[str]:
    going = [item for item in items if not item.left_out]
    kept = [item for item in items if item.left_out]
    lines = [f"Campaigns a wrong-number DND ended ({'applied' if applied else 'dry run, nothing changed'}):",
             f"  {'Restarted' if applied else 'Would restart'}: {len(going)}. Left as is: {len(kept)}."]  # fmt: skip
    for title, key in (("By rep", lambda item: item.rep), ("By campaign", lambda item: item.campaign)):
        lines.append(f"  {title}:")
        counts, left = Counter(key(item) for item in going), Counter(key(item) for item in kept)
        lines.extend(f"    {name}: {counts[name]} {'restarted' if applied else 'to restart'}, {left[name]} left as is" for name in sorted({*counts, *left}))
    lines.append("  Why left as is:")
    lines.extend(f"    {why}: {count}" for why, count in Counter(item.left_out for item in kept).most_common())
    lines.append(f"  {'Restarted' if applied else 'Would restart'}:")
    lines.extend(f"    {item.line()}" for item in going)
    lines.append("  Left as is:")
    lines.extend(f"    {item.line()}" for item in kept)
    return lines


async def run(session: Any, *, apply: bool) -> tuple[list[Restart], list[str]]:
    items = await find(session)
    if apply:
        await restart(session, [item for item in items if not item.left_out], utc_now_naive())
    return items, report(items, applied=apply)


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        _, lines = await run(session, apply=apply)
        if not apply:
            await session.rollback()
    print("\n".join(lines))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Restart them, and print what was done.")
    asyncio.run(main(parser.parse_args().apply))
