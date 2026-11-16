"""Approved client facts: who may do what, what makes a fact usable, and the check content uses. Nothing here sends anything; an account is only read."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import customers
from gtm.modules.client_facts import anonymise, chain
from gtm.modules.client_facts.models import ClientFactEventRecord as Event
from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.client_facts.schemas import ClientFact, ClientFactDetail, CustomerRef, FactEvent, StudioFact, UseCheck, web_link
from gtm.modules.marketing.tables import companies
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

FIELDS = ("kind", "named", "anonymised_name", "claim", "value", "source_url", "approver_id", "expires_on", "notes")
CONTENT = ("kind", "named", "anonymised_name", "claim", "value", "source_url", "expires_on")  # what an approval covers: changing one of these sends an approved fact back to draft
LABELS = {"kind": "kind", "named": "naming", "anonymised_name": "anonymised name", "claim": "claim", "value": "value", "source_url": "source", "approver_id": "approver", "expires_on": "expires on", "notes": "notes"}
UNCONFIRMED = "UNCONFIRMED: do not present as approved"


def require_marketing(actor: Actor) -> None:
    """Every endpoint starts here: the Marketing team (and admins), never Sales or Partnerships."""
    if not actor.can("marketing_workspace"):
        raise Forbidden("Approved facts are for the Marketing team.")


def today() -> date:
    return utc_now_naive().date()


def effective(fact: Fact, now: date | None = None) -> str:
    """The status as of today: an approved fact past its end date has expired."""
    if fact.status == "approved" and fact.expires_on is not None and fact.expires_on < (now or today()):
        return "expired"
    return fact.status


def usable(fact: Fact) -> bool:
    return effective(fact) == "approved"


def tidy(value: str | None) -> str | None:
    return (value or "").strip() or None


async def need_customer(session: AsyncSession, account_id: uuid.UUID) -> None:
    """Customers are worked out from Sales deals, read-only: run that one read as the Sales workspace, then go back."""
    before = workspace.current(session)
    workspace.scope(session, workspace.SALES)
    try:
        ok = account_id in await customers.customers_among(session, {account_id})
    finally:
        workspace.scope(session, before)
    if not ok:
        raise Unprocessable("That account isn't a customer yet: facts are recorded for accounts with a Closed Won deal.")


async def need_account(session: AsyncSession, account_id: uuid.UUID) -> None:
    """A fact may be about any live account in the CRM (a Closed Won deal is not needed); the account is only read."""
    if (await session.execute(select(companies.c.id).where(companies.c.id == account_id, companies.c.deleted_at.is_(None)))).first() is None:
        raise NotFound("That account doesn't exist.")


async def customer_ids(session: AsyncSession, ids: set[uuid.UUID]) -> set[uuid.UUID]:
    before = workspace.current(session)
    workspace.scope(session, workspace.SALES)
    try:
        return await customers.customers_among(session, ids)
    finally:
        workspace.scope(session, before)


async def need_user(session: AsyncSession, user_id: uuid.UUID | None) -> None:
    if user_id is not None and await session.get(UserRecord, user_id) is None:
        raise NotFound("That approver doesn't exist.")


def _ref(row: UserRecord | None) -> PersonRef | None:
    return PersonRef(id=row.id, name=row.name) if row else None


async def _lookups(session: AsyncSession, facts: list[Fact]) -> tuple[dict, dict]:
    accounts = {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_({f.account_id for f in facts})))).all()} if facts else {}
    ids = {u for f in facts for u in (f.created_by_id, f.approver_id, f.approved_by_id) if u}
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    return accounts, people


async def items(session: AsyncSession, facts: list[Fact]) -> list[ClientFact]:
    accounts, people = await _lookups(session, facts)
    return [ClientFact(
        id=f.id, account=CustomerRef(id=f.account_id, name=accounts.get(f.account_id, "An account")) if f.account_id else None, customer=accounts.get(f.account_id) or f.customer_name or "A customer", named=f.named, anonymised_name=f.anonymised_name, external_id=f.external_id, kind=f.kind, claim=f.claim, value=f.value, source_url=f.source_url,
        status=effective(f), recorded_status=f.status, usable=usable(f), approver=_ref(people.get(f.approver_id)), approval_step=chain.step_text(f), approved_by=_ref(people.get(f.approved_by_id)), approved_at=f.approved_at,
        expires_on=f.expires_on, notes=f.notes, created_by=_ref(people.get(f.created_by_id)), created_at=f.created_at, updated_at=f.updated_at) for f in facts]  # fmt: skip


async def detail(session: AsyncSession, fact: Fact) -> ClientFactDetail:
    rows = (await session.scalars(select(Event).where(Event.fact_id == fact.id).order_by(Event.created_at, Event.id))).all()
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_({e.by_id for e in rows if e.by_id})))).all()} if rows else {}
    events = [FactEvent(id=e.id, kind=e.kind, by=_ref(people.get(e.by_id)), body=e.body, created_at=e.created_at) for e in rows]
    return ClientFactDetail(**(await items(session, [fact]))[0].model_dump(), events=events)


async def get(session: AsyncSession, fact_id: uuid.UUID) -> Fact:
    fact = await session.get(Fact, fact_id)
    if fact is None:
        raise NotFound("That fact doesn't exist.")
    return fact


def log(session: AsyncSession, fact: Fact, actor: Actor, kind: str, body: str | None = None) -> None:
    session.add(Event(fact_id=fact.id, kind=kind, by_id=actor.user_id, body=body, created_at=utc_now_naive()))
    fact.updated_at = utc_now_naive()


def describe(old: dict, new: dict) -> str | None:
    """'value: 14 weeks -> 6 weeks; source: (none) -> https://...' for what changed, None when nothing did."""
    shown = lambda v: ("named" if v else "anonymised") if isinstance(v, bool) else str(v) if v not in (None, "") else "(none)"  # noqa: E731
    parts = [f"{LABELS[f]}: {shown(old[f])} -> {shown(new[f])}" for f in FIELDS if old[f] != new[f]]
    return "; ".join(parts) or None


def need_open(fact: Fact) -> None:
    if fact.status == "retired":
        raise Conflict("A retired fact is final: record a new one.")


async def customer_names(session: AsyncSession, fact: Fact) -> list[str]:
    """Every way this fact's customer is likely to be written: the account's name and the typed one."""
    account = await session.scalar(select(companies.c.name).where(companies.c.id == fact.account_id)) if fact.account_id else None
    return anonymise.names_for(account, fact.customer_name)


async def need_display_clean(session: AsyncSession, fact: Fact) -> None:
    """The words that stand in for an anonymised customer must not name it."""
    if fact.anonymised_name and anonymise.mentions(fact.anonymised_name, await customer_names(session, fact)):
        raise Unprocessable("The anonymised name still names the customer: describe them without the name.")


def check_approvable(fact: Fact, actor: Actor, names: list[str] | None = None) -> None:
    """Approval needs the number and where it came from, a live end date, and someone other than the author (an admin may approve their own)."""
    if fact.status != "draft":
        raise Conflict("Only a draft fact can be approved.")
    if not fact.value:
        raise Unprocessable("Add the number or figure before approving.")
    if not fact.source_url:
        raise Unprocessable("Add the source before approving: a link to where the customer said it.")
    if not web_link(fact.source_url):
        raise Unprocessable("The source isn't a web link (it must start with http:// or https://): change it before approving.")
    if fact.expires_on is not None and fact.expires_on < today():
        raise Unprocessable("That fact has already expired: change its end date first.")
    if not fact.named and (anonymise.mentions(fact.claim, names or []) or anonymise.mentions(fact.value, names or [])):
        raise Unprocessable("This fact is anonymised but its wording still names the customer: rewrite it without the name.")
    if fact.approver_id is not None and actor.user_id != fact.approver_id and not actor.is_admin:
        raise Forbidden("Only the named approver or an admin approves this fact.")
    if fact.created_by_id == actor.user_id and not actor.is_admin:
        raise Conflict("Someone else has to approve this.")


async def for_studio(session: AsyncSession, account_id: uuid.UUID | None, confirmed_only: bool, customer_name: str | None = None) -> list[StudioFact]:
    """What a Studio run receives: each fact still in play with its confirmed flag, so an unconfirmed one is labelled, never presented as approved. Asked for by account, or by the typed customer name."""
    where = Fact.account_id == account_id if account_id else func.lower(Fact.customer_name) == (customer_name or "").strip().lower()
    rows = (await session.scalars(select(Fact).where(where, Fact.status != "retired").order_by(Fact.updated_at.desc(), Fact.id))).all()
    return await studio_facts(session, list(rows), confirmed_only)


async def studio_facts(session: AsyncSession, rows: list[Fact], confirmed_only: bool) -> list[StudioFact]:
    """The Studio form of these facts: an anonymised one never carries its customer's name, source or an unscrubbed wording."""
    accounts = {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_({f.account_id for f in rows if f.account_id})))).all()} if rows else {}
    out = []
    for f in rows:
        if not (usable(f) or not confirmed_only):
            continue
        shown_name = accounts.get(f.account_id) or f.customer_name or "A customer"
        stands_in = f.anonymised_name or anonymise.GENERIC
        names = anonymise.names_for(accounts.get(f.account_id), f.customer_name)
        out.append(StudioFact(
            id=f.id, customer=shown_name if f.named else stands_in, named=f.named, kind=f.kind,
            claim=f.claim if f.named else anonymise.scrub(f.claim, names, stands_in) or "", value=f.value if f.named else anonymise.scrub(f.value, names, stands_in),
            source_url=web_link(f.source_url) if f.named else None, confirmed=usable(f), label="Confirmed" if usable(f) else UNCONFIRMED, expires_on=f.expires_on))  # fmt: skip
    return out


async def use_check(session: AsyncSession, fact_ids: list[uuid.UUID]) -> UseCheck:
    """May content use all of these? Only approved, unexpired facts pass; each one that fails says why."""
    rows = {f.id: f for f in (await session.scalars(select(Fact).where(Fact.id.in_(set(fact_ids))))).all()}
    why = {"draft": "isn't approved yet", "expired": "has expired", "retired": "was retired"}
    reasons = []
    for fact_id in fact_ids:
        fact = rows.get(fact_id)
        if fact is None:
            reasons.append(f"{fact_id}: that fact doesn't exist")
        elif not usable(fact):
            reasons.append(f"{fact.claim[:60]}: {why[effective(fact)]}")
    return UseCheck(ok=not reasons, reasons=reasons)
