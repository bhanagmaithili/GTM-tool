"""Checking an address before it's sent to (spec 38.2 and 38.3): the Contact Fixer looks it up, and the rep decides what to do with the answer.

Nothing here sends. A check costs one MoltSets lookup, so one address is checked at most once in 90 days, unless it bounces.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.vocabulary import BOUNCE_HOLD, ELSEWHERE_HOLD, GRADE_HOLD
from gtm.modules.prospect_runs import email_doubts as doubts
from gtm.modules.prospect_runs import domain_fit, email_views, queueing
from gtm.modules.prospect_runs.email_schemas import EmailCheck, FlaggedPeople, FlaggedPerson, FlaggedStarted
from gtm.modules.prospect_runs.vocabulary import EMAIL_GRADES, VERIFY_EMAIL
from gtm.modules.prospects.commands import email_taken, is_email, mark_provenance
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, rules
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.account_check import real_domains
from gtm.platform import view_as
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable

# No limit on how many (Rakesh, 14 Nov): everyone flagged is checked, a batch at a time so the lookups don't all start in one minute.
BATCH = 50
BATCH_EVERY = timedelta(minutes=3)
LISTED = 50
_e = EnrollmentRecord
_VERDICTS = frozenset({doubts.VERIFIED, doubts.DIFFERENT, doubts.MOVED, doubts.UNVERIFIED})
_HELD_BY_THE_ADDRESS = (BOUNCE_HOLD, ELSEWHERE_HOLD, GRADE_HOLD)
_BOUNCE_BEATS_IT = "The lookup found it, but it bounced before, and a real bounce counts for more."


def _text(value: Any) -> str | None:
    text = str(value).strip() if isinstance(value, str) else ""
    return text or None


async def _account_of(session: AsyncSession, contact: ProspectRecord) -> AccountRecord | None:
    return await session.get(AccountRecord, contact.company_id) if contact.company_id else None


async def _person(session: AsyncSession, actor: Actor, contact_id: uuid.UUID) -> tuple[ProspectRecord, AccountRecord | None]:
    """Admins, their AE or SDR, or whoever sends their campaign."""
    if actor.impersonated_by:
        raise Forbidden("You're viewing as someone else, so switch back to do this.")
    contact = await session.get(ProspectRecord, contact_id)
    if contact is None:
        raise NotFound("This prospect doesn't exist or was deleted.")
    account = await _account_of(session, contact)
    if rules.may_enroll(actor.user_id, actor.is_admin, *await rules.owners_here(session, contact, account)):
        return contact, account
    sends = await session.scalar(select(_e.id).where(_e.contact_id == contact.id, _e.status.in_(OPEN_ENROLLMENT), _e.sender_id == actor.user_id).limit(1))
    if sends is None:
        raise Forbidden("Only their AE or SDR, whoever sends their campaign, or an admin can do this.")
    return contact, account


async def view(session: AsyncSession, actor: Actor, contact_id: uuid.UUID, now: datetime) -> EmailCheck:
    contact, account = await _person(session, actor, contact_id)
    return await email_views.for_person(session, contact, account, now, actor.user_id)


async def _line_up(session: AsyncSession, actor: Actor, contact: ProspectRecord, now: datetime, *, due: datetime | None = None, extra: dict[str, str] | None = None, by: uuid.UUID | None = None) -> StudioRunRecord | None:
    """One run for one person's address. None if it's already being checked."""
    last = (await email_views.last_runs(session, [contact.id])).get(contact.id)
    if last is not None and email_views.running_too_long(last, now):
        last.status, last.ended_at, last.error = "no_result", now, "The check didn't finish in time."
        await session.flush()
    slot = await queueing.usable_slot(session, VERIFY_EMAIL)
    if slot is None:
        raise Conflict("The Contact Fixer isn't switched on. An admin can set it up in Settings → Agents & Workflows.")
    run = await queueing.queue_run(session, slot, contact.company_id, VERIFY_EMAIL, now, contact_id=contact.id, started_by=by or actor.user_id, due=due, extra=extra)
    if run is not None:
        run.request = {**run.request, "email": (contact.email or "").strip()}
    return run


async def start(session: AsyncSession, actor: Actor, contact_id: uuid.UUID, now: datetime) -> StudioRunRecord | None:
    """Line up a check, for the caller to start straight away. None when there's nothing to look up: it's going, or it was checked lately."""
    contact, _ = await _person(session, actor, contact_id)
    if "@" not in doubts.address_of(contact):
        raise Unprocessable("They don't have an email address to check.")
    if contact.company_id is None:
        raise Unprocessable("They aren't on an account yet, so there's nothing to check their address against.")
    if doubts.recent(contact, now) is not None:
        return None
    run = await _line_up(session, actor, contact, now)
    await session.commit()
    return run


async def payload(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    """What the Contact Fixer is told (spec 38.2)."""
    request = run.request or {}
    contact = await session.get(ProspectRecord, uuid.UUID(str(request.get("contact_id"))))
    company = await session.get(AccountRecord, uuid.UUID(str(request.get("company_id"))))
    if contact is None or company is None or company.deleted_at is not None:
        raise StudioError("That person or their account was deleted before the check started.")
    moved = (await email_views.moved_at(session, [contact.id])).get(contact.id)
    fit = await domain_fit.lookup(session, [company.id])
    return {
        "mode": VERIFY_EMAIL, "contact_id": str(contact.id), "company_id": str(company.id), "first_name": contact.first_name, "last_name": contact.last_name, "title": contact.title, "email": request.get("email") or contact.email, "linkedin_url": contact.linkedin_url, "company_name": company.name, "domain": company.domain,
        "account_domains": sorted(real_domains(company.domain, company.additional_domains)), "doubt_reasons": doubts.doubts_of(contact, company.domain, company.additional_domains, moved_at=moved, now=now, accepted=fit.aliases(company.id), ai_reasons=fit.reasons(company.id)),
    }  # fmt: skip


def _keep(contact: ProspectRecord, **values: Any) -> None:
    data = dict(contact.enrichment_data or {})
    data[doubts.CHECK_KEY] = {**(data.get(doubts.CHECK_KEY) if isinstance(data.get(doubts.CHECK_KEY), dict) else {}), **values}
    contact.enrichment_data = data


def _forget_left(contact: ProspectRecord) -> None:
    """Their address is confirmed at the account, so whatever said they'd gone doesn't stand."""
    data = dict(contact.enrichment_data or {})
    block = data.get(doubts.PROSPECTING_KEY)
    if isinstance(block, dict) and "left_company_suspected" in block:
        data[doubts.PROSPECTING_KEY] = {name: value for name, value in block.items() if name not in ("left_company_suspected", "email_other_company")}
        contact.enrichment_data = data


def _take_good_address(contact: ProspectRecord, grade: str | None, now: datetime) -> None:
    contact.email_status, contact.email_verified, contact.updated_at = "valid", True, now
    contact.email_grade = grade or contact.email_grade
    _forget_left(contact)


def read_verdict(output: dict[str, Any], contact: ProspectRecord, checked: str) -> tuple[str, str | None]:
    """The verdict and any new address, once they've been checked against what's on file. A real bounce beats a lookup that says the address is fine."""
    verdict = output.get("verdict") if output.get("verdict") in _VERDICTS else doubts.UNVERIFIED
    suggested = _text(output.get("suggested_email"))
    if verdict == doubts.VERIFIED and doubts.is_bounced(contact):
        return doubts.UNVERIFIED, None
    if verdict == doubts.DIFFERENT and (not suggested or not is_email(suggested) or suggested.lower() == checked.strip().lower()):
        return doubts.UNVERIFIED, None
    return verdict, suggested if verdict == doubts.DIFFERENT else None


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime) -> None:
    """End a check, and keep what it found against the address it looked up. If the address has changed since, there's nothing to keep."""
    request = run.request or {}
    contact = await session.get(ProspectRecord, uuid.UUID(str(request.get("contact_id"))))
    checked = str(request.get("email") or "")
    if contact is not None and output and status == "succeeded" and run.ingested_at is None and checked.strip().lower() == doubts.address_of(contact):
        verdict, suggested = read_verdict(output, contact, checked)
        grade = output.get("email_grade") if output.get("email_grade") in EMAIL_GRADES else None
        note = _BOUNCE_BEATS_IT if output.get("verdict") == doubts.VERIFIED and verdict != doubts.VERIFIED else _text(output.get("note"))
        _keep(contact, email=checked.strip(), verdict=verdict, checked_at=now.isoformat(), grade=grade, suggested_email=suggested, note=note, decision=None, status_then=contact.email_status)
        if verdict == doubts.VERIFIED:
            _take_good_address(contact, grade, now)
            await _release_held(session, contact.id, now)
        run.ingested_at = now
        run.counts = {**(run.counts or {}), "mode": VERIFY_EMAIL, "verdict": verdict}
    run.status, run.ended_at, run.error = status, now, error


async def _release_held(session: AsyncSession, contact_id: uuid.UUID, now: datetime) -> None:
    """What the address held back can be read again."""
    d = OutreachDraftRecord
    await session.execute(update(d).where(d.contact_id == contact_id, d.status == "held", d.hold_reason.in_(_HELD_BY_THE_ADDRESS)).values(status="draft", hold_reason=None, updated_at=now))


def _saved(contact: ProspectRecord, *verdicts: str) -> doubts.SavedCheck:
    check = doubts.saved_check(contact)
    if check is None or check.verdict not in verdicts:
        raise Unprocessable("That check has changed. Look at the card again.")
    return check


async def _answered(session: AsyncSession, contact: ProspectRecord, account: AccountRecord | None, actor: Actor, now: datetime) -> EmailCheck:
    await session.flush()
    answer = await email_views.for_person(session, contact, account, now, actor.user_id)
    await session.commit()
    return answer


async def use_suggested(session: AsyncSession, actor: Actor, contact_id: uuid.UUID, now: datetime) -> EmailCheck:
    """The address the check found becomes theirs, and every draft goes to it, as a send always reads the address on file."""
    contact, account = await _person(session, actor, contact_id)
    check = _saved(contact, doubts.DIFFERENT)
    if not check.suggested_email or check.decision is not None:
        raise Unprocessable("That check has changed. Look at the card again.")
    if await email_taken(session, check.suggested_email, except_id=contact.id):
        raise Conflict("Another prospect already has that address.")
    await bind_actor(session, actor.user_id)
    previous = contact.email
    contact.email, contact.email_source = check.suggested_email, "moltsets"
    contact.sequence_status = None if (contact.sequence_status or "").lower() == "bounced" else contact.sequence_status
    contact.instantly_status = None if (contact.instantly_status or "").lower() == "bounced" else contact.instantly_status
    _take_good_address(contact, check.grade, now)
    mark_provenance(contact, ["email"], "manual", actor.user_id)
    _keep(contact, email=check.suggested_email, verdict=doubts.VERIFIED, suggested_email=None, status_then="valid", previous_email=previous)
    contact.version = (contact.version or 0) + 1
    await _release_held(session, contact.id, now)
    return await _answered(session, contact, account, actor, now)


async def keep_old(session: AsyncSession, actor: Actor, contact_id: uuid.UUID, now: datetime) -> EmailCheck:
    contact, account = await _person(session, actor, contact_id)
    _saved(contact, doubts.DIFFERENT)
    _keep(contact, decision=doubts.KEPT_OLD)
    return await _answered(session, contact, account, actor, now)


async def send_anyway(session: AsyncSession, actor: Actor, contact_id: uuid.UUID, now: datetime) -> EmailCheck:
    """The check couldn't settle it, and the rep has decided. Their approval still sends it. Nobody can decide past a bounce."""
    contact, account = await _person(session, actor, contact_id)
    _saved(contact, doubts.MOVED, doubts.UNVERIFIED)
    if doubts.is_bounced(contact):
        raise Unprocessable("This address bounced, so it can't be sent to.")
    _keep(contact, decision=doubts.SEND_ANYWAY, decided_by=str(actor.user_id))
    await _release_held(session, contact.id, now)
    return await _answered(session, contact, account, actor, now)


async def skip_person(session: AsyncSession, actor: Actor, contact_id: uuid.UUID, now: datetime) -> EmailCheck:
    """They've moved, so their campaign ends. Everything still waiting for them goes with it."""
    contact, account = await _person(session, actor, contact_id)
    _saved(contact, doubts.MOVED)
    for enrollment in (await session.scalars(select(_e).where(_e.contact_id == contact.id, _e.status.in_(OPEN_ENROLLMENT)))).all():
        await engine.end(session, enrollment, "moved", now=now)
    return await _answered(session, contact, account, actor, now)


async def _flagged_in(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, now: datetime) -> list[tuple[ProspectRecord, str]]:
    """Who in this campaign has an address that looks wrong and hasn't been checked lately, among those this person looks after."""
    if await session.get(SequenceRecord, sequence_id) is None:
        raise NotFound("No such sequence.")
    rows = (await session.execute(
        select(ProspectRecord, AccountRecord, _e.sender_id).join(_e, _e.contact_id == ProspectRecord.id).outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
        .where(_e.sequence_id == sequence_id, _e.status.in_(OPEN_ENROLLMENT), ProspectRecord.company_id.is_not(None), ProspectRecord.email.is_not(None)).order_by(_e.enrolled_at)
    )).all()  # fmt: skip
    mine = [(contact, account) for contact, account, sender in rows if sender == actor.user_id or rules.may_enroll(actor.user_id, actor.is_admin, contact, account)]
    states = await email_views.for_people(session, mine, actor.user_id, now)
    found = []
    for contact, _ in mine:
        state = states[contact.id]
        if state.doubts and state.can_check:
            found.append((contact, state.doubts[0]))
    return found


async def flagged(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, now: datetime) -> FlaggedPeople:
    found = await _flagged_in(session, actor, sequence_id, now)
    of, going = await email_views.progress(session, sequence_id, now)
    return FlaggedPeople(total=len(found), people=[FlaggedPerson(id=contact.id, name=contact.name, reason=reason) for contact, reason in found[:LISTED]], checking=going, checked=of - going, of=of)


async def check_flagged(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, now: datetime) -> FlaggedStarted:
    """Everyone flagged, with no limit: 50 now and each further 50 a few minutes later. The tick starts them, and each result lands on its card.
    An admin viewing as a rep can press it for that rep's people (Rakesh, 14 Nov): it changes no campaign, and the lookups are in the admin's name."""
    flagged_now = await _flagged_in(session, actor, sequence_id, now)
    # While the AI domain check is on, nobody whose company and domain pair it has still to answer costs a lookup: the answer may clear the flag.
    accounts = {a.id: a for a in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_({c.company_id for c, _ in flagged_now})))).all()} if flagged_now else {}
    held = await domain_fit.waiting(session, [(c, accounts.get(c.company_id)) for c, _ in flagged_now], now)
    found = [(contact, reason) for contact, reason in flagged_now if contact.id not in held]
    by, _, _ = await view_as.real_person(session, actor)
    tag = {"flagged_sequence": str(sequence_id), "flagged_job": uuid.uuid4().hex}
    started = 0
    for place, (contact, _) in enumerate(found):
        started += await _line_up(session, actor, contact, now, due=now + BATCH_EVERY * (place // BATCH), extra=tag, by=by) is not None
    if started:
        await view_as.note_lookup(session, actor, "validate_flagged_emails", f"Started {started} email checks", target_type="sequence", target_id=sequence_id)
    await session.commit()
    return FlaggedStarted(started=started, batches=-(-started // BATCH), waiting_for_ai=len(held))

