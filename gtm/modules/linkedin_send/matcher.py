"""Which prospect a LinkedIn row is (Rakesh, 5 and 12 Nov), at three levels, first hit wins:

1. The public /in/ address, when exactly one prospect has it (two: never guessed, the rep's own candidates become suggestions).
2. An address learned for this rep from an earlier read or answer: a member id, a Sales Navigator lead or a changed slug.
3. The name, tolerant (names.py) and corroborated by the company in the headline, among the rep's OWN people only (an enrollment, a touch, a link or ownership).
   Exactly one: matched, and the row's address is learned. A name that fits but the company doesn't confirm, several that fit, or someone outside the rep's own people:
   never matched, a suggestion for the rep to confirm in one click on their catch-up card. Everyone else is dropped before anything is written.
"""
from __future__ import annotations

import re
import unicodedata
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_send import names, suggestions
from gtm.modules.outreach.linkedin_touch import _activities
from gtm.modules.outreach.models import ContactLinkedInLinkRecord, OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.watchtower.matching import person_key
from gtm.platform.types import utc_now_naive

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


@dataclass
class Person:
    id: uuid.UUID
    name: str
    company: str | None
    linkedin_url: str | None


MAX_SUGGESTED = 3  # a name that fits more people than this says nothing about any of them


class Matcher:
    """One call's matching for one rep. The rep's people are loaded once, and only if an address didn't match."""

    def __init__(self, session: AsyncSession, rep_id: uuid.UUID) -> None:
        self.session, self.rep_id = session, rep_id
        self._by_address: dict[str, list[uuid.UUID]] = {}
        self._learned: dict[str, uuid.UUID] = {}
        self._asked: set[str] = set()
        self._own: dict[str, list[Person]] | None = None
        self._outside: dict[str, list[Person]] = {}
        self._dismissed: set[tuple[uuid.UUID, str]] | None = None
        self.by_name = 0
        self.reason = ""  # why the last find() answered as it did: for the intake log only, never read by matching

    async def prime(self, urls: list[str | None], kinds: list[str | None] | None = None) -> None:
        kinds = kinds or [None] * len(urls)
        keys = {key for url, kind in zip(urls, kinds, strict=False) if (address := public_address(url, kind)) and (key := person_key(address))}
        if keys:
            pattern = "|".join(re.escape(key) for key in sorted(keys))
            rows = (await self.session.execute(
                select(ProspectRecord.id, ProspectRecord.linkedin_url).join(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
                .where(AccountRecord.deleted_at.is_(None), ProspectRecord.linkedin_url.op("~*")(rf"({pattern})(/|\?|#|$)")).order_by(ProspectRecord.created_at)
            )).all()  # fmt: skip
            for contact_id, linkedin_url in rows:
                if (key := person_key(linkedin_url)) in keys:
                    self._by_address.setdefault(key, []).append(contact_id)
        every = {key for url in urls if (key := person_key(url))}
        self._asked |= every
        self._learned = await suggestions.learned_for(self.session, self.rep_id, every)

    async def learn_lead(self, lead_url: str | None, public_url: str | None, now: datetime) -> bool:
        """A Sales Navigator lead address seen together with the same person's public /in/ address: the prospect the public address matches is learned
        for the lead address, so later reads by the lead address match. Nothing without an exact public address match; nothing changes if the lead is already learned."""
        key = person_key(lead_url)
        if not key or not key.startswith("/sales/lead/") or public_address(public_url) is None:
            return False
        if key in self._learned:
            return False
        found = await self.find(public_url, None, None)
        if found is None or self.reason != "address":
            return False
        await self._learn(key, found, "sales_nav", now)
        return True

    async def _own_people(self) -> dict[str, list[Person]]:
        """The rep's own people by last name: anyone they have an enrollment, a touch or a LinkedIn link with, or own."""
        if self._own is None:
            rep = self.rep_id
            mine = or_(
                ProspectRecord.assigned_to_id == rep, ProspectRecord.sdr_id == rep,
                ProspectRecord.id.in_(select(EnrollmentRecord.contact_id).where(EnrollmentRecord.sender_id == rep)),
                ProspectRecord.id.in_(select(_activities.c.contact_id).where(_activities.c.created_by_id == rep, _activities.c.type == "linkedin")),
                ProspectRecord.id.in_(select(ContactLinkedInLinkRecord.contact_id).where(ContactLinkedInLinkRecord.user_id == rep)),
            )  # fmt: skip
            rows = (await self.session.execute(
                select(ProspectRecord.id, ProspectRecord.first_name, ProspectRecord.last_name, ProspectRecord.linkedin_url, AccountRecord.name)
                .outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id).where(mine)
            )).all()  # fmt: skip
            self._own = defaultdict(list)
            for contact_id, first, last, linkedin_url, company in rows:
                tokens = names.name_tokens(f"{first or ''} {last or ''}")
                if len(tokens) >= 2:
                    self._own[tokens[-1]].append(Person(contact_id, f"{first or ''} {last or ''}", company, linkedin_url))
        return self._own

    async def _outside_people(self, last: str) -> list[Person]:
        """CRM prospects at a live company with this last name, who are not the rep's own people."""
        if last not in self._outside:
            own = {person.id for people in (await self._own_people()).values() for person in people}
            rows = (await self.session.execute(
                select(ProspectRecord.id, ProspectRecord.first_name, ProspectRecord.last_name, ProspectRecord.linkedin_url, AccountRecord.name)
                .join(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
                .where(AccountRecord.deleted_at.is_(None), func.lower(ProspectRecord.last_name).like(f"%{last}%")).limit(300)
            )).all()  # fmt: skip
            self._outside[last] = [Person(i, f"{f or ''} {l or ''}", c, u) for i, f, l, u, c in rows if i not in own]
        return self._outside[last]

    async def _learn(self, key: str | None, contact_id: uuid.UUID, kind: str | None, now: datetime) -> None:
        if key:
            await suggestions.learn(self.session, self.rep_id, contact_id, key, suggestions.address_kind(key, kind), now)
            self._learned.setdefault(key, contact_id)

    async def _suggest(self, people: list[Person | uuid.UUID], key: str | None, seen: str | None, seen_on: date | None, now: datetime, name: str | None = None, headline: str | None = None) -> None:
        """The rep confirms these in one click. Nothing without an address to learn, and nothing for a pair they've said no to."""
        if not key or seen not in suggestions.KINDS:
            return
        if people:
            self.reason = "suggested"
        if self._dismissed is None:
            self._dismissed = await suggestions.dismissed_pairs(self.session, self.rep_id)
        for person in people:
            contact_id = person.id if isinstance(person, Person) else person
            if (contact_id, key) not in self._dismissed:
                await suggestions.suggest(self.session, self.rep_id, contact_id, key, seen, seen_on, now, read_name=name, read_headline=headline)

    async def find(self, url: str | None, name: str | None, headline: str | None, kind: str | None = None, *, seen: str | None = None, seen_on: date | None = None) -> uuid.UUID | None:
        """The prospect this row is, or None. ``seen`` (invite, connected or message) and its day let a row that is not certain become a suggestion for the rep."""
        now = utc_now_naive()
        self.reason = ""
        address, key = public_address(url, kind), person_key(url)
        hits = self._by_address.get(person_key(address) or "", []) if address else []
        if len(hits) == 1:
            self.reason = "address"
            return hits[0]
        if key and key not in self._asked:
            self._asked.add(key)
            self._learned |= await suggestions.learned_for(self.session, self.rep_id, {key})
        if key and key in self._learned:
            self.reason = "learned"
            return self._learned[key]
        own = await self._own_people()
        if key and len(hits) == 0:
            # The same address as one of the rep's own people, whose account is gone or who has none (the live-company lookup above cannot see them): the same address is certain.
            same = [person for people in own.values() for person in people if person.linkedin_url and person_key(person.linkedin_url) == key]
            if len(same) == 1:
                self.reason = "address"
                return same[0].id
        if len(hits) > 1:  # two prospects have this address: never guessed
            mine = {person.id for people in own.values() for person in people}
            await self._suggest([hit for hit in hits if hit in mine], key, seen, seen_on, now, name, headline)
            self.reason = "two_prospects_one_address"
            return None
        tokens = names.name_tokens(name)
        if len(tokens) < 2:
            self.reason = "no_usable_name"
            return None
        if self._dismissed is None:
            self._dismissed = await suggestions.dismissed_pairs(self.session, self.rep_id)
        fits = [person for person in own.get(tokens[-1], []) if names.same_person_name(name, person.name, allow_nicknames=True) and (person.id, key or "") not in self._dismissed]
        sure = [person for person in fits if names.company_corroborated(person.company, headline)]
        if len(sure) == 1:
            self.reason = "name"
            return await self._matched(sure[0], address, key, kind, now)
        if len(sure) > 1:
            await self._suggest(sure[:MAX_SUGGESTED + 2], key, seen, seen_on, now, name, headline)
            self.reason = "suggested"
            return None
        if headline and not fits:  # nobody of the rep's own: someone else in the CRM at the company the headline names
            outside = [person for person in await self._outside_people(tokens[-1]) if names.same_person_name(name, person.name, allow_nicknames=True) and names.company_corroborated(person.company, headline)]
            if len(outside) == 1:
                await self._suggest(outside, key, seen, seen_on, now, name, headline)
        exact = [person for person in fits if names.same_person_name(name, person.name)]
        if 0 < len(exact) <= MAX_SUGGESTED:  # the name fits, nothing confirms the company: for the rep to say
            await self._suggest(exact, key, seen, seen_on, now, name, headline)
        if self.reason != "suggested":
            asked_no = any(names.same_person_name(name, person.name, allow_nicknames=True) and (person.id, key or "") in self._dismissed for person in own.get(tokens[-1], []))
            self.reason = "dismissed" if asked_no else ("member_id_no_match" if address is None else "no_such_address")
        return None

    async def _matched(self, person: Person, address: str | None, key: str | None, kind: str | None, now: datetime) -> uuid.UUID:
        """The one person it is. Where the row's address is theirs to learn, it is learned (a member id, a Sales Navigator lead, a changed slug), or saved on them if they have none."""
        if address is not None:
            if public_address(person.linkedin_url) is None:
                contact = await self.session.get(ProspectRecord, person.id)
                if contact is not None:
                    contact.linkedin_url = address
                    self._by_address[key or ""] = [person.id]
            elif person_key(person.linkedin_url) != key:
                await self._learn(key, person.id, "slug_change", now)
        else:
            await self._learn(key, person.id, kind, now)
        self.by_name += 1
        return person.id

    async def steps_by_name(self, name: str | None) -> dict[uuid.UUID, tuple[datetime, bool]]:
        """For a conversation whose address is a member id (13 Nov, Rakesh): every person with an open LinkedIn step for this rep whose first and last name (after the usual
        clean-up: case, accents, punctuation, emoji, credentials) are this name's. Each maps to (when their earliest open step was made, whether it is a message step).
        No company or headline is asked for. Nothing is saved on the prospect (a member id is never kept)."""
        tokens = names.name_tokens(name)
        if len(tokens) < 2 or len(tokens[-1]) < 2 or names.looks_like_group(name):
            return {}
        rows = (await self.session.execute(
            select(ProspectRecord.id, ProspectRecord.first_name, ProspectRecord.last_name, OutreachDraftRecord.created_at, OutreachDraftRecord.channel)
            .join(OutreachDraftRecord, OutreachDraftRecord.contact_id == ProspectRecord.id).join(EnrollmentRecord, EnrollmentRecord.id == OutreachDraftRecord.enrollment_id)
            .where(EnrollmentRecord.sender_id == self.rep_id, OutreachDraftRecord.channel.in_(("linkedin_message", "reply_linkedin", "linkedin_connect")), OutreachDraftRecord.status.in_(OPEN_STATES))
            .order_by(OutreachDraftRecord.created_at)
        )).all()  # fmt: skip
        found: dict[uuid.UUID, tuple[datetime, bool]] = {}
        for contact_id, first, last, made, channel in rows:
            theirs = names.name_tokens(f"{first or ''} {last or ''}")
            # A CRM surname of one letter ('Jesse T.') fits a LinkedIn surname that starts with it when the first name is the same (13 Nov, Rakesh); the caller still needs exactly one such person.
            initial = len(theirs) >= 2 and len(theirs[-1]) == 1 and theirs[0] == tokens[0] and tokens[-1].startswith(theirs[-1])
            if len(theirs) < 2 or ((theirs[0], theirs[-1]) != (tokens[0], tokens[-1]) and not initial):
                continue
            is_message = channel != "linkedin_connect"
            if contact_id not in found or (is_message and not found[contact_id][1]):  # earliest step first; a message step is preferred over a connect one
                found[contact_id] = (made, is_message)
        return found
