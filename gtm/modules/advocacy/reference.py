"""The reference program (D41): a pool of customers who may be named as a reference, a request that asks the Advocacy Agent (or, when it is off, a plain ranking) who fits a prospect, the
reference customer's account owner approving before anyone contacts them, a log of every use, and the 'call given' mark from synced meetings. Nothing here sends anything.

Safe defaults: only a pool entry with a granted, unexpired 'reference' permission is ever offered; the agent only ever sees tags, never names or contact details; the account owner is the
reference customer's AE; approval logs an ask (so the 90-day cool-down covers references too).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import String, column, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy import asks, permissions, reference_tasks, test_lead_guard
from gtm.modules.advocacy.models import AdvocacyAskRecord as Ask
from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.modules.advocacy.reference_models import ReferencePoolRecord as Pool
from gtm.modules.advocacy.reference_models import ReferenceRequestRecord as Request
from gtm.modules.advocacy.reference_models import ReferenceUseRecord as Use
from gtm.modules.advocacy.reference_schemas import ReferenceCandidate, PoolEntry, ReferenceRequest, ReferenceRequestDetail, ReferenceTally, UseLine
from gtm.modules.advocacy.schemas import AdvocacyCustomerRef as CustomerRef
from gtm.modules.marketing.tables import companies
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

OPEN = ("asking_agent", "proposed", "waiting_owner", "approved")
_meetings = table("meetings", column("id", UUID), column("company_id", UUID), column("workspace", String), column("scheduled_at"), column("status", String), column("is_internal"), column("attendees", JSONB))
TOP = 5


def tidy_tags(values: list[str] | None) -> list[str]:
    seen: list[str] = []
    for value in values or []:
        word = " ".join(str(value).split()).strip()[:60]
        if word and word.lower() not in {s.lower() for s in seen}:
            seen.append(word)
    return seen


def tidy_email(value: str | None) -> str | None:
    email = (value or "").strip().lower()
    if email and ("@" not in email or " " in email):
        raise Unprocessable("That isn't an email address.")
    return email or None


async def log(session: AsyncSession, request: Request, kind: str, by: uuid.UUID | None, body: str | None, now: datetime, pool_id: uuid.UUID | None = None) -> None:
    session.add(Use(request_id=request.id, pool_id=pool_id or request.pool_id, kind=kind, by_id=by, body=body, created_at=now))


# ── the pool ─────────────────────────────────────────────────────────────────────────────

async def reference_permissions(session: AsyncSession, account_ids: set[uuid.UUID]) -> dict[uuid.UUID, Permission]:
    """Each account's 'reference' permission as it stands now: the NEWEST row decides. A later withdrawal, decline or request blocks an older grant; an older row never replaces a newer one."""
    if not account_ids:
        return {}
    rows = (await session.scalars(select(Permission).where(Permission.account_id.in_(account_ids), Permission.kind == "reference").order_by(Permission.updated_at.desc(), Permission.created_at.desc()))).all()
    best: dict[uuid.UUID, Permission] = {}
    for row in rows:
        best.setdefault(row.account_id, row)
    return best


def why_not(entry: Pool, permission: Permission | None) -> str | None:
    if entry.status != "in_pool":
        return f"This customer is {entry.status.replace('_', ' ')}."
    if permission is None:
        return "No reference permission is on record for this customer."
    state = permissions.effective(permission)
    if state != "granted":
        return f"Their reference permission is {state}."
    return None


async def names_of(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    return {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_(ids)))).all()} if ids else {}


async def pool_items(session: AsyncSession, rows: list[Pool]) -> list[PoolEntry]:
    names = await names_of(session, {r.account_id for r in rows})
    perms = await reference_permissions(session, {r.account_id for r in rows})
    out = []
    for r in rows:
        reason = why_not(r, perms.get(r.account_id))
        out.append(PoolEntry(
            id=r.id, account=CustomerRef(id=r.account_id, name=names.get(r.account_id, "An account")), status=r.status, contact_name=r.contact_name, contact_title=r.contact_title, contact_email=r.contact_email,
            industry=r.industry, region=r.region, use_cases=list(r.use_cases or []), notes=r.notes, times_used=r.times_used, calls_given=r.calls_given, last_used_on=r.last_used_on, usable=reason is None, why_not=reason))  # fmt: skip
    return out


async def get_entry(session: AsyncSession, pool_id: uuid.UUID) -> Pool:
    row = await session.get(Pool, pool_id)
    if row is None:
        raise NotFound("That customer isn't in the reference pool.")
    return row


async def usable_entries(session: AsyncSession) -> list[Pool]:
    """The pool entries that may be offered today."""
    rows = list((await session.scalars(select(Pool).where(Pool.status == "in_pool"))).all())
    perms = await reference_permissions(session, {r.account_id for r in rows})
    usable = [r for r in rows if why_not(r, perms.get(r.account_id)) is None]
    return [r for r in usable if not (await test_lead_guard.email_is_test_lead(session, r.contact_email) or await test_lead_guard.account_is_test(session, r.account_id))]  # a test lead is never offered


async def tally(session: AsyncSession) -> ReferenceTally:
    """The numbers the tiles read (the control panel binds them): customers in the pool, usable, requests still open, calls given."""
    rows = list((await session.scalars(select(Pool))).all())
    usable = len(await usable_entries(session))
    open_requests = len((await session.scalars(select(Request.id).where(Request.status.in_(OPEN)))).all())
    return ReferenceTally(pool=len([r for r in rows if r.status != "retired"]), usable=usable, requests_open=open_requests, calls_given=sum(r.calls_given for r in rows))


# ── ranking: the plain fallback, and the check on whatever the agent proposes ───────────────

def score(entry: Pool, request: Request, today: date) -> tuple[float, str]:
    """How well this customer fits: industry, region and use case match, less for a customer used often or lately."""
    points, bits = 0.0, []
    if request.industry and (entry.industry or "").lower() == request.industry.lower():
        points += 3
        bits.append(f"same industry ({entry.industry})")
    if request.region and (entry.region or "").lower() == request.region.lower():
        points += 2
        bits.append(f"same region ({entry.region})")
    if request.use_case and request.use_case.lower() in {u.lower() for u in entry.use_cases or []}:
        points += 3
        bits.append(f"can speak to {request.use_case}")
    points -= min(entry.times_used, 10) * 0.1
    if entry.last_used_on and (today - entry.last_used_on).days < 30:
        points -= 1
        bits.append("used in the last 30 days")
    return round(points, 2), ", ".join(bits) or "in the pool, no tag matches"


async def rank_locally(session: AsyncSession, request: Request, today: date) -> list[dict[str, Any]]:
    scored = [(entry, *score(entry, request, today)) for entry in await usable_entries(session)]
    scored.sort(key=lambda item: (-item[1], item[0].times_used, str(item[0].id)))
    return [{"pool_id": str(entry.id), "score": points, "why": why} for entry, points, why in scored[:TOP]]


async def keep_valid(session: AsyncSession, found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Whatever the agent proposed, only customers usable today go on, at most five, best first."""
    allowed = {str(e.id) for e in await usable_entries(session)}
    seen, out = set(), []
    for item in found:
        key = str(item.get("pool_id") or "")
        if key in allowed and key not in seen:
            seen.add(key)
            try:
                points = float(item.get("score") or 0)
            except (TypeError, ValueError):
                points = 0.0
            out.append({"pool_id": key, "score": points, "why": str(item.get("why") or "Proposed by the Advocacy Agent")[:300]})
    return sorted(out, key=lambda i: -i["score"])[:TOP]


# ── requests ─────────────────────────────────────────────────────────────────────────────

async def owner_of(session: AsyncSession, account_id: uuid.UUID) -> uuid.UUID | None:
    return await session.scalar(select(companies.c.assigned_to_id).where(companies.c.id == account_id))


async def get(session: AsyncSession, request_id: uuid.UUID) -> Request:
    row = await session.get(Request, request_id)
    if row is None:
        raise NotFound("That reference request doesn't exist.")
    return row


def may_choose(actor: Actor, request: Request) -> bool:
    return request.status == "proposed" and (actor.is_admin or actor.user_id == request.requested_by_id)


def may_decide(actor: Actor, request: Request) -> bool:
    return request.status == "waiting_owner" and (actor.is_admin or actor.user_id == request.owner_id)


def may_mark_call(actor: Actor, request: Request) -> bool:
    return request.status == "approved" and (actor.is_admin or actor.user_id in (request.requested_by_id, request.owner_id))


async def request_items(session: AsyncSession, actor: Actor, rows: list[Request]) -> list[ReferenceRequest]:
    pool_ids = {uuid.UUID(c["pool_id"]) for r in rows for c in r.candidates or []} | {r.pool_id for r in rows if r.pool_id}
    pool = {p.id: p for p in (await session.scalars(select(Pool).where(Pool.id.in_(pool_ids)))).all()} if pool_ids else {}
    accounts = {p.account_id for p in pool.values()} | {r.for_account_id for r in rows if r.for_account_id}
    names = await names_of(session, accounts)
    user_ids = {u for u in [*(r.requested_by_id for r in rows), *(r.owner_id for r in rows), *[await owner_of(session, p.account_id) for p in pool.values()]] if u}
    people = {u.id: PersonRef(id=u.id, name=u.name) for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(user_ids)))).all()} if user_ids else {}

    async def candidate(item: dict[str, Any]) -> ReferenceCandidate | None:
        entry = pool.get(uuid.UUID(item["pool_id"]))
        if entry is None:
            return None
        boss = await owner_of(session, entry.account_id)
        return ReferenceCandidate(pool_id=entry.id, account=CustomerRef(id=entry.account_id, name=names.get(entry.account_id, "An account")), score=float(item.get("score") or 0), why=str(item.get("why") or ""),
                         owner=people.get(boss) if boss in people else None, times_used=entry.times_used, last_used_on=entry.last_used_on)  # fmt: skip

    out = []
    for r in rows:
        found = [c for c in [await candidate(item) for item in r.candidates or []] if c]
        chosen = next((c for c in found if c.pool_id == r.pool_id), None)
        out.append(ReferenceRequest(
            id=r.id, status=r.status, need=r.need, industry=r.industry, region=r.region, use_case=r.use_case,
            for_account=CustomerRef(id=r.for_account_id, name=names.get(r.for_account_id, "An account")) if r.for_account_id else None, requested_by=people.get(r.requested_by_id) if r.requested_by_id else None,
            agent_message=r.agent_message, candidates=found, chosen=chosen, owner=people.get(r.owner_id) if r.owner_id else None, decision_note=r.decision_note, decided_at=r.decided_at, call_given_on=r.call_given_on,
            can_choose=may_choose(actor, r), can_decide=may_decide(actor, r), can_mark_call=may_mark_call(actor, r), created_at=r.created_at))  # fmt: skip
    return out


async def detail(session: AsyncSession, actor: Actor, request: Request) -> ReferenceRequestDetail:
    base = (await request_items(session, actor, [request]))[0]
    lines = (await session.scalars(select(Use).where(Use.request_id == request.id).order_by(Use.created_at, Use.id))).all()
    ids = {u.by_id for u in lines if u.by_id}
    people = {u.id: PersonRef(id=u.id, name=u.name) for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    return ReferenceRequestDetail(**base.model_dump(), log=[UseLine(kind=u.kind, by=people.get(u.by_id) if u.by_id else None, body=u.body, created_at=u.created_at) for u in lines])


async def start(session: AsyncSession, actor: Actor, *, need: str, for_account_id: uuid.UUID | None, industry: str | None, region: str | None, use_case: str | None, now: datetime | None = None) -> Request:
    """Make the request and get candidates: from the Advocacy Agent when it is on, else ranked here at once. Either way the request is never lost."""
    from gtm.modules.advocacy import reference_slot  # noqa: PLC0415  (the slot reaches the Studio runner, which reaches this module)

    now = now or utc_now_naive()
    if for_account_id and (await names_of(session, {for_account_id})).get(for_account_id) is None:
        raise Unprocessable("That prospect account doesn't exist.")
    request = Request(id=uuid.uuid4(), requested_by_id=actor.user_id, for_account_id=for_account_id, need=need.strip(), industry=permissions.tidy(industry), region=permissions.tidy(region),
                      use_case=permissions.tidy(use_case), status="proposed", candidates=[], created_at=now, updated_at=now)  # fmt: skip
    session.add(request)
    await session.flush()
    await log(session, request, "requested", actor.user_id, request.need, now)
    why = await reference_slot.unavailable(session)
    if why is None:
        why = await reference_slot.queue(session, request, now)
    if why is None:
        request.status, request.agent_message = "asking_agent", "Asking the Advocacy Agent in Studio. Candidates will appear here."
    else:
        found = await rank_locally(session, request, now.date())
        request.candidates = found
        request.agent_message = f"{why} Ranked here by matching industry, region and use case." if found else f"{why} Nobody in the pool is usable today: add a customer with a granted reference permission."
        await log(session, request, "proposed", None, f"{len(found)} candidate(s), ranked here", now)
    return request


async def refuse_test_lead(session: AsyncSession, entry: Pool) -> None:
    """A test lead (or a ZZ TEST customer) is never a reference: nobody is asked to talk to a stand-in."""
    if await test_lead_guard.email_is_test_lead(session, entry.contact_email) or await test_lead_guard.account_is_test(session, entry.account_id):
        raise Unprocessable("That customer is a test lead: a test lead is never offered as a reference.")


async def choose(session: AsyncSession, actor: Actor, request: Request, pool_id: uuid.UUID, now: datetime | None = None) -> Request:
    """Pick one candidate: it must still be usable, its customer not asked inside the cool-down, and the account must have an owner to approve."""
    if not may_choose(actor, request):
        raise Forbidden("Only the person who made the request, or an admin, picks the reference, while it waits for a choice.")
    if str(pool_id) not in {c["pool_id"] for c in request.candidates or []}:
        raise Unprocessable("That customer isn't one of the candidates.")
    entry = await get_entry(session, pool_id)
    perms = await reference_permissions(session, {entry.account_id})
    reason = why_not(entry, perms.get(entry.account_id))
    if reason:
        raise Conflict(reason)
    await refuse_test_lead(session, entry)
    await asks.need_allowed(session, entry.account_id)
    owner = await owner_of(session, entry.account_id)
    if owner is None:
        raise Unprocessable("This customer's account has no owner, so nobody can approve. Ask the head of sales to assign one.")
    now = now or utc_now_naive()
    request.pool_id, request.owner_id, request.status, request.updated_at = pool_id, owner, "waiting_owner", now
    await log(session, request, "chosen", actor.user_id, "Picked; waiting for the account owner", now)
    from gtm.modules.dealcycle import tell  # noqa: PLC0415

    name = (await names_of(session, {entry.account_id})).get(entry.account_id, "a customer")
    await tell.bell(session, owner, "reference_request", f"Reference request: {name}", f"{actor.name} would like to use {name} as a reference ({request.need[:200]}). Nothing is sent to them until you approve.", None, now, dedupe=f"reference:{request.id}", side=workspace.SALES, url="/reference-requests")
    await reference_tasks.ask_owner(session, request, name, actor.name, now, entry.account_id)
    return request


async def approve(session: AsyncSession, actor: Actor, request: Request, now: datetime | None = None) -> Request:
    """The reference customer's account owner says yes. Everything is checked again, the ask is logged (cool-down), and the use is counted. Nobody is contacted by the CRM."""
    if not may_decide(actor, request):
        raise Forbidden("Only the reference customer's account owner, or an admin, answers this, while it waits for them.")
    entry = await get_entry(session, request.pool_id) if request.pool_id else None
    if entry is None:
        raise Conflict("The chosen customer is no longer in the pool.")
    perms = await reference_permissions(session, {entry.account_id})
    reason = why_not(entry, perms.get(entry.account_id))
    if reason:
        raise Conflict(reason)
    await refuse_test_lead(session, entry)
    await asks.need_allowed(session, entry.account_id)
    now = now or utc_now_naive()
    prospect = (await names_of(session, {request.for_account_id})).get(request.for_account_id) if request.for_account_id else None
    ask = Ask(id=uuid.uuid4(), account_id=entry.account_id, kind="reference", status="asked", asked_by_id=request.requested_by_id, asked_on=now.date(), contact_name=entry.contact_name,
              note=f"Reference for {prospect}" if prospect else "Reference call", created_at=now, updated_at=now)  # fmt: skip
    session.add(ask)
    await session.flush()
    request.ask_id, request.status, request.decided_by_id, request.decided_at, request.updated_at = ask.id, "approved", actor.user_id, now, now
    entry.times_used, entry.last_used_on, entry.updated_at = entry.times_used + 1, now.date(), now
    await log(session, request, "approved", actor.user_id, "Approved by the account owner", now)
    await reference_tasks.close(session, request, now, ("answer",))
    await reference_tasks.hold_call(session, request, (await names_of(session, {entry.account_id})).get(entry.account_id, "the customer"), now, entry.account_id)
    return request


async def decline(session: AsyncSession, actor: Actor, request: Request, note: str | None, now: datetime | None = None) -> Request:
    if not may_decide(actor, request):
        raise Forbidden("Only the reference customer's account owner, or an admin, answers this, while it waits for them.")
    now = now or utc_now_naive()
    request.status, request.decided_by_id, request.decided_at, request.decision_note, request.updated_at = "declined", actor.user_id, now, permissions.tidy(note), now
    await log(session, request, "declined", actor.user_id, request.decision_note or "Declined by the account owner", now)
    await reference_tasks.close(session, request, now)
    return request


async def cancel(session: AsyncSession, actor: Actor, request: Request, now: datetime | None = None) -> Request:
    if request.status not in ("asking_agent", "proposed", "waiting_owner") or not (actor.is_admin or actor.user_id == request.requested_by_id):
        raise Forbidden("Only the person who made the request, or an admin, cancels it, before it is approved.")
    now = now or utc_now_naive()
    request.status, request.updated_at = "cancelled", now
    await log(session, request, "cancelled", actor.user_id, "Cancelled", now)
    await reference_tasks.close(session, request, now)
    return request


# ── 'Call given' ─────────────────────────────────────────────────────────────────────────

async def mark_call(session: AsyncSession, request: Request, *, on: date, meeting_id: uuid.UUID | None, by: uuid.UUID | None, now: datetime, why: str) -> None:
    entry = await session.get(Pool, request.pool_id) if request.pool_id else None
    request.status, request.call_given_on, request.call_meeting_id, request.updated_at = "call_given", on, meeting_id, now
    if entry is not None:
        entry.calls_given += 1
        entry.updated_at = now
    await log(session, request, "call_given", by, why, now)
    await reference_tasks.close(session, request, now)


async def mark_by_hand(session: AsyncSession, actor: Actor, request: Request, *, on: date | None, meeting_id: uuid.UUID | None, now: datetime | None = None) -> Request:
    if not may_mark_call(actor, request):
        raise Forbidden("Only the person who made the request, the account owner or an admin marks the call given, once it is approved.")
    now = now or utc_now_naive()
    day = on or now.date()
    if day > now.date():
        raise Unprocessable("A call can't be dated in the future.")
    await mark_call(session, request, on=day, meeting_id=meeting_id, by=actor.user_id, now=now, why="Marked by hand")
    return request


def _emails(attendees: Any) -> set[str]:
    return {str(a.get("email") or "").strip().lower() for a in (attendees if isinstance(attendees, list) else []) if isinstance(a, dict)} - {""}


async def mark_calls_given(session: AsyncSession, now: datetime | None = None) -> int:
    """For the meeting job: an approved request becomes 'call given' when a held, external meeting (from the calendar or tl;dv) after the approval has the reference contact among its attendees
    and is at the prospect's account (or has no account yet). The caller commits."""
    now = now or utc_now_naive()
    waiting = list((await session.scalars(select(Request).where(Request.status == "approved", Request.pool_id.is_not(None)))).all())
    if not waiting:
        return 0
    pool = {p.id: p for p in (await session.scalars(select(Pool).where(Pool.id.in_({r.pool_id for r in waiting})))).all()}
    since = min(r.decided_at or r.created_at for r in waiting)
    rows = (await session.execute(
        select(_meetings.c.id, _meetings.c.company_id, _meetings.c.scheduled_at, _meetings.c.attendees)
        .where(_meetings.c.workspace == workspace.SALES, _meetings.c.status == "completed", _meetings.c.is_internal.is_not(True), _meetings.c.scheduled_at >= since, _meetings.c.scheduled_at <= now).order_by(_meetings.c.scheduled_at).limit(5000)
    )).all()  # fmt: skip
    marked = 0
    for request in waiting:
        email = (pool[request.pool_id].contact_email or "").lower() if request.pool_id in pool else ""
        if not email:
            continue
        start = request.decided_at or request.created_at
        for meeting in rows:
            if meeting.scheduled_at < start or email not in _emails(meeting.attendees):
                continue
            if request.for_account_id and meeting.company_id not in (request.for_account_id, None):
                continue
            # The AE's own meeting at the reference customer (a review, a QBR) is not the reference call.
            if meeting.company_id is not None and meeting.company_id == pool[request.pool_id].account_id:
                continue
            await mark_call(session, request, on=meeting.scheduled_at.date(), meeting_id=meeting.id, by=None, now=now, why="Found in a synced meeting")
            marked += 1
            break
    return marked
