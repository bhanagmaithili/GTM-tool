"""Settle, once, every LinkedIn step still waiting on Watchtower on the rep's word (Rakesh, 12 Nov 2026).

The steps are exactly those the catch-up card and Review & send's "Waiting for Watchtower" show as unconfirmed (catch_up.open_steps, for all reps):
a LinkedIn connect or message with no Watchtower confirmation that is checking (Mark sent pressed), approved (queued or not), or clicked (Open link) and still
draft, held or approved. Not those held for Not a fit, and not those whose campaign is no longer active. A message that waits on an acceptance is stored skipped
(waiting_accept) and is never in these states, so it keeps its rule.

Each is settled by verify.settle_by_word, the code that settles a Mark sent check after 7 days: check closed as unchecked, queue row cancelled, the touch
logged on the date the step carries, the campaign moves on. A connect is counted once per rep and person: one already on file (or logged here for an earlier
step) is the one the step is done from, and nothing is logged twice.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_send import seen, verify
from gtm.modules.outreach import fit_hold
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.platform.identity import UserRecord

_d = OutreachDraftRecord
WORDS = "Marked done on the rep's word ({day})"
State = Literal["queued", "checking", "clicked"]
Source = Literal["mark_sent", "clicked", "approved", "updated"]


@dataclass
class Plan:
    draft_id: uuid.UUID
    rep_id: uuid.UUID
    rep: str
    contact_id: uuid.UUID
    person: str
    account: str
    kind: Literal["connect", "message"]
    state: State
    at: datetime
    source: Source
    note: str | None
    has_click: bool = False  # the draft has an Open link click
    counts: bool = True  # False: a connect for this person is already on file, or an earlier step here logs it
    counted_as: uuid.UUID | None = None

    @property
    def what_changes(self) -> str:
        done = {"queued": "approved, waiting on Watchtower", "checking": "Mark sent, waiting on Watchtower", "clicked": "Open link clicked, waiting on Watchtower"}[self.state]
        logged = "one touch logged" if self.counts else "done from the connect already on file, nothing logged"
        return f"Step {done}: marked done on the rep's word ({self.at.date().isoformat()}); {logged}; queue row and check closed; campaign moves on"


def _when(draft: OutreachDraftRecord, check: verify.VerifyCheckRecord | None) -> tuple[datetime, Source]:
    if check is not None and check.created_at is not None:
        return check.created_at, "mark_sent"
    if draft.linkedin_clicked_at is not None:
        return draft.linkedin_clicked_at, "clicked"
    if draft.approved_at is not None:
        return draft.approved_at, "approved"
    return draft.updated_at or draft.created_at, "updated"


async def find(session: AsyncSession, rep_id: uuid.UUID | None = None, *, clicked_only: bool = False) -> list[Plan]:
    """Read-only: the steps that would be settled, earliest first, for one rep or all of them. ``clicked_only``: only the steps with an Open link click (Mark sent pressed or not), dated
    by Mark sent if there is one, else the click, never the approval; steps with no click are left exactly as they are."""
    query = (
        select(_d, EnrollmentRecord.sender_id, ProspectRecord.first_name, ProspectRecord.last_name, AccountRecord.name, UserRecord.name)
        .join(EnrollmentRecord, EnrollmentRecord.id == _d.enrollment_id).join(ProspectRecord, ProspectRecord.id == _d.contact_id).outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id).outerjoin(UserRecord, UserRecord.id == EnrollmentRecord.sender_id)
        .where(EnrollmentRecord.sender_id.is_not(None), EnrollmentRecord.status.in_(OPEN_ENROLLMENT), _d.channel.in_(("linkedin_connect", "linkedin_message")), _d.linkedin_confirmed_at.is_(None),
               or_(_d.status == verify.CHECKING, _d.status == "approved", _d.linkedin_clicked_at.is_not(None) & _d.status.in_(("draft", "held", "approved"))))
        .order_by(_d.created_at)
    )  # fmt: skip
    if rep_id is not None:
        query = query.where(EnrollmentRecord.sender_id == rep_id)
    if clicked_only:
        query = query.where(_d.linkedin_clicked_at.is_not(None))
    rows = (await session.execute(query)).all()
    held = await fit_hold.notes_for(session, {row[0].enrollment_id for row in rows})
    plans: list[Plan] = []
    for draft, sender, first, last, company, rep_name in rows:
        if draft.enrollment_id in held:
            continue
        check = await session.scalar(select(verify.VerifyCheckRecord).where(verify.VerifyCheckRecord.draft_id == draft.id, verify.VerifyCheckRecord.status == verify.CHECKING).order_by(verify.VerifyCheckRecord.created_at).limit(1))
        at, source = _when(draft, check)
        state: State = "checking" if draft.status == verify.CHECKING else "clicked" if draft.linkedin_clicked_at is not None else "queued"
        plans.append(Plan(draft.id, sender, rep_name or "", draft.contact_id, f"{first or ''} {last or ''}".strip() or "Someone", company or "", "connect" if draft.channel == "linkedin_connect" else "message", state, at, source, check.note if check else None, draft.linkedin_clicked_at is not None))
    plans.sort(key=lambda plan: (plan.at, plan.draft_id.int))  # the earliest step for a person logs the connect, the others are done from it
    logging_for: dict[tuple[uuid.UUID, uuid.UUID], bool] = {}
    for plan in plans:
        if plan.kind != "connect":
            continue
        key = (plan.rep_id, plan.contact_id)
        if key not in logging_for:
            logging_for[key] = await seen._counted(session, plan.rep_id, plan.contact_id) is None
        else:
            plan.counts = False
            continue
        plan.counts = logging_for[key]
    return plans


async def apply(session: AsyncSession, plans: list[Plan], now: datetime) -> int:
    """Settle these (flushed, not committed: the caller commits per rep). A step already done or confirmed since the list was made is skipped."""
    done = 0
    for plan in plans:
        draft = await session.get(_d, plan.draft_id, with_for_update=True)
        if draft is None or draft.status in ("sent", "skipped", "discarded") or draft.linkedin_confirmed_at is not None:
            continue
        check = await session.scalar(select(verify.VerifyCheckRecord).where(verify.VerifyCheckRecord.draft_id == draft.id, verify.VerifyCheckRecord.status == verify.CHECKING).order_by(verify.VerifyCheckRecord.created_at).limit(1))
        counted = await seen._counted(session, plan.rep_id, plan.contact_id) if plan.kind == "connect" else None  # on file already, or logged a moment ago for an earlier step
        words = WORDS.format(day=f"{now.day} {now.strftime('%b')}") + (f". {check.note}" if check is not None and check.note else "")
        await verify.settle_by_word(session, draft, plan.rep_id, plan.at, now, words, check=check, counted_as=counted, count=counted is None)
        done += 1
    await session.flush()
    return done
