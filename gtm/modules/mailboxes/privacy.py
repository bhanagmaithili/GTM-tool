"""Mail and meetings that aren't clearly the business of a CRM account are private to the people on them (Rakesh, 4 Nov:
"If it is clearly mapped to a deal, that is still fine. That can be shared with everyone"; his worry is personal and
investor mail that maps to no deal).

Clearly mapped (``email_mapped``, ``meeting_mapped``) is a match by address, never a guess: one of the account's own people
(a prospect at the account the email or meeting is filed under, the prospect it's filed on, or a stakeholder on its deal
wherever they work) is in its From, To, Cc or
Bcc or among its attendees by their exact address, or an address on one of the account's own domains is (its domain or
one it also goes by, not a free-mail one).
What's filed by reading the words (a company named in the text, the AI's guess) isn't clear. Clearly mapped mail and
meetings show to everyone who can see the account or deal, the AI included, as before.

Anything else shows only to the people on it. An email is someone's when their mailbox logged it, they sent it from the
CRM, or one of their addresses (``addresses_of``: their CRM address, the mailbox they connected, their sign-in aliases and
their own outreach inboxes) is in its From, To, Cc or Bcc. A meeting is someone's when they own it, their calendar
brought it in, or one of their addresses is among its attendees. Anyone else, admins included, isn't shown it at all.
Shared AI outputs (``for_record``) use only clearly mapped mail and meetings. It's a rule applied as rows are read:
mapping, and engagement dates and counts, still use every row, and nothing is deleted or rewritten. Mailboxes on the
not-synced list (``unsynced_mailboxes``, one row, Rakesh only: "ignore mine completely") aren't read at all.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import DateTime, Integer, MetaData, String, and_, case, column, exists, false, func, literal, literal_column, not_, or_, select, table, true
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.elements import ColumnElement

from gtm.platform import workspace
from gtm.platform.account_check import FREE_MAIL
from gtm.platform.db import Base
from gtm.platform.identity import UserRecord

REPLY_ALERT = "reply_received"
REPLY_KEY = "alert:reply:"  # gtm.modules.alerts.replies: the key is this plus the reply's Message-ID.
CALENDAR = "google_calendar"  # app.services.calendar_sync
_EDGE = "[^a-z0-9._%+'-]"  # nothing that can be part of an address may touch a match either side

_activities = table(
    "activities", column("contact_id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)), column("type", String), column("medium", String), column("created_by_id", UUID(as_uuid=True)), column("email_message_id", String),
    column("email_from", String), column("email_to", String), column("email_cc", String), column("email_bcc", String), column("metadata", JSONB),
)  # fmt: skip
_connections = table("user_email_connections", column("user_id", UUID(as_uuid=True)), column("email_address", String))
_aliases = table("user_aliases", column("user_id", UUID(as_uuid=True)), column("email", String))
_inboxes = table("outreach_inbox", column("user_id", UUID(as_uuid=True)), column("email", String), column("send_as_address", String))
_contacts = table("contacts", column("id", UUID(as_uuid=True)), column("company_id", UUID(as_uuid=True)), column("email", String))
_deals = workspace.table("deals", column("id", UUID(as_uuid=True)), column("company_id", UUID(as_uuid=True)))
_stakeholders = table("deal_contacts", column("deal_id", UUID(as_uuid=True)), column("contact_id", UUID(as_uuid=True)))
_companies = table("companies", column("id", UUID(as_uuid=True)), column("domain", String), column("additional_domains", JSONB))


class UnsyncedMailboxesRecord(Base):
    __tablename__ = "unsynced_mailboxes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    user_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    updated_at: Mapped[Any] = mapped_column(DateTime, server_default=func.now())


@dataclass(frozen=True)
class Viewer:
    """Who's looking, and every address that's theirs. ``user_id`` None is nobody: no email or meeting is theirs."""

    user_id: uuid.UUID | None
    addresses: frozenset[str] = frozenset()

    @property
    def pattern(self) -> str | None:
        if not self.addresses:
            return None
        return f"(^|{_EDGE})({'|'.join(re.escape(a) for a in sorted(self.addresses))})($|{_EDGE})"

    def on(self, *fields: str | None) -> bool:
        text = ",".join(str(f) for f in fields if f).lower()
        return bool(self.pattern and text and re.search(self.pattern, text))


NOBODY = Viewer(None)


async def unsynced_users(session: AsyncSession) -> set[uuid.UUID]:
    row = await session.get(UnsyncedMailboxesRecord, 1)
    found = set()
    for value in (row.user_ids if isinstance(row, UnsyncedMailboxesRecord) else None) or []:
        try:
            found.add(uuid.UUID(str(value)))
        except ValueError:
            continue
    return found


async def is_unsynced(session: AsyncSession, user_id: uuid.UUID | None) -> bool:
    """Whether this person's mailbox and calendar are left unread entirely."""
    return user_id is not None and user_id in await unsynced_users(session)


async def addresses_of(session: AsyncSession, user_id: uuid.UUID) -> set[str]:
    """Their CRM address, the mailbox they connected, their sign-in aliases and their own outreach inboxes, lower-cased."""
    found: set[str | None] = {await session.scalar(select(UserRecord.email).where(UserRecord.id == user_id))}
    found.update((await session.scalars(select(_connections.c.email_address).where(_connections.c.user_id == user_id))).all())
    found.update((await session.scalars(select(_aliases.c.email).where(_aliases.c.user_id == user_id))).all())
    for email, send_as in (await session.execute(select(_inboxes.c.email, _inboxes.c.send_as_address).where(_inboxes.c.user_id == user_id))).all():
        found.update((email, send_as))
    return {a.strip().lower() for a in found if a and a.strip()}


async def viewer(session: AsyncSession, user_id: Any) -> Viewer:
    """Someone who isn't a CRM user (no id, or one that isn't a user's) is nobody: no email or meeting is theirs."""
    try:
        found = uuid.UUID(str(user_id)) if user_id is not None else None
    except ValueError:
        found = None
    return Viewer(found, frozenset(await addresses_of(session, found))) if found is not None else NOBODY


async def for_record(session: AsyncSession, *owners: uuid.UUID | None) -> Viewer:
    """Whose view a shared output (deal drafts and tasks, briefs, research) is built with: nobody's own, so it reads only the
    clearly mapped mail and meetings everyone on the account may see. ``owners`` are kept for a change of mind."""
    del session, owners
    return NOBODY


async def users_on(session: AsyncSession, people: Iterable[str | None]) -> set[uuid.UUID]:
    """The CRM users at any of these addresses (any address that's theirs, as ``addresses_of`` has it)."""
    wanted = {p.strip().lower() for p in people if p and p.strip()}
    if not wanted:
        return set()
    found = set((await session.scalars(select(UserRecord.id).where(func.lower(UserRecord.email).in_(wanted)))).all())
    found.update((await session.scalars(select(_connections.c.user_id).where(func.lower(_connections.c.email_address).in_(wanted)))).all())
    found.update((await session.scalars(select(_aliases.c.user_id).where(func.lower(_aliases.c.email).in_(wanted)))).all())
    found.update((await session.scalars(select(_inboxes.c.user_id).where(or_(func.lower(_inboxes.c.email).in_(wanted), func.lower(_inboxes.c.send_as_address).in_(wanted))))).all())
    return found


# Columns by name, from a Table (``table.c``), an aliased one or a mapped class; the classic model calls metadata event_metadata.
def _col(a: Any, name: str) -> Any:
    columns = getattr(a, "c", None)
    found = getattr(columns, name, None) if columns is not None else getattr(a, name, None)
    if name == "metadata" and (found is None or isinstance(found, MetaData)):  # a mapped class's .metadata is SQLAlchemy's
        found = getattr(a, "event_metadata", None)
    return found


def _synced_by(meta: Any) -> ColumnElement:
    """Only the one key, never the whole payload (the dashboard reads no activity payloads: test_sales_dashboard_loading).
    activities.metadata is jsonb in the database, whatever a module's table() calls it."""
    return func.coalesce(func.jsonb_extract_path_text(meta, "synced_by_user_id"), "")


def _from_unsynced(who: ColumnElement) -> ColumnElement:
    """Whether ``who`` (a user id as text) is on the not-synced list. Read in the query, so it holds wherever the rule is used
    and for what was synced before the person was put on the list."""
    listed = UnsyncedMailboxesRecord.__table__
    # The list is one row for everyone, so it's read once per query (an InitPlan), not looked up again for each email or meeting
    # (37,000 times on the pipeline board, Data 12 Nov). No row, or no match, is "not on the list" as before.
    everyone = func.coalesce(select(listed.c.user_ids).where(listed.c.id == 1).correlate(None).scalar_subquery(), literal_column("'[]'::jsonb"))
    return everyone.op("@>", is_comparison=True)(func.jsonb_build_array(who))


def unsynced_email(a: Any) -> ColumnElement:
    """For an activities query: the row was synced from the mailbox of someone on the not-synced list."""
    meta = _col(a, "metadata")
    return _from_unsynced(_synced_by(meta)) if meta is not None else false()


def _is_email(a: Any) -> ColumnElement:
    """Mail someone could be on: an email with addresses, or one a mailbox logged. One a rep logged by hand, with neither,
    is the team's own note of it, like a call they logged."""
    kinds = [func.lower(func.coalesce(c, "")) == "email" for c in (_col(a, "type"), _col(a, "medium")) if c is not None]
    if not kinds:
        return false()
    people = [c for c in (_col(a, n) for n in ("email_from", "email_to", "email_cc", "email_bcc")) if c is not None]
    carried = [func.coalesce(func.concat_ws("", *people), "") != ""] if people else []
    if (meta := _col(a, "metadata")) is not None:
        carried.append(_synced_by(meta) != "")
    return and_(or_(*kinds), or_(*carried)) if carried else false()


def email_theirs(a: Any, v: Viewer) -> ColumnElement:
    """For an activities query: the email is the viewer's (``a``: the activities table or model)."""
    if v.user_id is None:
        return false()
    clauses = []
    if (meta := _col(a, "metadata")) is not None:
        clauses.append(_synced_by(meta) == str(v.user_id))
    if (by := _col(a, "created_by_id")) is not None:
        clauses.append(by == v.user_id)
    fields = [c for c in (_col(a, n) for n in ("email_from", "email_to", "email_cc", "email_bcc")) if c is not None]
    if v.pattern and fields:
        clauses.append(func.lower(func.concat_ws(",", *fields)).op("~")(v.pattern))
    return or_(*clauses) if clauses else false()


def _escaped(value: Any) -> ColumnElement:
    """A stored address or domain as a regex that matches only itself."""
    return func.regexp_replace(func.lower(func.trim(value)), r"([^a-z0-9@])", r"\\\1", "g")


def _whole(pattern: Any) -> ColumnElement:
    return func.concat(literal(f"(^|{_EDGE})"), pattern, literal(f"($|{_EDGE})"))


def _account_of(contact_id: Any, deal_id: Any, company_id: Any = None) -> ColumnElement | None:
    """The account a row is filed under: its own, its prospect's, or its deal's. Aliased, so the row's own table correlates."""
    filed_on, filed_under = _contacts.alias("privacy_filed_on"), _deals.alias("privacy_filed_under")
    found = [c for c in (
        company_id,
        select(filed_on.c.company_id).where(filed_on.c.id == contact_id).correlate_except(filed_on).scalar_subquery() if contact_id is not None else None,
        select(filed_under.c.company_id).where(filed_under.c.id == deal_id).correlate_except(filed_under).scalar_subquery() if deal_id is not None else None,
    ) if c is not None]  # fmt: skip
    return func.coalesce(*found) if len(found) > 1 else found[0] if found else None


def _mapped(people: ColumnElement, account: ColumnElement | None, contact_id: Any = None, deal_id: Any = None) -> ColumnElement:
    """One of the account's own people, the prospect it's filed on, or one of its deal's stakeholders wherever they work (Rakesh:
    "clearly mapped to a deal"), by exact address; or an address on one of the account's own domains."""
    if account is None and contact_id is None and deal_id is None:
        return false()
    person, company, stake = _contacts.alias("privacy_person"), _companies.alias("privacy_account"), _stakeholders.alias("privacy_stake")
    on_the_deal = person.c.id.in_(select(stake.c.contact_id).where(stake.c.deal_id == deal_id).correlate_except(stake)) if deal_id is not None else None
    whose = [c for c in (
        (person.c.id == contact_id) if contact_id is not None else None, (person.c.company_id == account) if account is not None else None, on_the_deal,
    ) if c is not None]  # fmt: skip
    # One lookup per way of being "theirs", not one OR over them: an OR across the account and the stakeholder list can't use an index, so
    # the database read every contact once per meeting or email (Data, 12 Nov: about a million buffer hits a query). The same rows.
    by_person = or_(*(exists(select(person.c.id).where(way, func.coalesce(person.c.email, "") != "", people.op("~")(_whole(_escaped(person.c.email)))).correlate_except(person)) for way in whose))
    if account is None:
        return by_person
    by_domain = exists(select(company.c.id).where(
        company.c.id == account, func.coalesce(company.c.domain, "") != "", func.lower(func.trim(company.c.domain)).not_in(sorted(FREE_MAIL)),
        people.op("~")(func.concat(literal("@"), _escaped(company.c.domain), literal(f"($|{_EDGE})"))),
    ).correlate_except(company))  # fmt: skip
    # Its other domains (a rebrand, a regional one) are its own too, as account_check has them.
    other = _companies.alias("privacy_other_domains")
    listed = case((func.jsonb_typeof(other.c.additional_domains) == "array", other.c.additional_domains), else_=literal_column("'[]'::jsonb"))
    alias_domain = func.jsonb_array_elements_text(listed).table_valued("value").alias("privacy_alias_domain")
    by_alias = exists(select(literal(1)).select_from(other).join(alias_domain, true()).where(
        other.c.id == account, func.coalesce(alias_domain.c.value, "") != "", func.lower(func.trim(alias_domain.c.value)).not_in(sorted(FREE_MAIL)),
        people.op("~")(func.concat(literal("@"), _escaped(alias_domain.c.value), literal(f"($|{_EDGE})"))),
    ).correlate_except(other, alias_domain))  # fmt: skip
    return or_(by_person, by_domain, by_alias)


def email_mapped(a: Any) -> ColumnElement:
    """For an activities query: the email is clearly the business of the account or deal it's filed under."""
    fields = [c for c in (_col(a, n) for n in ("email_from", "email_to", "email_cc", "email_bcc")) if c is not None]
    if not fields:
        return false()
    contact_id, deal_id = _col(a, "contact_id"), _col(a, "deal_id")
    mapped = _mapped(func.lower(func.concat_ws(",", *fields)), _account_of(contact_id, deal_id), contact_id, deal_id)
    # Mail from a mailbox on the not-synced list is never the account's, whoever's address is on it: it was synced before
    # 352 and stays private to the people on it and the mailbox's owner (Rakesh, 5 Nov).
    return and_(mapped, ~unsynced_email(a))


def emails_seen(a: Any, v: Viewer) -> ColumnElement:
    """For an activities query: every row but the emails that aren't clearly an account's and the viewer wasn't on."""
    return or_(~_is_email(a), email_mapped(a), email_theirs(a, v))


def unsynced_calendar(m: Any) -> ColumnElement:
    """For a meetings query: the meeting came from the Google calendar of someone on the not-synced list (synced before they
    were, or owned by them). It's theirs and its invitees', never an account's."""
    source = _col(m, "external_source")
    from_a_calendar = func.lower(func.coalesce(source, "")) == CALENDAR if source is not None else false()
    whose = [_from_unsynced(func.cast(c, String)) for c in (_col(m, "synced_by_user_id"), _col(m, "owner_user_id")) if c is not None]
    return and_(from_a_calendar, or_(*whose)) if whose else false()


def meeting_mapped(m: Any) -> ColumnElement:
    """For a meetings query: one of the account's people, or someone on its domain, is among the attendees. A meeting filed
    on an account or deal with no attendee list was put there by a person (notetakers file by attendees), so it's the team's. One
    from someone's Google calendar never is: a calendar files a slot with nobody else on it by its title."""
    attendees = _col(m, "attendees")
    if attendees is None:
        return false()
    filed = [c.is_not(None) for c in (_col(m, "company_id"), _col(m, "deal_id")) if c is not None]
    as_json = func.cast(attendees, JSONB)
    nobody_listed = func.coalesce(func.jsonb_array_length(case((func.jsonb_typeof(as_json) == "array", as_json))), 0) == 0
    source = _col(m, "external_source")
    from_a_calendar = func.lower(func.coalesce(source, "")) == CALENDAR if source is not None else false()
    by_hand = and_(nobody_listed, or_(*filed), ~from_a_calendar) if filed else false()
    shared = or_(by_hand, _mapped(func.lower(func.cast(attendees, String)), _account_of(None, _col(m, "deal_id"), _col(m, "company_id")), None, _col(m, "deal_id")))
    # What a not-synced person's Google calendar brought is theirs and its invitees', never an account's.
    return and_(shared, ~unsynced_calendar(m))


def meeting_theirs(m: Any, v: Viewer) -> ColumnElement:
    if v.user_id is None:
        return false()
    clauses = [c == v.user_id for c in (_col(m, "owner_user_id"), _col(m, "synced_by_user_id")) if c is not None]
    if v.pattern and (attendees := _col(m, "attendees")) is not None:
        clauses.append(func.lower(func.cast(attendees, String)).op("~")(v.pattern))
    return or_(*clauses) if clauses else false()


def meetings_seen(m: Any, v: Viewer) -> ColumnElement:
    """For a meetings query (``m``: the table or model): the clearly mapped ones, and the others the viewer is in."""
    return or_(meeting_mapped(m), meeting_theirs(m, v))


def _get(row: Any, name: str) -> Any:
    if isinstance(row, dict):
        return row.get(name) if name in row or name != "metadata" else row.get("event_metadata")
    value = getattr(row, name, None)
    if name == "metadata" and (value is None or isinstance(value, MetaData)):
        value = getattr(row, "event_metadata", None)
    return value


def is_email(row: Any) -> bool:
    """As ``_is_email``: an email with addresses, or one a mailbox logged."""
    if not any(str(_get(row, n) or "").lower() == "email" for n in ("type", "medium")):
        return False
    meta = _get(row, "metadata")
    logged = isinstance(meta, dict) and bool(meta.get("synced_by_user_id"))
    return logged or any(_get(row, n) for n in ("email_from", "email_to", "email_cc", "email_bcc"))


def sees_email(v: Viewer, row: Any, mapped: Iterable[Any] = ()) -> bool:
    """For a row already read: True unless it's an email that isn't clearly mapped (its id isn't in ``mapped``, from
    ``mapped_emails``) and the viewer wasn't on."""
    if not is_email(row) or _get(row, "id") in set(mapped):
        return True
    if v.user_id is None:
        return False
    meta = _get(row, "metadata")
    if isinstance(meta, dict) and str(meta.get("synced_by_user_id") or "") == str(v.user_id):
        return True
    if str(_get(row, "created_by_id") or "") == str(v.user_id):
        return True
    return v.on(*(_get(row, n) for n in ("email_from", "email_to", "email_cc", "email_bcc")))


def sees_meeting(v: Viewer, row: Any, mapped: Iterable[Any] = ()) -> bool:
    """For a meeting already read: clearly mapped (its id in ``mapped``, from ``mapped_meetings``) or the viewer is in it."""
    attendees = _get(row, "attendees")
    by_hand = not attendees and str(_get(row, "external_source") or "").lower() != CALENDAR
    if _get(row, "id") in set(mapped) or (by_hand and (_get(row, "company_id") or _get(row, "deal_id"))):
        return True
    if v.user_id is None:
        return False
    if any(str(_get(row, n) or "") == str(v.user_id) for n in ("owner_user_id", "synced_by_user_id")):
        return True
    return v.on(str(attendees) if attendees else None)


_activity_rows = table(
    "activities", column("id", UUID(as_uuid=True)), column("contact_id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)),
    column("email_from", String), column("email_to", String), column("email_cc", String), column("email_bcc", String),
    column("type", String), column("medium", String), column("metadata", JSONB),
)  # fmt: skip
_meeting_rows = table(
    "meetings", column("id", UUID(as_uuid=True)), column("company_id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)), column("attendees", JSONB),
    column("external_source", String), column("synced_by_user_id", UUID(as_uuid=True)), column("owner_user_id", UUID(as_uuid=True)),
)  # fmt: skip


async def mapped_emails(session: AsyncSession, ids: Iterable[Any]) -> set[Any]:
    """Which of these activities are clearly mapped emails, for rows already read (``sees_email``'s ``mapped``)."""
    wanted = [i for i in ids if i is not None]
    if not wanted:
        return set()
    a = _activity_rows
    return set((await session.scalars(select(a.c.id).where(a.c.id.in_(wanted), email_mapped(a)))).all())


async def unmapped_emails(session: AsyncSession, ids: Iterable[Any]) -> set[Any]:
    """Which of these activities are emails someone could be on (addresses or a mailbox) that aren't clearly mapped: read
    from the table itself, so a caller that selected only a few columns still gets the right answer."""
    wanted = [i for i in ids if i is not None]
    if not wanted:
        return set()
    a = _activity_rows
    return set((await session.scalars(select(a.c.id).where(a.c.id.in_(wanted), _is_email(a), ~email_mapped(a)))).all())


async def mapped_meetings(session: AsyncSession, ids: Iterable[Any]) -> set[Any]:
    wanted = [i for i in ids if i is not None]
    if not wanted:
        return set()
    m = _meeting_rows
    return set((await session.scalars(select(m.c.id).where(m.c.id.in_(wanted), meeting_mapped(m)))).all())


async def reply_alert_shown(session: AsyncSession, n: Any, viewer_id: uuid.UUID) -> ColumnElement:
    """For a notifications query (``n``: the table): a "replied" alert about mail a mailbox logged shows as it was raised when
    the mail is clearly the account's, and otherwise only to someone on that email. Campaign replies (Instantly, the outreach
    inboxes) aren't anyone's mailbox and show as before."""
    a = _activities
    copies = select(a.c.email_message_id).where(a.c.email_message_id == func.substr(n.c.dedup_key, len(REPLY_KEY) + 1), _synced_by(a.c.metadata) != "")
    theirs = copies.where(or_(email_mapped(a), email_theirs(a, await viewer(session, viewer_id))))
    about_mail = and_(n.c.type == REPLY_ALERT, func.coalesce(n.c.dedup_key, "").startswith(REPLY_KEY))
    return not_(and_(about_mail, exists(copies), ~exists(theirs)))

