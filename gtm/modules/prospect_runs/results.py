"""Taking in what the prospecting workflow found (spec 20.4 and 20.5).

The rules that matter: one record per person, however they're found. A person's edit is never overwritten; what Studio
thinks instead is kept beside it for someone to check. And someone who said no, or was turned down, stays out.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from zoneinfo import available_timezones

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.enrichment import hooks as enrichment_hooks
from gtm.modules.notifications import events as notification_events
from gtm.modules.prospect_runs import email_check, readiness
from gtm.modules.prospect_runs.payload import is_suppressed
from gtm.modules.prospect_runs.vocabulary import ACCOUNT_MODES, BUYING_ROLES, CONFLICTS_KEY, EMAIL_GRADES, PERSONA_MATCHES, PHONE_TYPES, PROSPECTING_KEY, SENDABLE_GRADES, STUDIO_SOURCE, VERIFY_EMAIL, WRITTEN_KEY
from gtm.modules.prospects.commands import ENRICHMENT_SOURCES, email_taken, is_email, mark_provenance, normalize_linkedin, refresh_derived, same_linkedin
from gtm.modules.prospects import zone_trust
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.service import provenance_of
from gtm.modules.sequences.rules import EMAIL_ELSEWHERE
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.names import normalize_name
from gtm.modules.watchtower.matching import person_key
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord

_p = ProspectRecord


@dataclass
class Tally:
    created: int = 0
    updated: int = 0
    kept: int = 0
    to_review: int = 0
    suppressed: int = 0
    elsewhere: int = 0
    left_company: int = 0
    conflicts: int = 0
    skipped: list[dict[str, Any]] = field(default_factory=list)


# Studio says why it came back with no address; "unknown" would lose that.
NO_EMAIL_REASONS = frozenset({"not_found", "cut_off", "unsupported_linkedin", "lookup_skip"})
# email_status is 12 characters wide: a reason longer than that is stored under its short name (11 Nov: "unsupported_linkedin" lost a whole Seyfor result to a failed INSERT).
STORED_AS = {"unsupported_linkedin": "bad_li_link"}


def _text(value: Any) -> str | None:
    text = str(value).strip() if isinstance(value, (str, int, float)) else ""
    return text or None


def _when(value: Any) -> datetime | None:
    text = _text(value)
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.astimezone(timezone.utc).replace(tzinfo=None) if moment.tzinfo else moment


def _one_of(value: Any, allowed: Any) -> str | None:
    text = _text(value)
    return text if text in allowed else None


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def _name_of(first: str | None, last: str | None) -> str:
    return normalize_name(f"{first or ''} {last or ''}")


def _at_another_company(item: dict[str, Any]) -> bool:
    return _text(item.get("email_status")) == "other_company" or item.get("left_company_suspected") is True


def _note_prospecting(contact: ProspectRecord, **values: Any) -> None:
    """What prospecting found that has no column of its own. None takes a value away."""
    data = dict(contact.enrichment_data or {})
    block = data.get(PROSPECTING_KEY) if isinstance(data.get(PROSPECTING_KEY), dict) else {}
    data[PROSPECTING_KEY] = {name: value for name, value in {**block, **values}.items() if value is not None}
    contact.enrichment_data = data


def _hold_elsewhere(contact: ProspectRecord, item: dict[str, Any], *, keep_ready: bool) -> None:
    """Their email is at another company, so they may have left: nothing goes to it, and a person looks. Studio says
    other_company, stored in a word that fits the column. Calls and LinkedIn can still reach them."""
    if contact.email_status != "bounced":
        contact.email_status = EMAIL_ELSEWHERE
    contact.email_verified = False
    _note_prospecting(contact, left_company_suspected=True, email_other_company=_text(item.get("email_other_company")) or _text(item.get("email")))
    if contact.prospect_status in (None, "pending_review", "ready") and not keep_ready:
        contact.prospect_status = "pending_review"


async def _find(session: AsyncSession, item: dict[str, Any], company_people: list[ProspectRecord], target: uuid.UUID | None) -> ProspectRecord | None:
    """The record this person already has: by ID if Studio knows it, then LinkedIn, then email, then name at this company."""
    wanted = target or _uuid(item.get("contact_id"))
    if wanted:
        found = await session.get(_p, wanted)
        if found is not None:
            return found
    key = person_key(_text(item.get("linkedin_url")))
    if key and key.startswith("/in/"):
        for candidate in (await session.scalars(select(_p).where(func.lower(_p.linkedin_url).contains(key, autoescape=True)).limit(20))).all():
            if person_key(candidate.linkedin_url) == key:
                return candidate
    email = _text(item.get("email"))
    if email:
        found = await session.scalar(select(_p).where(func.lower(_p.email) == email.lower()).limit(1))
        if found is not None:
            return found
    name = _name_of(item.get("first_name"), item.get("last_name"))
    return next((person for person in company_people if name and _name_of(person.first_name, person.last_name) == name), None)


async def _new_contact(session: AsyncSession, company: AccountRecord, item: dict[str, Any], now: datetime) -> ProspectRecord | None:
    first = _text(item.get("first_name"))
    if not first:
        return None
    owners = {user.id: user for user in (await session.scalars(select(UserRecord).where(UserRecord.id.in_([i for i in (company.assigned_to_id, company.sdr_id) if i])))).all()}
    contact = _p(
        id=uuid.uuid4(), company_id=company.id, first_name=first, last_name="", events=[], email_open_count=0, email_click_count=0, assigned_to_id=company.assigned_to_id,
        assigned_rep_email=owners[company.assigned_to_id].email if company.assigned_to_id in owners else None, sdr_id=company.sdr_id, sdr_name=owners[company.sdr_id].name if company.sdr_id in owners else None,
        sdr_assigned_at=now if company.sdr_id else None, enrichment_data={"source": "studio_prospecting"}, enriched_at=now, created_at=now, updated_at=now, version=1, do_not_contact=False, email_status="unknown", phone_status="unknown",
    )  # fmt: skip
    session.add(contact)
    return contact


async def _take_owners(session: AsyncSession, contact: ProspectRecord, company: AccountRecord, now: datetime) -> None:
    """The account's owners become theirs; a slot the account has empty leaves theirs as it is."""
    owners = {user.id: user for user in (await session.scalars(select(UserRecord).where(UserRecord.id.in_([i for i in (company.assigned_to_id, company.sdr_id) if i])))).all()}
    if company.assigned_to_id in owners and contact.assigned_to_id != company.assigned_to_id:
        contact.assigned_to_id, contact.assigned_rep_email = company.assigned_to_id, owners[company.assigned_to_id].email
    if company.sdr_id in owners and contact.sdr_id != company.sdr_id:
        contact.sdr_id, contact.sdr_name, contact.sdr_assigned_at = company.sdr_id, owners[company.sdr_id].name, now


class _Fields:
    """One person's fields as this run writes them, keeping count of what a person has already set."""

    def __init__(self, contact: ProspectRecord, run_id: uuid.UUID, now: datetime) -> None:
        data = contact.enrichment_data if isinstance(contact.enrichment_data, dict) else {}
        self.contact, self.run_id, self.now = contact, run_id, now
        self.marks = provenance_of(contact)
        self.written = dict(data.get(WRITTEN_KEY) or {})
        self.conflicts = dict(data.get(CONFLICTS_KEY) or {})
        self.changed: set[str] = set()

    def _ours(self, name: str, current: Any) -> bool:
        mark = self.marks.get(name)
        if mark is None or mark.source not in ENRICHMENT_SOURCES:
            return False
        return name not in self.written or self.written[name] == current

    def disagree(self, name: str, current: Any, value: Any) -> None:
        self.conflicts[name] = {"ours": current, "studio": value, "run_id": str(self.run_id), "at": self.now.isoformat()}

    def take(self, name: str, value: Any) -> bool:
        """True when the record now says this. A value someone chose stays, and Studio's goes beside it."""
        if value in (None, ""):
            return False
        current = getattr(self.contact, name)
        if current == value or (name == "linkedin_url" and same_linkedin(current, value)):
            # The same value, or the same profile written another way: nothing changes.
            self.conflicts.pop(name, None)
            return True
        if current not in (None, "") and not self._ours(name, current):
            self.disagree(name, current, value)
            return False
        setattr(self.contact, name, value)
        self.written[name] = value
        self.conflicts.pop(name, None)
        self.changed.add(name)
        return True

    def save(self) -> None:
        mark_provenance(self.contact, sorted(self.changed), STUDIO_SOURCE)
        data = dict(self.contact.enrichment_data or {})
        data[WRITTEN_KEY], data[CONFLICTS_KEY] = self.written, self.conflicts
        self.contact.enrichment_data = data


async def _write_person(session: AsyncSession, fields: _Fields, item: dict[str, Any]) -> None:
    contact = fields.contact
    for name in ("first_name", "last_name", "title", "seniority"):
        fields.take(name, _text(item.get(name)))
    try:
        fields.take("linkedin_url", normalize_linkedin(_text(item.get("linkedin_url"))))
    except Unprocessable:
        pass
    timezone_name = _text(item.get("timezone"))
    if timezone_name in available_timezones() and fields.take("timezone", timezone_name) and "timezone" in fields.changed:
        # Spec 53.6 F: Studio's zone is verified when it came with a city ("Austin, TX"), else inferred.
        place = _text(item.get("location")) or ""
        contact.timezone_source = zone_trust.VERIFIED if "," in place else zone_trust.INFERRED

    email, grade = _text(item.get("email")), _one_of(item.get("email_grade"), EMAIL_GRADES)
    # An address at another company never becomes theirs. It's kept beside the record for whoever reviews them.
    if email and is_email(email) and not _at_another_company(item):
        if contact.email != email and await email_taken(session, email, except_id=contact.id):
            fields.disagree("email", contact.email, email)
        elif fields.take("email", email):
            # No grade counts as B, so what Studio found without grading gets a C, and what it only passed back keeps its own.
            contact.email_grade = grade or ("C" if "email" in fields.changed else contact.email_grade)
            contact.email_source = _text(item.get("email_source"))
            if "email" in fields.changed or contact.email_status != "bounced":
                contact.email_status = "valid" if grade in SENDABLE_GRADES else "unknown"
                contact.email_verified = grade in SENDABLE_GRADES
    elif not contact.email and _text(item.get("email_status")) in NO_EMAIL_REASONS:
        contact.email_status = STORED_AS.get(_text(item.get("email_status")) or "", _text(item.get("email_status")))
    phone = _text(item.get("phone"))
    if phone and fields.take("phone", phone):
        contact.phone_type, contact.phone_source = _one_of(item.get("phone_type"), PHONE_TYPES), _text(item.get("phone_source"))
        if "phone" in fields.changed:
            contact.phone_status = "unknown"
    location = _text(item.get("location"))
    if location:
        _note_prospecting(contact, location=location)


def _flagged(contact: ProspectRecord) -> bool:
    data = contact.enrichment_data if isinstance(contact.enrichment_data, dict) else {}
    block = data.get(PROSPECTING_KEY)
    return isinstance(block, dict) and "left_company_suspected" in block


def _write_findings(fields: _Fields, item: dict[str, Any], run_id: uuid.UUID, now: datetime, retry_by: uuid.UUID | None = None) -> None:
    contact = fields.contact
    fields.take("buying_role", _one_of(item.get("buying_role"), BUYING_ROLES))
    match = _one_of(item.get("persona_match"), PERSONA_MATCHES)
    contact.persona_match = match or contact.persona_match
    rank = item.get("rank")
    contact.rank = rank if isinstance(rank, int) else contact.rank
    contact.why_this_person = _text(item.get("why_this_person")) or contact.why_this_person
    contact.evidence_url = _text(item.get("evidence_url")) or contact.evidence_url
    contact.role_verified_at = _when(item.get("role_verified_at")) or contact.role_verified_at
    contact.prospected_at, contact.prospect_run_id, contact.updated_at = now, run_id, now
    # Someone who approved them after this was flagged has decided.
    approved_anyway = contact.prospect_status == "ready" and contact.email_status == EMAIL_ELSEWHERE
    # What someone decided stands. Core is ready; anything else waits for a person.
    if retry_by is not None:
        # A rep's Retry prospecting (spec 51.3): what it finds waits for that rep, whatever the role, and never goes back
        # to Annie. Someone already decided stays decided, rejected included.
        if contact.prospect_status in (None, "pending_review"):
            contact.prospect_status, contact.review_owner_id = "pending_review", retry_by
    elif contact.prospect_status in (None, "pending_review"):
        contact.prospect_status = "ready" if contact.persona_match == "core" else "pending_review"
    elif contact.prospect_status == "rejected" and not is_suppressed(contact, now.date()):
        contact.prospect_status, contact.prospect_suppressed_until = "pending_review", None
    if _at_another_company(item):
        _hold_elsewhere(contact, item, keep_ready=approved_anyway)
    elif contact.email_status != EMAIL_ELSEWHERE and _flagged(contact):
        _note_prospecting(contact, left_company_suspected=None, email_other_company=None)


async def apply(session: AsyncSession, run: StudioRunRecord, company: AccountRecord, output: dict[str, Any], now: datetime) -> Tally:
    tally = Tally()
    request = run.request or {}
    raw = output.get("contacts")
    items = [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
    target = _uuid(request.get("contact_id")) if request.get("mode") == "fix_contact" else None
    retry_by = _uuid(request.get("retry_by"))
    people = list((await session.scalars(select(_p).where(_p.company_id == company.id))).all())
    for item in items:
        label = _text(item.get("linkedin_url")) or _text(item.get("email")) or _name_of(item.get("first_name"), item.get("last_name"))
        contact = await _find(session, item, people, target)
        if contact is not None and contact.company_id not in (None, company.id):
            tally.elsewhere += 1
            tally.skipped.append({"person": label, "reason": "Already in the CRM at another account"})
            continue
        if contact is not None and is_suppressed(contact, now.date()):
            tally.suppressed += 1
            tally.skipped.append({"person": label, "reason": "Do not contact, or rejected"})
            continue
        created = contact is None
        contact = contact or await _new_contact(session, company, item, now)
        if contact is None:
            tally.skipped.append({"person": label, "reason": "No name"})
            continue
        if not created and contact.company_id != company.id:
            # Someone found here who wasn't linked to this account yet: they take its owners (Rakesh, 4 Nov).
            await _take_owners(session, contact, company, now)
        contact.company_id = company.id
        fields = _Fields(contact, run.id, now)
        if item.get("action") != "keep" or created:
            await _write_person(session, fields, item)
        _write_findings(fields, item, run.id, now, retry_by)
        changed = set(fields.changed)
        fields.save()
        refresh_derived(contact, company, changed, explicit_timezone="timezone" in changed)
        if created:
            people.append(contact)
            tally.created += 1
        elif changed:
            contact.version = (contact.version or 0) + 1
            tally.updated += 1
        else:
            tally.kept += 1
        tally.to_review += contact.prospect_status == "pending_review"
        tally.left_company += _at_another_company(item)
        tally.conflicts += len(fields.conflicts)
        await session.flush()
    return tally


async def settle(session: AsyncSession, run: StudioRunRecord, company: AccountRecord, output: dict[str, Any] | None, now: datetime, *, tell: bool = True) -> None:
    company.prospected_at, company.prospect_state, company.prospect_error = now, "done", None
    output = output or {}
    company.prospect_missing_roles = output.get("missing_roles") if isinstance(output.get("missing_roles"), list) else []
    company.prospect_notes = _text(output.get("notes"))
    state = (await readiness.for_companies(session, [company.id]))[company.id]
    run.counts = {**(run.counts or {}), "ready": state.ready, "pending": state.pending, "thin": not state.complete}
    if not state.complete and tell:
        await notification_events.contacts_thin(session, run.section or "sales", company.id, company.name, state.ready, state.pending, state.missing, company.prospect_notes, now)


def own_entry(output: dict[str, Any] | None, company_id: object) -> dict[str, Any] | None:
    """Studio may answer one account the way it answers a batch: that account's entry in an accounts list."""
    if isinstance(output, dict) and "contacts" not in output and isinstance(output.get("accounts"), list):
        return next((item for item in output["accounts"] if isinstance(item, dict) and str(item.get("company_id")) == str(company_id)), output)
    return output


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """End a run and take in its results, once."""
    request = run.request or {}
    if request.get("mode") == VERIFY_EMAIL:
        await email_check.finish(session, run, status=status, output=output, error=error, now=now)
        return
    company = await session.get(AccountRecord, _uuid(request.get("company_id")))
    output = own_entry(output, request.get("company_id"))
    tally: Tally | None = None
    if output and company is not None and run.ingested_at is None:
        tally = await apply(session, run, company, output, now)
        run.ingested_at, run.skipped = now, tally.skipped
    if tally is not None:
        run.counts = {
            **(run.counts or {}), "mode": request.get("mode"), "created": tally.created, "updated": tally.updated, "kept": tally.kept, "to_review": tally.to_review, "suppressed": tally.suppressed,
            "elsewhere": tally.elsewhere, "left_company": tally.left_company, "conflicts": tally.conflicts, "partial": partial, "duration_sec": int((now - run.started_at).total_seconds()) if run.started_at else None,
        }  # fmt: skip
    run.status, run.ended_at, run.error = status, now, error
    await enrichment_hooks.after_run(session, run, now)
    if company is None or request.get("mode") not in ACCOUNT_MODES:
        return
    if status == "succeeded":
        await settle(session, run, company, output, now)
    else:
        company.prospect_state, company.prospect_error = "failed", error


async def note_failure(session: AsyncSession, run: StudioRunRecord) -> None:
    """A run that ended without reaching ``finish``. The account shouldn't look as if someone's still finding its people."""
    request = run.request or {}
    if request.get("mode") not in ACCOUNT_MODES:
        return
    company = await session.get(AccountRecord, _uuid(request.get("company_id")))
    if company is not None:
        company.prospect_state, company.prospect_error = "failed", run.error
