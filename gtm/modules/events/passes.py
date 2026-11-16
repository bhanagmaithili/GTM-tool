"""Event passes: nominate, approve in order, then Marketing arranges. Nothing here is automatic: a suggestion is never nominated, and the Marketing task
is only made once the last approver has said yes.

The package's pass count (``passes_included``, per event) limits the nominations; a sponsored ticket is outside it. The approver chain is data in the event
settings (``pass_approvers``); with none set the roles in ``PASS_DEFAULT_ROLES`` may approve. Each step records who and when.
"""
from __future__ import annotations

import uuid
from datetime import datetime


from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events import accounts_match as match
from gtm.modules.events import accounts_service as service
from gtm.modules.events import accounts_vocab as v
from gtm.modules.events.passes_models import EventPassHistoryRecord as H
from gtm.modules.events.passes_models import EventPassRecord as P
from gtm.modules.events.passes_models import EventPassSuggestionRecord
from gtm.modules.events.passes_schemas import EventPass, PassHistoryLine, PassList, PassNominate
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

# state -> (the step that moves it on, the state it moves to)
NEXT = {"nominated": ("head_of_sales", "approved_by_head_of_sales"), "approved_by_head_of_sales": ("final", "approved_by_rakesh")}
TASK_SOURCE, TASK_ACTION = "events", "arrange_event_pass"


async def included_for(session: AsyncSession, event_id: uuid.UUID) -> int:
    raw = (await load_settings(session)).event_sweeps or {}
    return int((raw.get("passes_included") or {}).get(str(event_id), 0))


async def set_included(session: AsyncSession, event_id: uuid.UUID, count: int, actor_id: uuid.UUID) -> None:
    await service.event_of(session, event_id)
    row = await load_settings(session)
    mine = {**((row.event_sweeps or {}).get("passes_included") or {}), str(event_id): count}
    row.event_sweeps = {**(row.event_sweeps or {}), "passes_included": mine}
    row.updated_by_id, row.updated_at = actor_id, utc_now_naive()
    await session.commit()


async def may_take_step(session: AsyncSession, actor: Actor, step: str) -> bool:
    cfg = (await service.settings_of(session)).pass_approvers.get(step) or []
    return actor.user_id in cfg if cfg else actor.role in v.PASS_DEFAULT_ROLES[step]


async def _pass(session: AsyncSession, event_id: uuid.UUID, pass_id: uuid.UUID) -> P:
    found = await session.get(P, pass_id)
    if found is None or found.event_id != event_id:
        raise NotFound("That pass doesn't exist.")
    return found


def _log(session: AsyncSession, item: P, actor_id: uuid.UUID | None, note: str | None, at: datetime) -> None:
    session.add(H(id=uuid.uuid4(), pass_id=item.id, workspace=item.workspace, state=item.state, actor_id=actor_id, at=at, note=(note or "").strip() or None))


async def nominate(session: AsyncSession, event_id: uuid.UUID, actor_id: uuid.UUID, body: PassNominate, now: datetime | None = None) -> P:
    """Sales puts a person forward. Counted against the package unless it is a sponsored ticket; never from a suggestion by itself."""
    at = now or utc_now_naive()
    await service.event_of(session, event_id)
    prospect = await session.get(ProspectRecord, body.prospect_id) if body.prospect_id else None
    if body.prospect_id and prospect is None:
        raise NotFound("That prospect doesn't exist.")
    company_id = body.company_id or (prospect.company_id if prospect else None)
    if company_id and await session.get(AccountRecord, company_id) is None:
        raise NotFound("That account doesn't exist.")
    person = " ".join(x for x in ((prospect.first_name, prospect.last_name) if prospect else (body.person or "",)) if x).strip()
    if not person:
        raise Unprocessable("Name the person: pick a prospect or type a name.")
    live = (await session.scalars(select(P).where(P.event_id == event_id, P.state != "declined", workspace.mine(P.workspace, session)))).all()
    if any((body.prospect_id and p.prospect_id == body.prospect_id) or (not body.prospect_id and p.person.lower() == person.lower() and p.company_id == company_id) for p in live):
        raise Conflict("That person is already nominated for this event.")
    if not body.sponsored and sum(1 for p in live if not p.sponsored) >= await included_for(session, event_id):
        raise Unprocessable("The package's passes are all taken. Raise the number in the event's settings, or nominate a sponsored ticket for Rakesh to approve.")
    item = P(id=uuid.uuid4(), event_id=event_id, workspace=workspace.current(session), company_id=company_id, prospect_id=body.prospect_id, person=person, nominated_by=actor_id, state="nominated", sponsored=body.sponsored, created_at=at, updated_at=at)
    session.add(item)
    await session.flush()
    _log(session, item, actor_id, None, at)
    await session.commit()
    return item


async def _marketing_owner(session: AsyncSession) -> uuid.UUID | None:
    for role in ("marketing_head", "marketing"):
        found = await session.scalar(select(UserRecord.id).where(UserRecord.role == role, UserRecord.is_active.is_(True)).order_by(UserRecord.name).limit(1))
        if found:
            return found
    return None


async def _make_task(session: AsyncSession, item: P, event_name: str, escalation: list[str], at: datetime) -> uuid.UUID:
    task_id = uuid.uuid4()
    entity, entity_id = ("company", item.company_id) if item.company_id else ("contact", item.prospect_id) if item.prospect_id else ("event", item.event_id)
    body = f"Arrange {item.person}'s pass for {event_name}: register them with the organiser and confirm with the invitee." + (f" If nobody acts it goes up to: {', '.join(escalation)}." if escalation else "")
    await session.execute(
        text("INSERT INTO tasks (id, entity_type, entity_id, task_type, title, description, status, priority, source, recommended_action, system_key, due_at, assigned_to_id, created_at, updated_at) "
             "VALUES (:id, :entity, :entity_id, 'system', :title, :body, 'open', 'high', :source, :action, :key, :now, :owner, :now, :now)"),
        {"id": task_id, "entity": entity, "entity_id": entity_id, "title": f"Arrange pass: {item.person} ({event_name})"[:500], "body": body, "source": TASK_SOURCE, "action": TASK_ACTION, "key": f"event_pass:{item.id}", "owner": await _marketing_owner(session), "now": at},
    )  # fmt: skip
    return task_id


async def approve(session: AsyncSession, actor: Actor, event_id: uuid.UUID, pass_id: uuid.UUID, note: str | None = None, now: datetime | None = None) -> P:
    """The next approver in the chain says yes. After the last one, and only then, Marketing gets a task to arrange the ticket."""
    at = now or utc_now_naive()
    item = await _pass(session, event_id, pass_id)
    if item.state not in NEXT:
        raise Conflict("This pass has nothing left to approve.")
    step, target = NEXT[item.state]
    if not await may_take_step(session, actor, step):
        raise Forbidden("This approval isn't part of your role. The event settings say who approves each step.")
    item.state, item.updated_at = target, at
    _log(session, item, actor.user_id, note, at)
    if target == "approved_by_rakesh":
        event = await service.event_of(session, event_id)
        item.task_id = await _make_task(session, item, event.name, (await service.settings_of(session)).task_escalation.get("marketing", []), at)
    await session.commit()
    return item


async def marketing_step(session: AsyncSession, actor: Actor, event_id: uuid.UUID, pass_id: uuid.UUID, target: str, note: str | None, now: datetime | None = None) -> P:
    """Marketing records that the ticket is arranged, then that the person confirmed. Only after both approvals."""
    at = now or utc_now_naive()
    item = await _pass(session, event_id, pass_id)
    need = {"arranged": "approved_by_rakesh", "confirmed_attending": "arranged"}[target]
    if item.state != need:
        raise Conflict(f"This pass is {item.state.replace('_', ' ')}; it has to be {need.replace('_', ' ')} first.")
    item.state, item.updated_at = target, at
    _log(session, item, actor.user_id, note, at)
    if target == "arranged" and item.task_id:
        await session.execute(text("UPDATE tasks SET status = 'completed', completed_at = :at, updated_at = :at WHERE id = :id"), {"id": item.task_id, "at": at})
    await session.commit()
    return item


async def decline(session: AsyncSession, actor: Actor, event_id: uuid.UUID, pass_id: uuid.UUID, note: str | None, now: datetime | None = None) -> P:
    at = now or utc_now_naive()
    item = await _pass(session, event_id, pass_id)
    if not (actor.can("manage_event_accounts") or item.nominated_by == actor.user_id):
        raise Forbidden("Only Marketing or the person who nominated this pass can decline it.")
    if item.state in ("declined", "confirmed_attending"):
        raise Conflict("This pass is already final.")
    item.state, item.updated_at = "declined", at
    _log(session, item, actor.user_id, note, at)
    await session.commit()
    return item


async def listing(session: AsyncSession, actor: Actor, event_id: uuid.UUID) -> PassList:
    await service.event_of(session, event_id)
    items = (await session.scalars(select(P).where(P.event_id == event_id, workspace.mine(P.workspace, session)).order_by(P.created_at, P.id))).all()
    history = (await session.scalars(select(H).where(H.pass_id.in_([i.id for i in items])).order_by(H.at, H.id))).all() if items else []
    names = await match.user_names(session, {i.nominated_by for i in items} | {h.actor_id for h in history})
    companies = dict((await session.execute(select(AccountRecord.id, AccountRecord.name).where(AccountRecord.id.in_([i.company_id for i in items if i.company_id])))).tuples().all()) if any(i.company_id for i in items) else {}
    can = {step: await may_take_step(session, actor, step) for step in ("head_of_sales", "final")}

    def ref(user_id: uuid.UUID | None) -> PersonRef | None:
        return PersonRef(id=user_id, name=names.get(user_id, "Someone")) if user_id else None

    out = [
        EventPass(id=i.id, person=i.person, company_id=i.company_id, company_name=companies.get(i.company_id), prospect_id=i.prospect_id, state=i.state, sponsored=i.sponsored, nominated_by=ref(i.nominated_by), task_id=i.task_id,  # type: ignore[arg-type]
                  history=[PassHistoryLine(state=h.state, actor=ref(h.actor_id), at=h.at, note=h.note) for h in history if h.pass_id == i.id],  # type: ignore[arg-type]
                  can_approve=i.state in NEXT and can[NEXT[i.state][0]],
                  can_decline=i.state not in ("declined", "confirmed_attending") and (actor.can("manage_event_accounts") or i.nominated_by == actor.user_id))
        for i in items
    ]  # fmt: skip
    included = await included_for(session, event_id)
    used = sum(1 for i in items if i.state != "declined" and not i.sponsored)
    saved = await session.scalar(select(EventPassSuggestionRecord).where(EventPassSuggestionRecord.event_id == event_id, workspace.mine(EventPassSuggestionRecord.workspace, session)))
    return PassList(event_id=event_id, included=included, used=used, left=max(0, included - used), items=out, can_nominate=actor.can("manage_event_accounts") or actor.can("work_event_leads"), can_arrange=actor.can("manage_event_accounts"), can_set_included=actor.can("manage_events") or actor.can("manage_sourcing"), suggestions=saved.suggestions if saved else [])



