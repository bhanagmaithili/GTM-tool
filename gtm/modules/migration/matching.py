"""Whether two records are one person (spec 31.5): LinkedIn slug, then email, then name at the same company domain."""
from __future__ import annotations

import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.prospects.vocabulary import GENERIC_LAST_NAME_TOKENS, ROLE_EMAIL_PATTERNS
from gtm.modules.sourcing.names import root_domain
from gtm.modules.watchtower.matching import person_key

# Addresses a whole team reads. Two people can share one, so it doesn't make them one person.
_SHARED_LOCALS = frozenset({"sales", "contact", "contacts", "hello", "hi", "office", "hr", "careers", "jobs", "marketing", "enquiries", "inquiries", "service", "services", "accounts", "finance", "legal", "press", "media", "general", "mail"})
_SHARED_PATTERNS = tuple(re.compile("^" + pattern.replace("%", ".*") + "$") for pattern in ROLE_EMAIL_PATTERNS)
_NOT_NAMES = frozenset({"unknown", "n/a", "na", "none", "null", "test", "-", *GENERIC_LAST_NAME_TOKENS})
_PEOPLE = text(
    """
    SELECT c.id, c.company_id, c.first_name, c.last_name, c.email, c.linkedin_url, c.created_at, c.updated_at, c.merged_from,
           co.domain AS domain, coalesce(a.activities, 0) AS activities
    FROM contacts c
    LEFT JOIN companies co ON co.id = c.company_id
    LEFT JOIN (SELECT contact_id, count(*) AS activities FROM activities WHERE contact_id IS NOT NULL GROUP BY contact_id) a ON a.contact_id = c.id
    """
)


def slug_of(url: Any) -> str | None:
    """The lower-case /in/ slug. A Sales Navigator address doesn't say who it is across accounts, so it isn't one."""
    key = person_key(str(url)) if url else None
    return key if key and key.startswith("/in/") else None


def email_key(value: Any) -> str | None:
    found = str(value or "").strip().lower()
    return found if "@" in found and not found.startswith("@") else None


def is_shared(email: str | None) -> bool:
    if not email:
        return False
    return email.split("@", 1)[0] in _SHARED_LOCALS or any(pattern.match(email) for pattern in _SHARED_PATTERNS)


def _plain(value: Any) -> str:
    text_value = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", "", text_value).strip()


def name_key(first: Any, last: Any) -> str | None:
    """Both parts, or it isn't enough to say it's the same person."""
    first_name, last_name = _plain(first), _plain(last)
    if not first_name or not last_name or first_name in _NOT_NAMES or last_name in _NOT_NAMES:
        return None
    return f"{first_name} {last_name}"


@dataclass
class Person:
    id: uuid.UUID
    company_id: uuid.UUID | None
    first_name: str | None
    last_name: str | None
    email: str | None
    linkedin_url: str | None
    created_at: datetime | None
    updated_at: datetime | None
    domain: str | None = None
    activities: int = 0
    merged_from: list[dict[str, Any]] | None = None

    @property
    def slug(self) -> str | None:
        return slug_of(self.linkedin_url)

    @property
    def email_address(self) -> str | None:
        return email_key(self.email)

    @property
    def name(self) -> str | None:
        return name_key(self.first_name, self.last_name)

    @property
    def place(self) -> str | None:
        """Where someone's name means something: their company's domain, or the company itself when it hasn't got a real one."""
        return root_domain(self.domain) or (str(self.company_id) if self.company_id else None)

    @property
    def label(self) -> str:
        return " ".join(part for part in (self.first_name, self.last_name) if part) or self.email or str(self.id)


async def load_people(session: AsyncSession) -> list[Person]:
    rows = (await session.execute(_PEOPLE)).mappings().all()
    return [Person(id=row["id"], company_id=row["company_id"], first_name=row["first_name"], last_name=row["last_name"], email=row["email"], linkedin_url=row["linkedin_url"], created_at=row["created_at"], updated_at=row["updated_at"], domain=row["domain"], activities=row["activities"], merged_from=row["merged_from"]) for row in rows]


class Index:
    """Finds the record someone already has, including through the addresses of records merged into it."""

    def __init__(self, people: list[Person]) -> None:
        self.by_slug: dict[str, Person] = {}
        self.by_email: dict[str, Person] = {}
        self.by_name: dict[tuple[str, str], Person] = {}
        for person in people:
            self.add(person)

    def add(self, person: Person) -> None:
        if person.slug:
            self.by_slug.setdefault(person.slug, person)
        if person.email_address:
            self.by_email.setdefault(person.email_address, person)
        if person.name and person.place:
            self.by_name.setdefault((person.name, person.place), person)
        for merged in person.merged_from or []:
            old_slug, old_email = slug_of(merged.get("linkedin_url")), email_key(merged.get("email"))
            if old_slug:
                self.by_slug.setdefault(old_slug, person)
            if old_email:
                self.by_email.setdefault(old_email, person)

    def find(self, *, slug: str | None = None, email: str | None = None, name: str | None = None, place: str | None = None) -> Person | None:
        if slug and slug in self.by_slug:
            return self.by_slug[slug]
        found = self.by_email.get(email) if email else None
        if found is not None and not (is_shared(email) and name and found.name != name):
            return found
        same_name = self.by_name.get((name, place)) if name and place else None
        # Same name, different LinkedIn: two people (decision 7 in the plan).
        if same_name is not None and slug and same_name.slug and same_name.slug != slug:
            return None
        return same_name
