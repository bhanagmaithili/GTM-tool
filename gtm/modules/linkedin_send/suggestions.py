"""Addresses learned from reads, and "Is this them?" suggestions (Rakesh, 12 Nov 2026).

Learned: a member id, a Sales Navigator lead or a changed slug that a read paired with a prospect, for one rep. Suggested: a read row that may be a prospect but isn't certain
(a name that fits at a company the headline doesn't confirm, two prospects that could fit, a prospect outside the rep's own people). The rep answers once on their catch-up card:
yes saves the address and settles the step the read proves; no is final for that pair. Address keys are kept for good; the name, headline and company a read showed are kept only on a PENDING suggestion (so the card can show both sides) and cleared the moment the rep answers."""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_send import names
from gtm.modules.linkedin_send.models_match import LinkedInLearnedAddressRecord as _L, LinkedInSuggestionRecord as _S
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.types import UtcDatetime, utc_now_naive

MEMBER_ID = re.compile(r"^/in/ac[owa][a-z0-9_-]{12,}$")
KINDS = ("invite", "connected", "message")


def address_kind(key: str, kind: str | None = None) -> str:
    """What sort of address this key is: a member id, a Sales Navigator lead, or (any other /in/ slug) a changed slug."""
    if (kind or "").lower() == "member_id" or MEMBER_ID.match(key):
        return "member_id"
    return "sales_nav" if key.startswith("/sales/lead/") else "slug_change"


async def learn(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, key: str, kind: str, now: datetime, *, replace: bool = False) -> None:
    stmt = insert(_L).values(id=uuid.uuid4(), rep_user_id=rep_id, address_key=key[:500], contact_id=contact_id, kind=kind, created_at=now)
    if replace:
        stmt = stmt.on_conflict_do_update(index_elements=["rep_user_id", "address_key"], set_={"contact_id": contact_id, "kind": kind})
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=["rep_user_id", "address_key"])
    await session.execute(stmt)


async def learned_for(session: AsyncSession, rep_id: uuid.UUID, keys: set[str]) -> dict[str, uuid.UUID]:
    if not keys:
        return {}
    rows = (await session.execute(select(_L.address_key, _L.contact_id).where(_L.rep_user_id == rep_id, _L.address_key.in_(keys)))).all()
    return {key: contact_id for key, contact_id in rows}


async def dismissed_pairs(session: AsyncSession, rep_id: uuid.UUID) -> set[tuple[uuid.UUID, str]]:
    """The (prospect, address) pairs the rep has said are not the same person."""
    return {(contact_id, key) for contact_id, key in (await session.execute(select(_S.contact_id, _S.address_key).where(_S.rep_user_id == rep_id, _S.status == "no"))).all()}


async def open_or_dismissed(session: AsyncSession, rep_id: uuid.UUID, key: str) -> bool:
    """A suggestion for this address is open or was answered No: the rep's answer decides, so nothing else may match the row by name."""
    return await session.scalar(select(_S.id).where(_S.rep_user_id == rep_id, _S.address_key == key[:500], _S.status.in_(("pending", "no"))).limit(1)) is not None


async def was_answered_no(session: AsyncSession, rep_id: uuid.UUID, key: str) -> bool:
    """The rep answered No for this address: that decides, nothing else may match the row by name. A still-open question does not (a unique name with the rep's own message settles it and the question goes away)."""
    return await session.scalar(select(_S.id).where(_S.rep_user_id == rep_id, _S.address_key == key[:500], _S.status == "no").limit(1)) is not None


def _cut(value: str | None) -> str | None:
    text = (value or "").strip()[:200].strip()
    return text or None


async def suggest(
    session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, key: str, kind: str, seen_on: date | None, now: datetime,
    read_name: str | None = None, read_headline: str | None = None, read_company: str | None = None,
) -> None:
    """One pending suggestion per rep, prospect and address. A pair already answered stays answered. What the read showed (name, headline, company; each cut to 200) is kept on a pending row only."""
    name, headline = _cut(read_name), _cut(read_headline)
    company = _cut(read_company) or _cut(names.company_of_headline(headline))
    stmt = insert(_S).values(id=uuid.uuid4(), rep_user_id=rep_id, contact_id=contact_id, address_key=key[:500], kind=kind, seen_on=seen_on, first_seen_at=now, status="pending", read_name=name, read_headline=headline, read_company=company)
    ex = stmt.excluded
    await session.execute(stmt.on_conflict_do_update(
        index_elements=["rep_user_id", "contact_id", "address_key"],
        set_={"seen_on": func.coalesce(ex.seen_on, _S.seen_on), "read_name": func.coalesce(ex.read_name, _S.read_name), "read_headline": func.coalesce(ex.read_headline, _S.read_headline), "read_company": func.coalesce(ex.read_company, _S.read_company)},
        where=(_S.status == "pending") & (ex.seen_on.is_not(None) | ex.read_name.is_not(None) | ex.read_headline.is_not(None)),
    ))  # fmt: skip


class ReadSide(BaseModel):
    name: str | None = Field(None, description="The name Watchtower read on LinkedIn (kept only while the question is open).")
    headline: str | None = None
    company: str | None = Field(None, description="The part of the headline after 'at' or '@', when there is one.")
    linkedin_url: str | None = Field(None, description="https://www.linkedin.com/in/<slug> only when the address read is a public slug; None for a member id or a Sales Navigator lead.")
    kind_label: str = Field(description="'seen as a pending invitation', 'seen as a connection' or 'seen in a message'.")
    seen_on: date | None = None


class CrmSide(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None = None
    company: str | None = None
    account_id: uuid.UUID | None = None
    crm_path: str = Field(description="/prospects/<id>")
    linkedin_url: str | None = Field(None, description="The LinkedIn address stored on the prospect.")


class WhySide(BaseModel):
    name_matches: bool = True
    company_matches: bool = Field(False, description="The LinkedIn headline mentions the CRM company.")


class HeldLine(BaseModel):
    label: str = Field(description="LinkedIn's day label for the message (Today / Nov 12), as read.")
    text: str = Field(description="What they wrote. Held for this rep only, for up to 14 days or until they answer: Yes saves it to the person's timeline, No deletes it.")


class SuggestionItem(BaseModel):
    id: uuid.UUID
    contact_id: uuid.UUID
    name: str = Field(description="The CRM person's name.")
    company: str | None = None
    kind: Literal["invite", "connected", "message"] = Field(description="What the read showed: a pending invitation, a connection, or a conversation.")
    seen_on: date | None = Field(None, description="The day it happened as far as LinkedIn said, else the day it was first read.")
    first_seen_at: UtcDatetime
    read: ReadSide
    crm: CrmSide
    why: WhySide
    held: list[HeldLine] = Field(default_factory=list, description="What the other person wrote in the conversation that raised the question (\"What they wrote\"), so the rep can tell who it is. Only on the rep's own card; empty when nothing is held.")


class Suggestions(BaseModel):
    items: list[SuggestionItem]


class SuggestionAnswer(BaseModel):
    answer: Literal["yes", "no"]


KIND_LABEL = {"invite": "seen as a pending invitation", "connected": "seen as a connection", "message": "seen in a message"}
_PUBLIC_SLUG = re.compile(r"^/in/[a-z0-9%._-]+$")


def public_profile_url(key: str) -> str | None:
    """The LinkedIn page for an address key, only when it is a public /in/<slug>: a member id or a Sales Navigator lead gives no link."""
    if _PUBLIC_SLUG.match(key) and not MEMBER_ID.match(key):
        return f"https://www.linkedin.com{key}"
    return None


async def pending(session: AsyncSession, rep_id: uuid.UUID) -> Suggestions:
    rows = (await session.execute(
        select(_S, ProspectRecord.first_name, ProspectRecord.last_name, ProspectRecord.title, ProspectRecord.linkedin_url, ProspectRecord.company_id, AccountRecord.name)
        .join(ProspectRecord, ProspectRecord.id == _S.contact_id).outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
        .where(_S.rep_user_id == rep_id, _S.status == "pending").order_by(_S.first_seen_at, _S.id).limit(200)
    )).all()  # fmt: skip
    items = []
    from gtm.modules.linkedin_send import held_text  # imports replies_in, which reaches this module through the matcher

    held = await held_text.held_for(session, [row.id for row, *_ in rows], utc_now_naive())
    for row, first, last, title, crm_url, account_id, company in rows:
        name = f"{first or ''} {last or ''}".strip() or "Someone"
        seen_on = row.seen_on or row.first_seen_at.date()
        items.append(SuggestionItem(
            id=row.id, contact_id=row.contact_id, name=name, company=company, kind=row.kind, seen_on=seen_on, first_seen_at=row.first_seen_at,
            read=ReadSide(name=row.read_name, headline=row.read_headline, company=row.read_company, linkedin_url=public_profile_url(row.address_key), kind_label=KIND_LABEL.get(row.kind, row.kind), seen_on=seen_on),
            crm=CrmSide(id=row.contact_id, name=name, title=title, company=company, account_id=account_id, crm_path=f"/prospects/{row.contact_id}", linkedin_url=crm_url),
            why=WhySide(name_matches=True, company_matches=bool(company and row.read_headline and names.company_corroborated(company, row.read_headline))),
            held=[HeldLine(label=label, text=words) for label, words in held.get(row.id, [])],
        ))  # fmt: skip
    return Suggestions(items=items)


async def answer(session: AsyncSession, rep_id: uuid.UUID, suggestion_id: uuid.UUID, said: str, now: datetime) -> None:
    """Yes: the address is theirs from now on, and the connect step the read proves is settled. No: never suggested again for this pair."""
    row = await session.get(_S, suggestion_id, with_for_update=True)
    if row is None or row.rep_user_id != rep_id:
        raise NotFound("That isn't one of your suggestions.")
    if row.status != "pending":
        raise Unprocessable("You've already answered that one.")
    row.status, row.answered_at = said, now
    row.read_name = row.read_headline = row.read_company = None  # the question is closed: what LinkedIn showed is not kept
    if said == "yes":
        from gtm.modules.linkedin_send import seen as reads  # seen imports models only; imported when used

        await learn(session, rep_id, row.contact_id, row.address_key, address_kind(row.address_key), now, replace=True)
        if row.kind in reads.SOURCE_OF:
            await reads.note(session, rep_id, row.contact_id, row.kind, row.seen_on or row.first_seen_at.date(), reads.SOURCE_OF[row.kind], now)
        await session.flush()
        await reads.reconcile(session, now)  # the same pass that runs every minute: this person's connect step is now proven
    from gtm.modules.linkedin_send import held_text

    if said == "yes":
        await held_text.release(session, rep_id, row, now)  # what they wrote while the question was open becomes their replies, once
    else:
        await held_text.discard(session, rep_id, row.address_key, row.id)  # No: deleted at once
    await session.commit()
