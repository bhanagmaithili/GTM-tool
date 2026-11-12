"""Which prospect a LinkedIn row is (Rakesh, 5 Nov): the public /in/ address first; if the prospect has none we can use, the exact name plus company.

The name route is only for someone the rep has an open LinkedIn step with, and only when exactly one such prospect has that name at a company the
headline mentions. Where it matches, the /in/ address Watchtower saw is saved on the prospect (only when theirs is empty or isn't an /in/ page), so
it matches by address from then on. Anyone else is dropped before anything is written.
"""
from __future__ import annotations

import re
import unicodedata
import uuid
from collections import defaultdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.vocabulary import LINKEDIN_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sourcing.names import normalize_name
from gtm.modules.watchtower.matching import contacts_by_person, person_key

OPEN_STATES = ("checking", "draft", "held", "approved")
_NOT_WORD = re.compile(r"[^a-z0-9]+")


def person_name(value: object) -> str:
    """A person's name as one comparable string: no accents, case or punctuation."""
    plain = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(_NOT_WORD.sub(" ", plain).split())


_MEMBER_ID = re.compile(r"^/in/ac[owa][a-z0-9_-]{12,}$")


def public_address(url: str | None, kind: str | None = None) -> str | None:
    """The public /in/ address in a form to keep, or None for anything else: a Sales Navigator lead, a company, a search, or a member id
    (/in/ACo..., or marked member_id), which is not a public address and is never matched by or saved."""
    key = person_key(url)
    if not key or not key.startswith("/in/") or (kind or "").lower() == "member_id" or _MEMBER_ID.match(key):
        return None
    return f"https://www.linkedin.com{key}"


class Matcher:
    """One call's matching for one rep. Looks the open steps up once, and only if an address didn't match."""

    def __init__(self, session: AsyncSession, rep_id: uuid.UUID) -> None:
        self.session, self.rep_id = session, rep_id
        self._by_address: dict[str, uuid.UUID] = {}
        self._by_name: dict[str, list[tuple[uuid.UUID, str, str | None]]] | None = None
        self.by_name = 0

    async def prime(self, urls: list[str | None], kinds: list[str | None] | None = None) -> None:
        kinds = kinds or [None] * len(urls)
        keys = {key for url, kind in zip(urls, kinds, strict=False) if (address := public_address(url, kind)) and (key := person_key(address))}
        self._by_address = {key: hit.id for key, hit in (await contacts_by_person(self.session, keys)).items()}

    async def _open_steps(self) -> dict[str, list[tuple[uuid.UUID, str, str | None]]]:
        if self._by_name is None:
            rows = (await self.session.execute(
                select(ProspectRecord.id, ProspectRecord.first_name, ProspectRecord.last_name, ProspectRecord.linkedin_url, AccountRecord.name)
                .join(OutreachDraftRecord, OutreachDraftRecord.contact_id == ProspectRecord.id).join(EnrollmentRecord, EnrollmentRecord.id == OutreachDraftRecord.enrollment_id)
                .outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
                .where(EnrollmentRecord.sender_id == self.rep_id, OutreachDraftRecord.channel.in_(LINKEDIN_CHANNELS), OutreachDraftRecord.status.in_(OPEN_STATES))
            )).all()  # fmt: skip
            self._by_name = defaultdict(list)
            for contact_id, first, last, linkedin_url, company in rows:
                usable = public_address(linkedin_url) is not None
                if not usable:  # a prospect with an /in/ address of their own is matched by it, never by name
                    self._by_name[person_name(f"{first or ''} {last or ''}")].append((contact_id, normalize_name(company), linkedin_url))
        return self._by_name

    async def find(self, url: str | None, name: str | None, headline: str | None, kind: str | None = None) -> uuid.UUID | None:
        """The prospect this row is, or None. A public address first; a member id is never matched by, only the name and company."""
        address = public_address(url, kind)
        found = self._by_address.get(person_key(address) or "") if address else None
        if found is not None:
            return found
        who = person_name(name)
        if not who:
            return None
        said = f" {normalize_name(headline)} "
        candidates = {contact_id for contact_id, company, _ in (await self._open_steps()).get(who, []) if company and f" {company} " in said}
        if len(candidates) != 1:
            return None  # none, or more than one: a wrong person would be worse than none
        (contact_id,) = candidates
        contact = await self.session.get(ProspectRecord, contact_id)
        if address is not None and contact is not None and public_address(contact.linkedin_url) is None:
            contact.linkedin_url = address
            self._by_address[person_key(address) or ""] = contact_id
        self.by_name += 1
        return contact_id

    async def message_step_by_name(self, name: str | None) -> tuple[uuid.UUID, datetime] | None:
        """For a conversation whose address is a member id: the one prospect with an open LinkedIn message step for this rep whose exact name it is, and when that step was made.
        Not exactly one such person, or no name: no match. Nothing is saved on the prospect (a member id is never kept)."""
        who = person_name(name)
        if not who:
            return None
        rows = (await self.session.execute(
            select(ProspectRecord.id, ProspectRecord.first_name, ProspectRecord.last_name, OutreachDraftRecord.created_at)
            .join(OutreachDraftRecord, OutreachDraftRecord.contact_id == ProspectRecord.id).join(EnrollmentRecord, EnrollmentRecord.id == OutreachDraftRecord.enrollment_id)
            .where(EnrollmentRecord.sender_id == self.rep_id, OutreachDraftRecord.channel.in_(("linkedin_message", "reply_linkedin")), OutreachDraftRecord.status.in_(OPEN_STATES))
        )).all()  # fmt: skip
        mine = {contact_id: made for contact_id, first, last, made in rows if person_name(f"{first or ''} {last or ''}") == who}
        return next(iter(mine.items())) if len(mine) == 1 else None
