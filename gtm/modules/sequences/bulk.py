"""Several people at once on a sequence's People tab: taken out, or moved to another sequence (Rakesh, 14 Nov 2026).

A move ends the old enrollment as taken out, never finished, and starts the person at step 1 of the other sequence with the same rep sending.
Anyone the other sequence won't take stays where they are, untouched. Nothing here changes a cap: in a reviewed campaign the moved people wait
for room like anyone new."""
from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, enroll, removal, rules
from gtm.modules.sequences.bulk_schemas import PeopleBulkIn, PeopleLeft, PeopleBulkResult, PeopleMoveIn
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.modules.sequences.schemas import EnrollCheck
from gtm.modules.sequences.service import get
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.platform import access_log
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable

TAKE_OUT, MOVE = "sequence.bulk_take_out", "sequence.bulk_move"
ALREADY_OUT = "They aren't in this sequence any more."
_Row = tuple[EnrollmentRecord, ProspectRecord, AccountRecord | None]


def _name(contact: ProspectRecord) -> str:
    return " ".join(p for p in (contact.first_name, contact.last_name) if p) or contact.email or "Prospect"


async def _picked(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, ids: list[uuid.UUID]) -> tuple[SequenceRecord, list[_Row], list[PeopleLeft]]:
    """The ticked people this person may change, and those they may not or who have already left."""
    if actor.impersonated_by:
        raise Unprocessable("You're viewing as someone else; switch back to change people's sequences.")
    sequence = await get(session, actor, sequence_id)
    found = (await session.execute(
        select(EnrollmentRecord, ProspectRecord, AccountRecord).join(ProspectRecord, ProspectRecord.id == EnrollmentRecord.contact_id)
        .outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
        .where(EnrollmentRecord.id.in_(list(dict.fromkeys(ids))), EnrollmentRecord.sequence_id == sequence.id).order_by(EnrollmentRecord.enrolled_at, EnrollmentRecord.id)
    )).all()  # fmt: skip
    rows: list[_Row] = []
    left: list[PeopleLeft] = []
    for enrollment, contact, account in found:
        if enrollment.status not in OPEN_ENROLLMENT:
            left.append(PeopleLeft(prospect_id=contact.id, name=_name(contact), reason=ALREADY_OUT))
        elif not removal.may_remove(actor, enrollment):  # whoever added them, the rep it sends as, or an admin (R3.2, 20 Nov 2026)
            left.append(PeopleLeft(prospect_id=contact.id, name=_name(contact), reason=(await removal.refusals(session, [enrollment]))[enrollment.id]))
        else:
            rows.append((enrollment, contact, account))
    return sequence, rows, left


async def take_out(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, body: PeopleBulkIn) -> PeopleBulkResult:
    sequence, rows, left = await _picked(session, actor, sequence_id, body.enrollment_ids)
    now = engine.now_utc()
    for enrollment, _contact, _account in rows:
        await engine.end(session, enrollment, "removed", now=now)
    if rows:
        await access_log.record(session, actor_id=actor.user_id, action=TAKE_OUT, summary=f"Took {len(rows)} people out of {sequence.name}", target_type="sequence", target_id=sequence.id,
                                detail={"enrollment_ids": [str(e.id) for e, _c, _a in rows]})  # fmt: skip
    await session.commit()
    return PeopleBulkResult(done=len(rows), left=left)


async def _target(session: AsyncSession, actor: Actor, source: SequenceRecord, to_sequence_id: uuid.UUID) -> SequenceRecord:
    if to_sequence_id == source.id:
        raise Unprocessable("They're already in this sequence. Pick another one.")
    target = await get(session, actor, to_sequence_id)
    if target.status != "active" or target.current_version_id is None:
        raise Unprocessable("That sequence isn't live. Publish it and set it live first.")
    if await enroll.closed_to_new_people(session, target):
        raise Unprocessable("That sequence sends on its own, so nobody new can join it. Copy it to make a reviewed one.")
    return target


async def _judged(session: AsyncSession, actor: Actor, target: SequenceRecord, rows: list[_Row], overriding: Collection[uuid.UUID] = ()) -> dict[uuid.UUID, rules.Check]:
    """What the other sequence says of each person, by the enrollment they'd leave. Checked per sender, as each person keeps theirs. ``overriding``: the
    people the mover chose to take past a blocker; only those who may override it get past (rules.checks decides, as when adding someone)."""
    conf = await engine.settings(session)
    emails = not target.reviewed and await enroll._sends_email(session, target.current_version_id)
    leaving = [e.id for e, _c, _a in rows]
    said: dict[uuid.UUID, rules.Check] = {}
    for sender in {e.sender_id for e, _c, _a in rows}:
        theirs = {c.id: e.id for e, c, _a in rows if e.sender_id == sender}
        for found in await rules.checks(session, actor_id=actor.user_id, is_admin=actor.is_admin, prospect_ids=list(theirs), emails=emails, settings=conf,
                                        reviewed=target.reviewed, role=actor.role, leaving=leaving, as_sender=sender, overriding=set(overriding) & set(theirs)):  # fmt: skip
            said[theirs[found.prospect_id]] = found
    return said


def _stays(contact: ProspectRecord, found: rules.Check) -> PeopleLeft:
    return PeopleLeft(prospect_id=contact.id, name=_name(contact), reason=found.reason or "They can't join that sequence.", blockers=found.blockers, also=found.also, can_override=found.can_override)


async def move_check(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, body: PeopleMoveIn) -> PeopleBulkResult:
    """Who would move and who would stay, before anything changes. Someone held by a judgement call says whether this person may move them past it."""
    source, rows, left = await _picked(session, actor, sequence_id, body.enrollment_ids)
    target = await _target(session, actor, source, body.to_sequence_id)
    said = await _judged(session, actor, target, rows, {one.prospect_id for one in body.overrides})
    left += [_stays(c, said[e.id]) for e, c, _a in rows if not said[e.id].ok]
    return PeopleBulkResult(done=sum(found.ok for found in said.values()), left=left, to_sequence=target.name)


async def move(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, body: PeopleMoveIn) -> PeopleBulkResult:
    source, rows, left = await _picked(session, actor, sequence_id, body.enrollment_ids)
    target = await _target(session, actor, source, body.to_sequence_id)
    reasons = {one.prospect_id: one.reason for one in body.overrides}
    said = await _judged(session, actor, target, rows, set(reasons))
    why = {enrollment_id for enrollment_id, found in said.items() if not found.ok}
    conf = await engine.settings(session)
    now = engine.now_utc()
    # People enrolled together who move together stay together: a reply from one still pauses the others.
    together = Counter(e.group_id for e, _c, _a in rows if e.group_id and e.id not in why)
    groups = {old: uuid.uuid4() for old, count in together.items() if count > 1}
    moved: list[tuple[uuid.UUID, uuid.UUID]] = []
    queued = 0
    for old, contact, account in rows:
        if old.id in why:
            left.append(_stays(contact, said[old.id]))
            continue
        try:
            # Both or neither: someone the other sequence can't start stays in this one as they were.
            async with session.begin_nested():
                await engine.end(session, old, "removed", now=now)
                await session.flush()
                new = await enroll.begin(session, target, contact, account, by=actor.user_id, sender=old.sender_id, conf=conf, group=groups.get(old.group_id), moved_from=old.id)
                if new.status == "active":
                    await engine.schedule_next(session, new, after=0, base=now, conf=conf)
                if (found := said[old.id]).overridden:  # moved past a blocker: who, what and why, on their timeline and in the access log, as when adding
                    item = EnrollCheck(prospect_id=contact.id, name=found.name, ok=True, reason=None, blockers=found.blockers, overridden=found.overridden)
                    await enroll._record_override(session, actor, target, new, item, reasons[contact.id])
        except IntegrityError:
            left.append(PeopleLeft(prospect_id=contact.id, name=_name(contact), reason="Their rep already has them in another sequence."))
            continue
        queued += new.status == "queued"
        moved.append((old.id, new.id))
    if moved:
        await access_log.record(session, actor_id=actor.user_id, action=MOVE, summary=f"Moved {len(moved)} people from {source.name} to {target.name}", target_type="sequence", target_id=source.id,
                                detail={"to_sequence_id": str(target.id), "moved": [{"from": str(old), "to": str(new)} for old, new in moved]})  # fmt: skip
    await session.commit()
    if moved:  # as after any enrolment: people with no phone, LinkedIn or email, told to the admins once a day for that campaign
        from gtm.modules.prospect_runs import missing_notice

        await missing_notice.after_enroll(session, target.id, engine.now_utc())
    return PeopleBulkResult(done=len(moved), queued=queued, left=left, to_sequence=target.name)
