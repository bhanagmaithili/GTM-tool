"""What comes back: a reply ends the person's sequence, an out-of-office pauses it until they're back, and a bounce
stops it and marks the address. The classic mailbox sync calls these as it reads each rep's Gmail.
"""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT

AUTO_REPLY = ("automatic reply", "auto reply", "auto-reply", "autoreply", "out of office", "out of the office", "ooo:", "away from the office",
              "on leave", "abwesenheit", "réponse automatique", "respuesta automática", "risposta automatica")  # fmt: skip
BOUNCE_SENDERS = ("mailer-daemon@", "postmaster@")
BOUNCE_SUBJECTS = ("delivery status notification", "undeliverable", "undelivered mail", "mail delivery failed", "returned mail",
                   "delivery failure", "failure notice", "address not found", "message not delivered")  # fmt: skip
MONTHS = {m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august", "september",
                                      "october", "november", "december"), start=1)}  # fmt: skip
_MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_BACK = r"(?:until|till|back (?:on|in the office on)?|returning(?: on)?|return(?:ing)? to the office on|from)"
_DAY_MONTH = re.compile(rf"{_BACK}\s+(?:\w+day,?\s+)?(?:the\s+)?(\d{{1,2}})(?:st|nd|rd|th)?(?:\s+of)?\s+{_MONTH}", re.I)
_MONTH_DAY = re.compile(rf"{_BACK}\s+(?:\w+day,?\s+)?{_MONTH}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?", re.I)
_ISO = re.compile(rf"{_BACK}\s+(\d{{4}})-(\d{{2}})-(\d{{2}})", re.I)
_RECIPIENT = re.compile(r"(?:final-recipient:\s*rfc822;\s*|wasn't delivered to\s+|delivery to\s+|to the following recipient[s]?:\s*)<?([\w.+'-]+@[\w-]+(?:\.[\w-]+)+)", re.I)
_ADDRESS = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
_MESSAGE_ID = re.compile(r"message-id:\s*(<[^>\s]+>)", re.I)
LONGEST_PAUSE = timedelta(days=30)
COLLEAGUE_REPLIED = "Someone at their company replied"


def is_bounce(from_addr: str, subject: str) -> bool:
    """A delivery failure notice: from a mail system (mailer-daemon, postmaster, Exchange), never a person."""
    sender, title = (from_addr or "").lower(), (subject or "").lower()
    if sender.startswith(BOUNCE_SENDERS):
        return True
    return sender.startswith("microsoftexchange") and any(marker in title for marker in BOUNCE_SUBJECTS)


def is_auto_reply(subject: str, bulk_reason: str | None) -> bool:
    title = (subject or "").lower()
    return (bulk_reason or "") == "auto_reply" or any(marker in title for marker in AUTO_REPLY)


def return_date(text: str, today: date) -> date | None:
    """The day an out-of-office says they're back, if it says one clearly (otherwise the caller pauses a week)."""
    found: date | None = None
    if match := _ISO.search(text or ""):
        try:
            found = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            found = None
    else:
        for pattern, day_group, month_group in ((_DAY_MONTH, 1, 2), (_MONTH_DAY, 2, 1)):
            if match := pattern.search(text or ""):
                month = next((n for name, n in MONTHS.items() if name.startswith(match.group(month_group).lower()[:3])), None)
                try:
                    found = date(today.year, month, int(match.group(day_group))) if month else None
                except ValueError:
                    found = None
                if found and found < today:
                    found = found.replace(year=today.year + 1)
                break
    if found is None or found < today or found - today > LONGEST_PAUSE:
        return None
    return found


def bounced_addresses(body: str) -> list[str]:
    named = [m.group(1).lower() for m in _RECIPIENT.finditer(body or "")]
    return list(dict.fromkeys(named or [a.lower() for a in _ADDRESS.findall(body or "") if "mailer-daemon" not in a.lower()]))


def original_ids(in_reply_to: str | None, references: list[str] | None, body: str) -> list[str]:
    ids = [in_reply_to, *(references or []), *_MESSAGE_ID.findall(body or "")]
    return [i for i in dict.fromkeys(ids) if i]


async def _open(session: AsyncSession, contact_ids: list[uuid.UUID]) -> list[EnrollmentRecord]:
    if not contact_ids:
        return []
    return list((await session.scalars(select(EnrollmentRecord).where(
        EnrollmentRecord.contact_id.in_(contact_ids), EnrollmentRecord.status.in_(OPEN_ENROLLMENT)))).all())  # fmt: skip


async def mark_replied(session: AsyncSession, contact_id: uuid.UUID, *, at: datetime) -> None:
    """They wrote back and a reply agent is reading it, so the sequence only pauses: the reply is still on its enrolment (the tone read finds it there)."""
    for enrollment in await _open(session, [contact_id]):
        enrollment.replied_at = enrollment.replied_at or at


async def on_reply(session: AsyncSession, contact_id: uuid.UUID, *, at: datetime | None = None) -> int:
    """They replied: their sequence ends. People enrolled with them as one account pause; with "everyone at their company
    stops", their colleagues' sequences end too."""
    at = at or engine.now_utc()
    conf = await engine.settings(session)
    ended = 0
    for enrollment in await _open(session, [contact_id]):
        enrollment.replied_at = enrollment.replied_at or at
        await engine.end(session, enrollment, "replied", now=at)
        ended += 1
        sequence = await session.get(SequenceRecord, enrollment.sequence_id)
        scope = ((sequence.settings or {}) if sequence else {}).get("reply_scope") or conf.get("reply_scope")
        if enrollment.group_id:
            for sibling in (await session.scalars(select(EnrollmentRecord).where(
                    EnrollmentRecord.group_id == enrollment.group_id, EnrollmentRecord.status == "active"))).all():  # fmt: skip
                await engine.pause(session, sibling, until=None, reason=COLLEAGUE_REPLIED)
        if scope == "company":
            contact = await session.get(ProspectRecord, contact_id)
            colleagues = [] if contact is None or contact.company_id is None else list((await session.scalars(
                select(ProspectRecord.id).where(ProspectRecord.company_id == contact.company_id, ProspectRecord.id != contact_id))).all())  # fmt: skip
            for colleague in await _open(session, colleagues):
                await engine.end(session, colleague, "colleague_replied", now=at)
    return ended


async def on_auto_reply(session: AsyncSession, contact_id: uuid.UUID, *, back: date | None) -> int:
    """An out-of-office: hold their sequence until the day after they're back (a week when it doesn't say)."""
    now = engine.now_utc()
    until = datetime.combine(back + timedelta(days=1), time(0)) if back else now + timedelta(days=7)
    paused = 0
    for enrollment in await _open(session, [contact_id]):
        if enrollment.status == "active":
            await engine.pause(session, enrollment, until=until, reason=f"Out of office until {(back or until.date()):%d %b}")
            paused += 1
    return paused


async def on_bounce(session: AsyncSession, *, message_ids: list[str], addresses: list[str]) -> int:
    """An email of ours bounced: that run is marked, the address is marked bounced and their sequence stops."""
    now = engine.now_utc()
    runs = list((await session.scalars(select(RunRecord).where(RunRecord.message_id.in_(message_ids), RunRecord.kind == "email"))).all()) if message_ids else []
    contact_ids = set()
    for run in runs:
        run.status, run.bounced_at = "bounced", now
        enrollment = await session.get(EnrollmentRecord, run.enrollment_id)
        if enrollment is not None:
            contact_ids.add(enrollment.contact_id)
    if not runs and addresses:
        contact_ids |= set((await session.scalars(select(ProspectRecord.id).where(
            ProspectRecord.email.in_(addresses)))).all())  # fmt: skip
    for contact_id in contact_ids:
        contact = await session.get(ProspectRecord, contact_id)
        if contact is not None:
            contact.sequence_status, contact.email_status = "bounced", "bounced"
        for enrollment in await _open(session, [contact_id]):
            sequence = await session.get(SequenceRecord, enrollment.sequence_id)
            if sequence is None or not sequence.reviewed:
                await engine.end(session, enrollment, "bounced", now=now)
    return len(contact_ids)


async def our_contact_for(session: AsyncSession, thread_ids: list[str]) -> uuid.UUID | None:
    """The person a message answers, when it answers one of our sequence emails."""
    if not thread_ids:
        return None
    return await session.scalar(select(EnrollmentRecord.contact_id).join(RunRecord, RunRecord.enrollment_id == EnrollmentRecord.id)
                                .where(RunRecord.message_id.in_(thread_ids)).limit(1))  # fmt: skip
