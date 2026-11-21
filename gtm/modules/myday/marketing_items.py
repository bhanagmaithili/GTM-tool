"""The Marketing My day read model: one deduped list from tasks, Review & send pieces and event checklist items. Read only; it never changes or closes a task.

One row per (source_kind, source_id). The PIECE is the row for a content step's review / approve / publish and for a staged page; an open task is hidden
only when that piece row is in the same list (never deleted). The TASK is the row for events, measure checks, audit findings and lead follow-ups.
An item without a date is listed last in the group "no_date" (open ones; Done is unchanged); a piece with no task to borrow a date from is due today, since it is waiting on the person now.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Awaitable, Callable

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import chains, check_rows, queues
from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import author_first, piece_next
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.events import approval_mine, checklist
from gtm.modules.events import vocabulary as event_vocab
from gtm.modules.events.models import EventChecklistItemRecord as Item
from gtm.modules.events.models import EventRecord
from gtm.modules.myday.marketing_team import team_load  # noqa: F401  (re-exported: the Control panel and the endpoint import it from here)
from gtm.modules.myday.marketing_keys import STEP_KINDS_ON_THE_PIECE, source_of, tag_of
from gtm.modules.myday import marketing_words as words
from gtm.modules.myday.marketing_schemas import TAG_LABELS, MyDayItem
from gtm.modules.tasks.repo import listed, tasks
from gtm.platform.clock import local_day, zone_for
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

GROUPS = ("overdue", "today", "this_week", "later", "no_date")
OPEN_TASKS = ("open", "needs_approval")  # a task waiting for its approval is still on the owner's plate, and overdue when past due
STAGED_STATES = ("staged", "edited")
STAGED_TITLE = "Ready to go live in Framer"
DONE_LIMIT = 100

# Who deploys staged pages in Framer: the "website_owner" holder of Approval settings. Replaceable (the Control panel or a test can pass its own).
WebsiteOwner = Callable[[AsyncSession], Awaitable[uuid.UUID | None]]


async def website_owner_id(session: AsyncSession) -> uuid.UUID | None:
    held = (await chains.holders(session)).get("website_owner")
    return uuid.UUID(held) if held else None


def _group(due: date, today: date, sunday: date) -> str:
    return "overdue" if due < today else "today" if due == today else "this_week" if due <= sunday else "later"


def _due_on(due_at: datetime | None, zone) -> date | None:  # noqa: ANN001
    return checklist.local_due_date(due_at, zone) if due_at is not None else None


def _sunday(today: date) -> date:
    return today + timedelta(days=6 - today.weekday())  # the week runs to the end of Sunday, as local_day does


async def _names(session: AsyncSession) -> dict[uuid.UUID, str]:
    return {u.id: u.name for u in (await session.execute(select(UserRecord.id, UserRecord.name))).all()}


async def _task_rows(session: AsyncSession, user_id: uuid.UUID, status: str, limit: int | None = None):
    query = (select(tasks, EventRecord.name.label("event_name"))
             .outerjoin(EventRecord, (tasks.c.entity_type == "event") & (EventRecord.id == tasks.c.entity_id))
             .where(listed(), tasks.c.assigned_to_id == user_id, tasks.c.status.in_(OPEN_TASKS) if status == "open" else tasks.c.status == status))
    if status != "open":
        query = query.order_by(tasks.c.completed_at.desc().nullslast(), tasks.c.updated_at.desc()).limit(limit)
    return (await session.execute(query)).all()


async def _step_pieces(session: AsyncSession, rows) -> dict[str, tuple[uuid.UUID, str]]:  # noqa: ANN001
    """For each content_step source_id ("<run>:<step>"): the run's piece and the step's kind."""
    ids = {sid: sid.split(":") for kind, sid in (source_of(r) for r in rows) if kind == "content_step" and sid.count(":") == 1}
    if not ids:
        return {}
    runs = {str(r.id): r.piece_id for r in (await session.execute(select(Run.id, Run.piece_id).where(Run.id.in_({uuid.UUID(p[0]) for p in ids.values()})))).all()}
    kinds = {str(s.id): s.kind for s in (await session.execute(select(Step.id, Step.kind).where(Step.id.in_({uuid.UUID(p[1]) for p in ids.values()})))).all()}
    return {sid: (runs[run], kinds.get(step, "")) for sid, (run, step) in ids.items() if runs.get(run)}


async def _step_kinds(session: AsyncSession, rows) -> dict[str, str]:  # noqa: ANN001
    """For each content_step source_id ("<run>:<step>"): the step's kind (theme_request, agent, ...), whether or not the run has a piece."""
    ids = {sid: sid.split(":")[1] for kind, sid in (source_of(r) for r in rows) if kind == "content_step" and sid.count(":") == 1}
    try:
        wanted = {uuid.UUID(v) for v in ids.values()}
    except ValueError:
        return {}
    kinds = {str(i): k for i, k in (await session.execute(select(Step.id, Step.kind).where(Step.id.in_(wanted)))).all()} if wanted else {}
    return {sid: kinds[step] for sid, step in ids.items() if step in kinds}


async def _pieces(session: AsyncSession, user_id: uuid.UUID, owner: WebsiteOwner) -> tuple[list, list]:
    """(pieces waiting on the person, staged pages the person deploys). A piece is in one of the two."""
    mine = await session.scalars(select(Piece).where(or_(
        and_(Piece.owner_id == user_id, Piece.status.in_(("draft", "in_review", "sent_back"))),
        and_(Piece.approver_id == user_id, Piece.status == "in_review"),
        and_(Piece.status == "approved", queues.publisher_expr() == user_id),  # make it live: the publisher, who is not always the owner (Pillar: Harika owns, Vinay makes it live)
    )))
    waiting = [p for p in mine if not queues.is_test_title(p.title)]
    state = getattr(Piece, "publish_state", None)  # the staged-page work lands on its own branch; without the column there is nothing staged
    if state is None:
        return waiting, []
    held = await owner(session)
    all_staged = list((await session.scalars(select(Piece).where(state.in_(STAGED_STATES)).order_by(Piece.updated_at))))
    staged = [p for p in all_staged if (held or p.author_id) == user_id]
    gone = {p.id for p in all_staged}  # a staged page is the website owner's row, never the author's or approver's review row
    return [p for p in waiting if p.id not in gone], staged


async def grouped_on(session: AsyncSession) -> bool:
    """The backlog to-do switch (marketing_backlog.todo): on, a channel's ideas are ONE grouped item that links to the Backlog, so the per-idea approval tasks are not listed next to it."""
    from gtm.modules.marketing_backlog import todo  # imported here: the backlog module is the Marketing workspace's own, My day only reads its switch

    return await todo.switch_on(session)


def _task_item(r, zone, today, sunday, names, ident, step_kind: str | None = None) -> MyDayItem | None:  # noqa: ANN001
    kind, source_id = ident
    due = _due_on(r.due_at, zone)
    label = r.title[len(r.event_name) + 2:] if r.event_name and r.title.startswith(f"{r.event_name}: ") else r.title
    tag = tag_of(kind)
    what = words.what_of(kind, r.title, r.source, r.system_key, r.action_payload, step_kind)
    label, reason = words.task_words(what, label, r.action_payload, days_late=(today - due).days if due else 0, since=r.created_at, event=r.event_name, channel=r.channel, source=r.source, entity_type=r.entity_type, description=r.description, done_when=r.done_when)
    link = (r.action_payload or {}).get("link") if kind == "backlog_todo" else words.place_of(what)  # a backlog item opens the channel and tab it names (planning); the sequences page and the sync settings are where theirs are done
    open_as, open_id = ("event", str(r.entity_id)) if tag == "london_event" and r.entity_type == "event" else ("finding", source_id) if kind == "audit_finding" else ("task", str(r.id))
    return MyDayItem(key=f"task:{r.id}", source_kind=kind, source_id=source_id, title=label, owner_id=r.assigned_to_id, owner_name=names.get(r.assigned_to_id), due_on=due,
                     group=_group(due, today, sunday) if due else "no_date", tag=tag, tag_label=TAG_LABELS[tag], event_name=r.event_name if tag == "london_event" else None,
                     status=r.status, open_as=open_as, open_id=open_id, task_id=r.id, link=link, reason=reason)  # fmt: skip


def _focus_of(p, user_id: uuid.UUID, read_first: bool, approving: bool) -> str | None:  # noqa: ANN001
    """The control a piece row opens on (the piece page's data-focus): edit for an agent draft or a draft to finish / fix, approve for a hand-off or my approval, publish (the make-live box) for the publisher."""
    if read_first:
        return "edit"
    if approving or (p.status == "in_review" and p.approver_id == user_id):
        return "approve"
    if p.status in ("draft", "sent_back"):
        return "edit"
    if p.status == "approved":
        return "publish"
    return None


async def _agent_drafts(session: AsyncSession, waiting: list[Piece]) -> set[uuid.UUID]:
    """Pieces still with their author as the agent's draft: a draft the agent wrote that has not been sent for review (once it is, the status moves on and the row reads as any piece)."""
    ids = {p.id for p in waiting if p.status == "draft"}
    if not ids:
        return set()
    return set((await session.scalars(select(PieceEvent.piece_id).where(PieceEvent.piece_id.in_(ids), PieceEvent.kind == "comment", PieceEvent.by_id.is_(None), PieceEvent.body.like(f"{author_first.DRAFT_COMMENT}%")))).all())


async def _collect(session: AsyncSession, user_id: uuid.UUID, tz: str, now: datetime, owner: WebsiteOwner) -> list[MyDayItem]:
    day = local_day(tz, now)
    zone, today, sunday = zone_for(tz), day.date, _sunday(day.date)
    names = await _names(session)
    rows = await _task_rows(session, user_id, "open")
    waiting, staged = await _pieces(session, user_id, owner)
    steps = await _step_pieces(session, rows)
    step_kinds = await _step_kinds(session, rows)
    rows = [r for r in rows if not queues.is_test_title(r.title)]  # a test task is never listed (a display rule: nothing is deleted)
    piece_ids, staged_ids = {p.id for p in waiting}, {p.id for p in staged}
    piece_due: dict[uuid.UUID, date] = {}
    found: dict[tuple[str, str], MyDayItem] = {}
    grouped = await grouped_on(session)
    for r in rows:
        if grouped and (r.system_key or "").startswith("backlog_accept:"):
            continue  # the channel's grouped "Approve N accepted ideas" item stands for these (kept open underneath)
        kind, source_id = source_of(r)
        if kind == "content_step" and source_id in steps and steps[source_id][1] in STEP_KINDS_ON_THE_PIECE:
            piece = steps[source_id][0]
            if piece in piece_ids or piece in staged_ids:
                piece_due[piece] = min(piece_due.get(piece, date.max), _due_on(r.due_at, zone) or today)
                continue  # the piece is this item's row; the task stays open underneath
        if kind == "staged_page" and source_id in {str(i) for i in staged_ids}:
            continue
        item = _task_item(r, zone, today, sunday, names, (kind, source_id), step_kinds.get(source_id))
        found.setdefault((kind, source_id), item)
    agent_drafts = await _agent_drafts(session, waiting)
    task_rows = {i.task_id for i in found.values() if i.task_id}
    for p in waiting:  # the piece is the row for review / approve / publish
        due = piece_due.get(p.id, today)
        theme = await piece_next.resolved(session, p, today, surface="my_day") if p.status in ("draft", "sent_back") and not (p.body or "").strip() else None  # the Sequences page's own next step, for an empty draft
        theme_waiting = piece_next.waits_for_theme(theme)
        if theme_waiting and theme.task_id in task_rows:
            continue  # the theme's own task row is already on the list: one row, not two
        title, reason = words.piece_words(p, user_id, approver_name=names.get(p.approver_id), check_rows=check_rows.rows_of(p.check_raw), theme_waiting=theme_waiting)
        read_first = p.id in agent_drafts and p.owner_id == user_id  # the agent's draft, with its author: author-first's title and the editor focus, with our reason line
        approving = p.status == "in_review" and p.owner_id == user_id  # a hand-off in the chain: the approve buttons (the title is the verb-first 'Approve: ...' of piece_words)
        if read_first:
            title = f"{author_first.EDIT_TITLE}: {p.title}"
        focus = _focus_of(p, user_id, read_first, approving)
        link = f"/marketing/review-send?piece={p.id}&focus={focus}" if focus else f"/marketing/review-send?piece={p.id}" if grouped else None
        found[("review_piece", str(p.id))] = MyDayItem(key=f"piece:{p.id}", source_kind="review_piece", source_id=str(p.id), title=title, reason=reason, owner_id=p.owner_id, owner_name=names.get(p.owner_id),
                                                       due_on=due, group=_group(due, today, sunday), tag="review", tag_label=TAG_LABELS["review"], status=p.status, open_as="piece", open_id=str(p.id), link=link)  # fmt: skip
    if staged:  # website-owner pages on staging: ONE row, until the hourly check sets them live
        first, due = staged[0], min([piece_due.get(p.id, today) for p in staged])
        found[("staged_page", str(first.id))] = MyDayItem(
            key=f"piece:{first.id}", source_kind="staged_page", source_id=str(first.id), reason="Staged pages wait for you to deploy them in Framer.", title=STAGED_TITLE if len(staged) == 1 else f"{STAGED_TITLE} ({len(staged)} pages)", owner_id=user_id,
            owner_name=names.get(user_id), due_on=due, group=_group(due, today, sunday), tag="review", tag_label=TAG_LABELS["review"], status="staged", open_as="piece", open_id=str(first.id))  # fmt: skip
    items = (await session.execute(select(Item, EventRecord.name).join(EventRecord, EventRecord.id == Item.event_id).where(
        Item.owner_id == user_id, Item.status.not_in(event_vocab.CLOSED_ITEM)))).all()
    for item, event_name in items:  # a checklist item without a task is its own row; with a task, the task's (setdefault above)
        if ("event_item", str(item.id)) in found:
            continue
        group = _group(item.due_date, today, sunday) if item.due_date else "no_date"
        found[("event_item", str(item.id))] = MyDayItem(key=f"event_item:{item.id}", source_kind="event_item", source_id=str(item.id), title=item.label, owner_id=user_id, owner_name=names.get(user_id),
                                                        due_on=item.due_date, group=group, tag="london_event", tag_label=TAG_LABELS["london_event"], event_name=event_name, status=item.status,
                                                        open_as="event", open_id=str(item.event_id), reason=f"For {event_name}.")  # fmt: skip
    for approval, event_name in await approval_mine.for_person(session, user_id):  # an event approval waiting on this person: its own row, until it is answered (decided in /approvals)
        what = {"qualification": "Go or no go", "commercial": "Commercial approval", "finance": "Finance approval", "expense": "Small request"}.get(approval.kind, "Approval")
        amount = f" ({approval.currency} {approval.amount_cents / 100:,.0f})" if approval.amount_cents else ""
        found[("event_approval", str(approval.id))] = MyDayItem(key=f"event_approval:{approval.id}", source_kind="event_approval", source_id=str(approval.id), title=f"{what}{amount}: {event_name}", owner_id=user_id,
                                                                 owner_name=names.get(user_id), due_on=today, group="today", tag="review", tag_label=TAG_LABELS["review"], event_name=event_name, status="waiting",
                                                                 open_as="event", open_id=str(approval.event_id), link=f"/approvals/{approval.id}")  # fmt: skip
    return sorted(found.values(), key=lambda i: (GROUPS.index(i.group), i.due_on or date.max, i.title.lower()))  # undated: by title


async def my_items(session: AsyncSession, user_id: uuid.UUID, tz: str = "UTC", now: datetime | None = None, website_owner: WebsiteOwner = website_owner_id) -> list[MyDayItem]:
    """Every open item on the person's plate, deduped, in list order (group, due, title). The Control panel imports this."""
    return await _collect(session, user_id, tz, now or utc_now_naive(), website_owner)


async def done_items(session: AsyncSession, user_id: uuid.UUID, tz: str = "UTC", now: datetime | None = None) -> list[MyDayItem]:
    """The person's completed tasks, newest first (the Done tab)."""
    day = local_day(tz, now or utc_now_naive())
    zone, names = zone_for(tz), await _names(session)
    out = []
    rows = [r for r in await _task_rows(session, user_id, "completed", DONE_LIMIT) if not queues.is_test_title(r.title)]
    step_kinds = await _step_kinds(session, rows)
    for r in rows:
        item = _task_item(r, zone, day.date, _sunday(day.date), names, source_of(r), step_kinds.get(source_of(r)[1]))
        out.append(item.model_copy(update={"group": "later"}))
    return out
