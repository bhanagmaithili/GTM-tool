"""Nothing goes to a Not a fit account or a rejected person (Rakesh's "A", 4 Nov): checked at the moment of sending, in every path that sends.

Not a fit rejects an account's people but leaves their campaigns alone, as campaigns are never ended for a rep. So a step that comes
due for one of them is held, not sent: it waits in Needs you with the reason, the run doesn't move on, and the rep skips it or ends
the campaign. Undoing Not a fit, or restoring the person, lets it go back to the rep to approve again. Someone who chose to start
the campaign past the account being set aside (rules.SET_ASIDE) has already decided, so their steps go.

A finance title (persona.is_finance_title), or an account that was deleted or merged away (accounts.gone), is held the same way,
and nobody's choice lets it past (Rakesh, 5 Nov 2026). A new title that isn't finance lets it go back to the rep.
"""
from __future__ import annotations

import uuid
from collections.abc import Collection
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import excluded, gone, not_a_fit
from gtm.modules.accounts.models import AccountRecord, CompanyWorkspaceRecord
from gtm.modules.outreach import delivery
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.persona import NOT_A_PERSONA, is_finance_title
from gtm.modules.sequences import deal_people, rules
from gtm.platform import workspace
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord

CODE = "not_a_fit"
REJECTED = "rejected"
NOTE_START, NOTE_END = "Not sent: ", " Pause the account, or end the campaign."
# What the note said before Rakesh's no-Skip rule (4 Nov 2026). Held steps still carry it, so it's read in today's words.
LEGACY_END = " Skip the step or end the campaign."
ACCOUNT_NOTE = NOTE_START + "{account} is marked Not a fit." + NOTE_END
PERSON_NOTE = NOTE_START + "this person was rejected." + NOTE_END
PARTNER_NOTE = NOTE_START + "{account} is marked {status} in Partnerships." + NOTE_END
FINANCE_END = " End the campaign."
FINANCE_NOTE = NOTE_START + "finance titles aren't targeted." + FINANCE_END
EXCLUDED_NOTE = NOTE_START + "{account} is marked Excluded ({code})." + NOTE_END  # account-level: one card for the account (fit_accounts), the rep ends the campaign
GONE_NOTE = NOTE_START + "their account was deleted." + FINANCE_END
# An account with a deal on hold (sequences/deal_people.py): every due step is held, never ended, and goes back to the rep to approve again
# once the deal leaves On hold. No override lets it past.
ON_HOLD_NOTE = NOTE_START + deal_people.REASON[:1].lower() + deal_people.REASON[1:]
_d, _e, _t = OutreachDraftRecord, EnrollmentRecord, delivery.tasks


def note_for(contact: Any, account: Any, *, here: str = "sales") -> str | None:
    """Why nothing may go to this person, in the rep's words, or None. A Partnerships campaign isn't held by the account's Sales status:
    Not a fit is each workspace's own (_partner_holds reads Partnerships')."""
    if gone.is_gone(account):
        return GONE_NOTE
    if here != "partner" and account is not None and account.account_status == not_a_fit.STATUS:
        return ACCOUNT_NOTE.format(account=account.name or "The account")
    if contact is not None and contact.prospect_status == REJECTED:
        return PERSON_NOTE
    return finance_note(contact)


def is_account_level(note: str | None) -> bool:
    """A hold that is about the account (Not a fit here, or Not a fit / Do not contact in Partnerships), not about one person: the rep decides it once for the whole account (fit_accounts)."""
    return bool(note) and note.startswith(NOTE_START) and " is marked " in note


def finance_note(contact: Any) -> str | None:
    return FINANCE_NOTE if contact is not None and is_finance_title(contact.title) else None


def lasting_note(contact: Any, account: Any) -> str | None:
    """What no override lets past: an account that's gone, or a finance title."""
    return GONE_NOTE if gone.is_gone(account) else finance_note(contact)


def current(note: str | None) -> str | None:
    """A stored note in today's words: one held before the no-Skip rule says Pause, as the card does."""
    return note[: -len(LEGACY_END)] + NOTE_END if note and note.startswith(NOTE_START) and note.endswith(LEGACY_END) else note


def reason(note: str) -> str:
    """The note without what to do about a step, for a campaign that hasn't started: "Acme is marked Not a fit." """
    words = note.removeprefix(NOTE_START).removesuffix(NOTE_END).removesuffix(LEGACY_END).removesuffix(FINANCE_END)
    return words[:1].upper() + words[1:]


async def notes_for(session: AsyncSession, enrollment_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    """For each of these enrollments that must not send, why. One query, for a page or a queue."""
    if not enrollment_ids:
        return {}
    rows = (await session.execute(
        select(_e.id, ProspectRecord, AccountRecord, _e.workspace).join(ProspectRecord, ProspectRecord.id == _e.contact_id).outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
        .where(_e.id.in_(list(enrollment_ids)), or_(ProspectRecord.prospect_status == REJECTED, AccountRecord.account_status == not_a_fit.STATUS, AccountRecord.deleted_at.is_not(None), AccountRecord.merged_into_id.is_not(None),
               *(func.lower(ProspectRecord.title).contains(term) for term in NOT_A_PERSONA)))
    )).all()  # fmt: skip
    held = {}
    if rows:
        let_past = await rules.let_past(session, [row[0] for row in rows], rules.SET_ASIDE)
        # An override lets someone past Not a fit, never past a finance title or a deleted account.
        held = {enrollment_id: note for enrollment_id, contact, account, here in rows if (note := lasting_note(contact, account) if enrollment_id in let_past else note_for(contact, account, here=here))}
    on_hold = dict.fromkeys(await deal_people.paused_enrollments(session, enrollment_ids), ON_HOLD_NOTE)
    return {**on_hold, **await _partner_holds(session, enrollment_ids), **await _excluded_holds(session, enrollment_ids), **held}


async def _partner_holds(session: AsyncSession, enrollment_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    """A Partnerships campaign to someone at a partner account marked Not a fit or Do not contact there doesn't send (a partner-only rule: Sales' campaigns never match)."""
    rows = (await session.execute(
        select(_e.id, CompanyWorkspaceRecord.status, AccountRecord.name).join(ProspectRecord, ProspectRecord.id == _e.contact_id)
        .join(CompanyWorkspaceRecord, (CompanyWorkspaceRecord.company_id == ProspectRecord.company_id) & (CompanyWorkspaceRecord.workspace == "partner")).join(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
        .where(_e.id.in_(list(enrollment_ids)), _e.workspace == "partner", CompanyWorkspaceRecord.status.in_(("not_a_fit", "dnd")))
    )).all()  # fmt: skip
    return {enrollment_id: PARTNER_NOTE.format(account=name or "The account", status="Do not contact" if status == "dnd" else "Not a fit") for enrollment_id, status, name in rows}


async def _excluded_holds(session: AsyncSession, enrollment_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    """A Sales campaign step to someone at an excluded company (a competitor, a partner-led company) is held, never ended: the rep ends the campaign (Rakesh, 17 Nov). No override lets it past; Partnerships' campaigns never match."""
    rows = (await session.execute(
        select(_e.id, AccountRecord.name, excluded.ExcludedRecord.code).join(ProspectRecord, ProspectRecord.id == _e.contact_id).join(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
        .join(excluded.ExcludedRecord, excluded.live() & ((excluded.ExcludedRecord.company_id == AccountRecord.id) | (func.lower(excluded.ExcludedRecord.domain) == func.lower(AccountRecord.domain))))
        .where(_e.id.in_(list(enrollment_ids)), _e.workspace == workspace.SALES)
    )).all()  # fmt: skip
    return {enrollment_id: EXCLUDED_NOTE.format(account=name or "The account", code=excluded.note_text(code)) for enrollment_id, name, code in rows}


async def note_of(session: AsyncSession, enrollment_id: uuid.UUID | None) -> str | None:
    return (await notes_for(session, [enrollment_id])).get(enrollment_id) if enrollment_id else None


def hold(draft: OutreachDraftRecord, note: str, now: datetime) -> None:
    """Off the inbox and out of the send, with its approval kept on record. Its words aren't touched."""
    draft.status, draft.hold_reason, draft.scheduled_for, draft.claimed_at, draft.send_now_at, draft.send_note = "held", note, None, None, None, None
    if draft.sent_at is None:
        draft.outreach_inbox_id = None
    delivery.mark(draft, delivery.NEEDS_YOU, CODE, note, now)


async def hold_if_due(session: AsyncSession, draft: OutreachDraftRecord, now: datetime) -> bool:
    """The check at the moment of sending. True: it's held, so it doesn't go."""
    note = await note_of(session, draft.enrollment_id)
    if note is not None:
        hold(draft, note, now)
    return note is not None


async def release(session: AsyncSession, now: datetime) -> int:
    """Not a fit was undone, or the person restored: back to the rep to approve again. A classic run goes back on its schedule."""
    held = (await session.scalars(select(_d).where(_d.status == "held", _d.reason_code == CODE))).all()
    runs = (await session.scalars(select(RunRecord).where(RunRecord.status == "attention", RunRecord.attention.startswith(NOTE_START)))).all()
    still = await notes_for(session, {*(draft.enrollment_id for draft in held), *(run.enrollment_id for run in runs)})
    released = 0
    for draft in held:
        if draft.enrollment_id not in still:
            draft.status, draft.hold_reason, draft.approved_by, draft.approved_at = "draft", None, None, None
            delivery.clear(draft, now)
            released += 1
    for run in runs:
        if run.enrollment_id not in still and ((run.attention or "").endswith((NOTE_END, FINANCE_END)) or run.attention == ON_HOLD_NOTE):
            if run.task_id:
                await session.execute(update(_t).where(_t.c.id == run.task_id, _t.c.status == "open").values(status="dismissed", completed_at=now, updated_at=now))
            run.status, run.attention, run.task_id, run.updated_at = "scheduled", None, None, now
            released += 1
    return released
