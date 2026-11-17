"""Expansion records: who may use them, how a go-live raises a play card, and the read-only look at Closed Won deals. Nothing here sends anything; a deal or an account is only read."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import String, column, func, select, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import customers
from gtm.modules.dealcycle.vocabulary import WON_STAGE
from gtm.modules.expansion.models import ExpansionEventRecord as Event
from gtm.modules.expansion.models import ExpansionMilestoneRecord as Milestone
from gtm.modules.expansion.models import ExpansionPlayRecord as Play
from gtm.modules.expansion.models import ExpansionSettingsRecord as Settings
from gtm.modules.expansion.schemas import ExpansionCustomer as CustomerRef
from gtm.modules.expansion.schemas import ExpansionMilestone as MilestoneOut
from gtm.modules.expansion.schemas import ExpansionPlay as PlayOut
from gtm.modules.expansion.schemas import ExpansionPlayDetail as PlayDetail
from gtm.modules.expansion.schemas import ExpansionPlayEvent as PlayEvent
from gtm.modules.marketing.tables import companies
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

_deals = workspace.table("deals", column("id", UUID(as_uuid=True)), column("company_id", UUID(as_uuid=True)), column("stage", String), column("deleted_at"), column("stage_entered_at"), column("tags"))
FIELDS = ("title", "happened_on", "due_on", "notes")
LABELS = {"title": "title", "happened_on": "happened on", "due_on": "due on", "notes": "notes"}


def require_marketing(actor: Actor) -> None:
    """Every expansion endpoint starts here: the Marketing team (and admins), never Sales or Partnerships."""
    if not actor.can("marketing_workspace"):
        raise Forbidden("Expansion records are for the Marketing team.")


def require_admin(actor: Actor) -> None:
    if not actor.is_admin:
        raise Forbidden("Only an admin changes this setting.")


def tidy(value: str | None) -> str | None:
    return (value or "").strip() or None


def today() -> date:
    return utc_now_naive().date()


async def _as_sales(session: AsyncSession, work):
    """Customers and their deals are Sales data, read-only: run that one read as the Sales workspace, then go back."""
    before = workspace.current(session)
    workspace.scope(session, workspace.SALES)
    try:
        return await work()
    finally:
        workspace.scope(session, before)


async def customers_of(session: AsyncSession, ids: set[uuid.UUID]) -> set[uuid.UUID]:
    return await _as_sales(session, lambda: customers.customers_among(session, ids))


async def need_customer(session: AsyncSession, account_id: uuid.UUID) -> None:
    if account_id not in await customers_of(session, {account_id}):
        raise Unprocessable("That account isn't a customer yet: expansion records are kept for accounts with a Closed Won deal.")


def _ref(row: UserRecord | None) -> PersonRef | None:
    return PersonRef(id=row.id, name=row.name) if row else None


async def _people(session: AsyncSession, ids: set) -> dict:
    ids = {i for i in ids if i}
    return {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}


async def _names(session: AsyncSession, ids: set[uuid.UUID]) -> dict:
    return {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_(ids)))).all()} if ids else {}


async def milestones(session: AsyncSession, rows: list[Milestone]) -> list[MilestoneOut]:
    names, people = await _names(session, {m.account_id for m in rows}), await _people(session, {m.created_by_id for m in rows})
    plays = {p.milestone_id: p.id for p in (await session.scalars(select(Play).where(Play.milestone_id.in_({m.id for m in rows}), Play.trigger == "go_live"))).all()} if rows else {}
    return [MilestoneOut(
        id=m.id, account=CustomerRef(id=m.account_id, name=names.get(m.account_id, "An account")), kind=m.kind, title=m.title, happened_on=m.happened_on, due_on=m.due_on,
        notes=m.notes, source=m.source, play_id=plays.get(m.id), created_by=_ref(people.get(m.created_by_id)), created_at=m.created_at) for m in rows]  # fmt: skip


async def _handed(session: AsyncSession, rows: list[Play]) -> dict[uuid.UUID, tuple[PersonRef | None, datetime | None]]:
    """For each accepted play that made a deal: who owns that deal now (Sales data, read as Sales) and when the hand-over was logged. Nothing is written."""
    made = {p.id: p.deal_id for p in rows if p.deal_id}
    if not made:
        return {}
    from gtm.modules.deals.models import DealRecord  # noqa: PLC0415  (a Sales table: read through _as_sales)

    owners = dict(await _as_sales(session, lambda: _owners_of(session, set(made.values()), DealRecord)))
    when = dict((await session.execute(select(Event.subject_id, func.max(Event.created_at)).where(Event.subject_type == "play", Event.kind == "handed_off", Event.subject_id.in_(set(made))).group_by(Event.subject_id))).all())
    people = await _people(session, set(owners.values()))
    return {pid: (_ref(people.get(owners.get(deal))), when.get(pid)) for pid, deal in made.items()}


async def _owners_of(session: AsyncSession, deal_ids: set[uuid.UUID], deal_model) -> list[tuple[uuid.UUID, uuid.UUID | None]]:
    return [(r.id, r.assigned_to_id) for r in (await session.execute(select(deal_model.id, deal_model.assigned_to_id).where(deal_model.id.in_(deal_ids)))).all()]


async def plays(session: AsyncSession, rows: list[Play]) -> list[PlayOut]:
    names, people = await _names(session, {p.account_id for p in rows}), await _people(session, {p.decided_by_id for p in rows})
    marks = {m.id: m for m in (await session.scalars(select(Milestone).where(Milestone.id.in_({p.milestone_id for p in rows})))).all()} if rows else {}
    shown = {m.id: m for m in await milestones(session, list(marks.values()))}
    handed = await _handed(session, rows)
    return [PlayOut(
        id=p.id, account=CustomerRef(id=p.account_id, name=names.get(p.account_id, "An account")), milestone=shown[p.milestone_id], title=p.title, status=p.status, task_id=p.task_id, trigger=p.trigger, handed_to=handed.get(p.id, (None, None))[0], handed_on=handed.get(p.id, (None, None))[1], deal_id=p.deal_id, draft_id=p.draft_id,
        decided_by=_ref(people.get(p.decided_by_id)), decided_on=p.decided_on, decision_note=p.decision_note, created_at=p.created_at) for p in rows]  # fmt: skip


async def detail(session: AsyncSession, play: Play) -> PlayDetail:
    rows = (await session.scalars(select(Event).where(Event.subject_id.in_({play.id, play.milestone_id})).order_by(Event.created_at, Event.id))).all()
    people = await _people(session, {e.by_id for e in rows})
    events = [PlayEvent(id=e.id, kind=e.kind, by=_ref(people.get(e.by_id)), body=e.body, created_at=e.created_at) for e in rows]
    return PlayDetail(**(await plays(session, [play]))[0].model_dump(), events=events)


async def get_milestone(session: AsyncSession, milestone_id: uuid.UUID) -> Milestone:
    row = await session.get(Milestone, milestone_id)
    if row is None:
        raise NotFound("That milestone doesn't exist.")
    return row


async def get_play(session: AsyncSession, play_id: uuid.UUID) -> Play:
    row = await session.get(Play, play_id)
    if row is None:
        raise NotFound("That play doesn't exist.")
    return row


def log(session: AsyncSession, subject_type: str, subject_id: uuid.UUID, actor: Actor | None, kind: str, body: str | None = None) -> None:
    session.add(Event(subject_type=subject_type, subject_id=subject_id, kind=kind, by_id=actor.user_id if actor else None, body=body, created_at=utc_now_naive()))


def describe(old: dict, new: dict) -> str | None:
    shown = lambda v: str(v) if v not in (None, "") else "(none)"  # noqa: E731
    return "; ".join(f"{LABELS[f]}: {shown(old[f])} -> {shown(new[f])}" for f in FIELDS if old[f] != new[f]) or None


async def raise_play(session: AsyncSession, milestone: Milestone, actor: Actor | None, trigger: str = "go_live", moment: str | None = None) -> Play | None:
    """A go-live raises one play card, and a Marketing task for whoever made it (nobody, when the sweep did): look at expanding this customer.

    The daily check passes its own ``trigger`` (an anniversary, a renewal coming up) and ``moment`` (what it is, in words). Never twice for one milestone and trigger.
    """
    if (trigger == "go_live" and milestone.kind != "go_live") or await session.scalar(select(Play.id).where(Play.milestone_id == milestone.id, Play.trigger == trigger)):
        return None
    name = (await _names(session, {milestone.account_id})).get(milestone.account_id, "this customer")
    now, task_id, play_id = utc_now_naive(), uuid.uuid4(), uuid.uuid4()
    said = "went live" if trigger == "go_live" else moment or "has reached a moment worth a look"
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=f"Expansion play for {name}: accept or decline", status="open", priority="medium", source="expansion",
        description=f"{name} {said}. Look at the play card under Customers > Expansion and accept or decline it.", assigned_to_id=actor.user_id if actor else None,
        created_by_id=actor.user_id if actor else None, created_at=now, updated_at=now, workspace=workspace.MARKETING))  # fmt: skip
    title = f"Expand {name} after go-live" if trigger == "go_live" else f"Expand {name}: {moment}"
    play = Play(id=play_id, account_id=milestone.account_id, milestone_id=milestone.id, trigger=trigger, title=title[:300], status="proposed", task_id=task_id, created_at=now, updated_at=now)
    session.add(play)
    await session.flush()
    log(session, "play", play.id, actor, "created", f"raised by the go-live '{milestone.title}'" if trigger == "go_live" else f"raised by the daily check ({trigger}) on '{milestone.title}'")
    return play


async def decide(session: AsyncSession, play: Play, actor: Actor, status: str, note: str | None) -> None:
    if play.status != "proposed":
        raise Conflict(f"This play was already {play.status}.")
    if status == "declined" and not note:
        raise Unprocessable("Say why you are declining it.")
    now = utc_now_naive()
    play.status, play.decided_by_id, play.decided_on, play.decision_note, play.updated_at = status, actor.user_id, now.date(), note, now
    if play.task_id:
        await session.execute(update(tasks).where(tasks.c.id == play.task_id, tasks.c.status == "open").values(status="completed", completed_at=now, updated_at=now))
    log(session, "play", play.id, actor, status, note)


async def settings(session: AsyncSession) -> Settings:
    row = await session.get(Settings, 1)
    if row is None:
        row = Settings(id=1, auto_sync=False)
        session.add(row)
        await session.flush()
    return row


async def sync(session: AsyncSession, actor: Actor | None) -> tuple[int, int, int]:
    """Read-only look at Sales: every live Closed Won deal that has no go-live milestone yet gets one (dated the day the deal reached Closed Won), and so a play card.

    Idempotent (one milestone per deal), and it writes only Marketing's own tables and tasks: the deal and the account are never changed.
    """
    async def deals():
        rows = (await session.execute(select(_deals.c.id, _deals.c.company_id, _deals.c.stage_entered_at, _deals.c.tags).where(_deals.c.stage == WON_STAGE, _deals.c.deleted_at.is_(None), _deals.c.company_id.is_not(None)).limit(2000))).all()
        # A won EXPANSION deal is the play's own outcome, not a new go-live: leaving it out stops accept -> won -> new card -> accept.
        return [r for r in rows if "expansion" not in (r.tags if isinstance(r.tags, list) else [])]

    won = await _as_sales(session, deals)
    have = set(await session.scalars(select(Milestone.deal_id).where(Milestone.deal_id.in_({r.id for r in won})))) if won else set()
    names = await _names(session, {r.company_id for r in won})
    added = made = 0
    for r in won:
        if r.id in have or r.company_id not in names:
            continue
        day = r.stage_entered_at.date() if r.stage_entered_at else today()
        milestone = Milestone(id=uuid.uuid4(), account_id=r.company_id, kind="go_live", title=f"{names[r.company_id]} went live", happened_on=day, source="closed_won", deal_id=r.id,
                              created_by_id=actor.user_id if actor else None, created_at=utc_now_naive(), updated_at=utc_now_naive())  # fmt: skip
        session.add(milestone)
        await session.flush()
        log(session, "milestone", milestone.id, actor, "created", "from a Closed Won deal")
        added += 1
        made += 1 if await raise_play(session, milestone, actor) else 0
    return len({r.company_id for r in won}), added, made
