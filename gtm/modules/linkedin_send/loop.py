"""The closed loop between the CRM page and the rep's Watchtower (12 Nov 2026).

The page makes an expectation for a LinkedIn step it is about to hand to the rep (Open link, Approve and open link, Mark sent) and tells Watchtower; Watchtower
acks the page, later says it saw the step happen, and the CRM confirms THAT step by the address it was told to look for. Each hop has a time here.
The existing reads (sweep, connections, observed, monitor) go on unchanged: an expectation that is never matched expires and the step settles as it always did.
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import events, seen as reads, tags, watching
from gtm.modules.linkedin_send.loop_schemas import Expectation, ExpectationAck, ExpectationAcked, ExpectationSeen, ExpectationState, OpenExpectation, OpenExpectations
from gtm.modules.linkedin_send.models_loop import LIVE, LinkedInExpectationRecord as _E
from gtm.modules.outreach import fit_hold
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.vocabulary import LINKEDIN_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.watchtower.matching import person_key, when
from gtm.platform.errors import NotFound, Unprocessable

log = logging.getLogger(__name__)
_d = OutreachDraftRecord
EXPIRES = {"connect": timedelta(hours=24), "message": timedelta(hours=72)}
ALREADY = "already_connected"
OVER = ("sent", "skipped", "discarded")
# What Watchtower saw, as the confirmation counts name it (the same words the existing read paths use).
CONFIRMED_AS = {"profile_flip": "observed", "pending_on_page": "observed", "sent_list": "sweep", "connections": "connections", "conversation": "monitor"}  # anything else (sales_nav_flip, sales_nav_pending, a newer word) counts as observed


def source_word(value: str) -> str:
    return re.sub(r"[^a-z_]", "", (value or "").lower())[:24] or "unknown"


class Refused(Exception):
    """A refusal Watchtower acts on: a plain code beside the status."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


def _view(row: _E) -> Expectation:
    return Expectation(id=row.id, draft_id=row.draft_id, kind=row.kind, address=row.address_key, created_at=row.created_at, expires_at=row.expires_at, status=row.status)  # type: ignore[arg-type]


async def create(session: AsyncSession, rep_id: uuid.UUID, draft_id: uuid.UUID, now: datetime) -> Expectation:
    """The rep's own open LinkedIn step, or the live expectation it already has. The address is the one the CRM holds for the person."""
    draft = await session.get(_d, draft_id, with_for_update=True)
    enrollment = await session.get(EnrollmentRecord, draft.enrollment_id) if draft is not None else None
    if draft is None or enrollment is None or enrollment.sender_id != rep_id or draft.channel not in LINKEDIN_CHANNELS:
        raise NotFound("That isn't one of your LinkedIn steps.")
    if draft.status in OVER or draft.linkedin_confirmed_at is not None:
        raise Unprocessable("It's already done.")
    contact = await session.get(ProspectRecord, draft.contact_id)
    address = person_key(contact.linkedin_url) if contact is not None else None
    if address and address.startswith("/sales/lead/"):
        address = address.split(",")[0]  # the lead id only, without the search suffix
    if not address:
        raise Unprocessable("There is no usable LinkedIn address on file for this person (no address).")
    kind = "connect" if draft.channel == "linkedin_connect" else "message"
    live = await session.scalar(select(_E).where(_E.draft_id == draft_id, _E.status.in_(LIVE)).with_for_update())
    if live is not None:
        if live.expires_at > now:
            live.address_key = address  # the rep may have fixed it since
            await session.commit()
            return _view(live)
        live.status = "expired"
        await session.flush()
    row = _E(id=uuid.uuid4(), draft_id=draft_id, rep_user_id=rep_id, kind=kind, address_key=address, status="sent", attempts=0, created_at=now, expires_at=now + EXPIRES[kind])
    try:
        async with session.begin_nested():
            session.add(row)
            await session.flush()
    except IntegrityError:  # a second click won the race: its expectation is the one
        row = await session.scalar(select(_E).where(_E.draft_id == draft_id, _E.status.in_(LIVE)))
        if row is None:
            raise
    await session.commit()
    return _view(row)


async def _mine(session: AsyncSession, rep_id: uuid.UUID, expectation_id: uuid.UUID) -> _E:
    row = await session.get(_E, expectation_id, with_for_update=True)
    if row is None or row.rep_user_id != rep_id:
        raise NotFound("That isn't one of your expectations.")
    return row


async def posted(session: AsyncSession, rep_id: uuid.UUID, expectation_id: uuid.UUID, now: datetime) -> None:
    """The page posted the message to the extension."""
    row = await _mine(session, rep_id, expectation_id)
    row.sent_at = row.sent_at or now
    await session.commit()


async def acked(session: AsyncSession, rep_id: uuid.UUID, expectation_id: uuid.UUID, body: ExpectationAcked, now: datetime) -> ExpectationState:
    """The extension answered the page. Never moves an expectation back from what it has since become."""
    row = await _mine(session, rep_id, expectation_id)
    row.acked_at = row.acked_at or now
    if row.status == "sent" or (row.status == "unreachable" and await session.scalar(select(_E.id).where(_E.draft_id == row.draft_id, _E.status.in_(LIVE)).limit(1)) is None):
        row.status = "acked"  # a late ack revives an unreachable one only when the step has no newer live expectation
    await session.commit()
    return ExpectationState(id=row.id, status=row.status)  # type: ignore[arg-type]


async def unreachable(session: AsyncSession, rep_id: uuid.UUID, expectation_id: uuid.UUID, now: datetime) -> ExpectationState:
    """No ack within 2 seconds. The step still settles by the old read paths."""
    row = await _mine(session, rep_id, expectation_id)
    if row.status == "sent" and row.acked_at is None:
        row.status = "unreachable"
    await session.commit()
    return ExpectationState(id=row.id, status=row.status)  # type: ignore[arg-type]


async def open_for(session: AsyncSession, rep_id: uuid.UUID, now: datetime) -> OpenExpectations:
    """The rep's live expectations, for Watchtower to rebuild its queue from."""
    await watching.heard(session, rep_id, now)
    rows = (await session.execute(select(_E).where(_E.rep_user_id == rep_id, _E.status.in_(LIVE), _E.expires_at > now).order_by(_E.created_at))).scalars().all()
    await session.commit()
    return OpenExpectations(items=[OpenExpectation(id=r.id, draft_id=r.draft_id, kind=r.kind, address=r.address_key, created_at=r.created_at, expires_at=r.expires_at) for r in rows])  # type: ignore[arg-type]


async def observed(session: AsyncSession, rep_id: uuid.UUID, expectation_id: uuid.UUID, body: ExpectationSeen, now: datetime) -> ExpectationAck:
    """Watchtower saw it: THAT step is confirmed through the same path every read uses, dated when it was seen. Idempotent: a second call answers already."""
    row = await session.get(_E, expectation_id, with_for_update=True)
    if row is None or row.rep_user_id != rep_id:
        raise Refused(404, "unknown_expectation", "That isn't one of this rep's expectations.")
    await watching.heard(session, rep_id, now)
    draft = await session.get(_d, row.draft_id, with_for_update=True)
    if draft is not None and draft.linkedin_confirmed_at is not None:
        row.status, row.confirmed_at = "confirmed", row.confirmed_at or draft.linkedin_confirmed_at
        await session.commit()
        return ExpectationAck(confirmed=True, status="already", draft_id=row.draft_id)
    if draft is not None and draft.status == "sent":  # settled some other way (the rep's word): nothing more to confirm
        if row.status in LIVE:
            row.status, row.closed_at = "closed", now
        await session.commit()
        return ExpectationAck(confirmed=True, status="already", draft_id=row.draft_id)
    if draft is None or draft.status in OVER:
        if row.status in LIVE:
            row.status, row.closed_at = "closed", now
        await session.commit()
        raise Refused(410, "step_gone", "That step is no longer open.")
    if row.status in ("expired", "closed", "confirmed") or row.expires_at <= now:
        if row.status in LIVE:
            row.status = "expired"
            await session.commit()
        raise Refused(410, "expired", "That expectation has expired.")
    already = source_word(body.source).startswith(ALREADY)  # they were connected before: the connect step is done, but the rep sent no invitation
    if already and row.kind != "connect":
        raise Refused(422, "not_connect", "Being connected only settles a connect step.")
    if await fit_hold.note_of(session, draft.enrollment_id):
        raise Refused(409, "held", "That step is held, so nothing is confirmed for it.")
    seen = min(when(body.observed_at, now), now)
    word = ALREADY if already else source_word(body.source)
    row.status, row.observed_at, row.observed_source, row.attempts = "observed", seen, word, (row.attempts or 0) + 1
    await session.flush()
    if already:
        await _already_connected(session, rep_id, draft, seen, now)
    else:
        await watching.confirm_draft(session, draft, rep_id, draft.contact_id, row.kind, CONFIRMED_AS.get(word, "observed"), seen, now)
    row.status, row.confirmed_at = "confirmed", now  # the hook did it in the database; this keeps the loaded row in step
    await session.commit()
    return ExpectationAck(confirmed=True, status="confirmed", draft_id=row.draft_id)


async def _already_connected(session: AsyncSession, rep_id: uuid.UUID, draft: OutreachDraftRecord, seen: datetime, now: datetime) -> None:
    """Any evidence of a connection means the connect step is done (12 Nov). Done as a connection the rep never asked for: no connect is counted (a connect touch already on file is
    reused), the person is marked connected for this rep, the read is kept for later steps, and the waiting message comes back as an accepted invitation brings it."""
    counted = await reads._counted(session, rep_id, draft.contact_id)
    await watching.confirm_draft(session, draft, rep_id, draft.contact_id, "connect", "observed", seen, now, counted_as=counted, count=False)
    draft.reason_code = tags.ALREADY_CODE  # the card's tag reads it: no invitation was sent from the CRM
    await reads.note(session, rep_id, draft.contact_id, reads.CONNECTED, seen.date(), "observed", now)
    contact = await session.get(ProspectRecord, draft.contact_id)
    if contact is not None:
        await events._accepted(session, contact, rep_id, seen, now)


async def closed(session: AsyncSession, rep_id: uuid.UUID, expectation_id: uuid.UUID, now: datetime) -> ExpectationState:
    """Watchtower dropped it. One it never confirmed is closed (so a new one can be made); expired and unreachable ones keep their word."""
    row = await _mine(session, rep_id, expectation_id)
    row.closed_at = row.closed_at or now
    if row.status not in ("expired", "unreachable"):
        row.status = "closed"
    await session.commit()
    return ExpectationState(id=row.id, status=row.status)  # type: ignore[arg-type]


async def sweep(session: AsyncSession, now: datetime) -> int:
    """Each minute: a live expectation whose step was confirmed by any path is confirmed, one whose step is gone or settled another way is closed,
    and one never matched expires (connect 24 h, message 72 h after it was made). Never raises: the minute's other work goes on."""
    try:
        async with session.begin_nested():
            changed = await _sweep(session, now)
    except Exception:  # noqa: BLE001
        log.exception("couldn't keep the LinkedIn expectations")
        return 0
    if changed:
        await session.commit()
    return changed


async def _sweep(session: AsyncSession, now: datetime) -> int:
    rows = (await session.execute(
        select(_E, _d.status, _d.linkedin_confirmed_at).outerjoin(_d, _d.id == _E.draft_id).where(_E.status.in_(LIVE))
    )).all()  # fmt: skip
    changed = 0
    for row, draft_status, confirmed in rows:
        if confirmed is not None:
            row.status, row.confirmed_at = "confirmed", row.confirmed_at or confirmed
        elif draft_status is None or draft_status in OVER:
            row.status, row.closed_at = "closed", now
        elif row.expires_at <= now:
            row.status = "expired"
        else:
            continue
        changed += 1
    return changed


__all__ = ["create", "posted", "acked", "unreachable", "open_for", "observed", "closed", "sweep", "Refused"]
