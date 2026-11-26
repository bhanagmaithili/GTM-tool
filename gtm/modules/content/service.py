"""Content pieces: who may do what, and the draft -> in review -> approved (or sent back) path. Nothing here sends or posts anything; people post."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import chains, check_rows, comments, competitor, fact_names, faq, links, make_live, next_step, piece_extras, piece_fields, publish, queues, readable, research_notes, site_fix, waiting_on
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.schemas import CheckIssue, CheckRow, ContentPiece, ContentPieceDetail, ContentPieceEvent, PieceCostLine, PieceFaqItem
from gtm.modules.content_sequences import piece_cost, piece_next, piece_run_actions
from gtm.modules.marketing_plan.access import is_marketing_admin
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

EDITABLE = ("draft", "sent_back")


def require_marketing(actor: Actor) -> None:
    """Every content endpoint starts here: the Marketing workspace's people (and admins), never Sales or Partnerships."""
    if not actor.can("marketing_workspace"):
        raise Forbidden("Review and send is for the Marketing team.")


def _ref(row: UserRecord | None) -> PersonRef | None:
    return PersonRef(id=row.id, name=row.name) if row else None


async def _people(session: AsyncSession, *ids: uuid.UUID | None) -> dict[uuid.UUID, UserRecord]:
    wanted = {i for i in ids if i}
    return {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(wanted)))).all()} if wanted else {}


def may_edit(actor: Actor, piece: Piece, step: frozenset[uuid.UUID] = frozenset()) -> bool:
    """The author or an admin: the draft's own people; ``step`` adds the new-flow channel's owner (step_person.piece_people)."""
    return actor.is_admin or is_marketing_admin(actor) or actor.user_id == piece.author_id or actor.user_id in step


def may_review(actor: Actor, piece: Piece, step: frozenset[uuid.UUID] = frozenset()) -> bool:
    """The approver or an admin; ``step`` adds the persons named on the new-flow channel's approval steps."""
    return actor.is_admin or is_marketing_admin(actor) or actor.user_id == piece.approver_id or actor.user_id in step


async def step_people(session: AsyncSession, piece: Piece) -> tuple[frozenset[uuid.UUID], frozenset[uuid.UUID]]:
    from gtm.modules.content_plan import step_person  # noqa: PLC0415 - lazy: Plan imports this package

    return await step_person.piece_people(session, piece)


def reviews_own(actor: Actor, piece: Piece) -> bool:
    """Someone who drafted a piece may not approve or send back their own, unless they are an admin, or the current approval step is the author's own sign-off."""
    return actor.user_id == piece.author_id and not actor.is_admin and not chains.on_author_step(piece)


def may_post(actor: Actor, piece: Piece, publisher_id: uuid.UUID | None = None) -> bool:
    """Whoever drafted it, whoever makes it live (queues.publisher_of), or an admin, once it is approved: they post it by hand."""
    return (may_edit(actor, piece) or (publisher_id is not None and actor.user_id == publisher_id)) and piece.status == "approved"


def _may(actor: Actor, piece: Piece, editors: frozenset[uuid.UUID] = frozenset(), reviewers: frozenset[uuid.UUID] = frozenset(), answering: bool = False) -> tuple[bool, bool, bool]:
    """(can_edit, can_submit, can_review) for this person on this piece, as the buttons need it."""
    editable = may_edit(actor, piece, editors) and (piece.status in EDITABLE or (answering and actor.user_id == piece.author_id))  # answering: in review, waiting on the author to answer a comment (comments.with_author)
    return editable, editable and piece.approver_id is not None, may_review(actor, piece, reviewers) and not reviews_own(actor, piece) and piece.status == "in_review"


async def items(session: AsyncSession, actor: Actor, pieces: list[Piece]) -> list[ContentPiece]:
    people = await _people(session, *[i for p in pieces for i in (p.author_id, p.owner_id, p.approver_id, p.byline_id)])
    accounts, fact_rows = await links.linked(session, pieces)
    claim_rows = await links.linked_claims(session, pieces)
    names = await competitor.values(session, pieces)
    noted = await research_notes.values(session, pieces)
    seo_off = await research_notes.evidence_off(session, pieces)
    steps = await chains.states(session, pieces, await _people(session, *[uuid.UUID(c["approver_id"]) for p in pieces for c in p.chain or [] if c.get("approver_id")]))
    makers = await piece_extras.publishers(session, pieces)
    people = {**people, **await _people(session, *[p.approved_by_id for p in pieces], *makers.values())}
    fails = await piece_extras.accepted(session, pieces)
    first_names = {i: u.name for i, u in people.items()}
    runs = {p.id: await piece_next.resolved(session, p, viewer_id=actor.user_id) for p in pieces if not (p.body or "").strip() and p.status in ("draft", "sent_back")}  # the Sequences page's own next step, for an empty draft
    answering = await comments.with_author(session, pieces)
    out = []
    for p in pieces:
        edit, submit, review = _may(actor, p, *await step_people(session, p), answering=p.id in answering)
        out.append(ContentPiece(
            id=p.id, kind=p.kind, title=p.title, channel=p.channel, program=p.program, body=p.body, link=p.link, status=p.status, author=_ref(people.get(p.author_id)),
            owner=_ref(people.get(p.owner_id)), approver=_ref(people.get(p.approver_id)), approved_at=p.approved_at, posted_url=p.posted_url, posted_at=p.posted_at, asset_id=p.asset_id,
            account=accounts.get(p.account_id), facts=[fact_rows[uuid.UUID(str(i))] for i in p.fact_ids or [] if uuid.UUID(str(i)) in fact_rows], claims=[claim_rows[uuid.UUID(str(i))] for i in p.claim_ids or [] if uuid.UUID(str(i)) in claim_rows], competitor=names.get(p.id), research_notes=noted.get(p.id), use_search_evidence=p.id not in seo_off, chain=steps.get(p.id, []), stage=p.stage, byline=_ref(people.get(p.byline_id)),
            created_at=p.created_at, updated_at=p.updated_at, can_edit=edit, can_submit=submit, can_review=review, can_post=may_post(actor, p, makers.get(p.id)), publisher=_ref(people.get(makers.get(p.id))), accepted_fail=fails.get(p.id), empty_note=piece_next.empty_note(runs[p.id]) if p.id in runs else None, next_step=next_step.text(p, actor.user_id, first_names, makers.get(p.id), fails.get(p.id), runs.get(p.id)),
            publish_state=p.publish_state if p.kind in publish.KINDS else None, check_verdict=p.check_verdict, check_issues=[CheckIssue(**i) for i in p.check_issues or []], check_at=p.check_at, check_summary=((p.check_raw or {}).get("summary_for_approver") or None), check_rows=[CheckRow(**r) for r in check_rows.rows_of(p.check_raw)]))  # fmt: skip
    waits = await waiting_on.of(session, pieces, makers)
    for piece, item in zip(pieces, out, strict=True):
        item.waiting_on = _ref(people.get(waits[piece.id])) if waits[piece.id] else None  # the one answer to "who is it waiting on"
    await piece_fields.decorate(session, pieces, out)  # new-flow fields: the piece's cta/editor, its channel's flag, what is still missing
    return out


def staging_link(piece: Piece) -> str | None:
    """A page's staging preview address, whoever wrote it (the Framer route or the Studio route); http/https only. Shown on the piece whatever the publish kinds are."""
    link = (piece.staging_url or "").strip()
    return link if piece.kind == "page" and link.lower().startswith(("http://", "https://")) else None


async def detail(session: AsyncSession, actor: Actor, piece: Piece) -> ContentPieceDetail:
    rows = (await session.scalars(select(Event).where(Event.piece_id == piece.id).order_by(Event.created_at, Event.id))).all()
    people = await _people(session, *[e.by_id for e in rows])
    system = (await piece_extras.system_names(session, [piece.id]))[piece.id] if any(e.by_id is None for e in rows) else ""
    events = [ContentPieceEvent(id=e.id, kind=e.kind, by=_ref(people.get(e.by_id)), by_label=people[e.by_id].name if e.by_id in people else system or "The CRM", body=e.body, created_at=e.created_at) for e in rows]
    comments.decorate(list(rows), events)  # a comment's quote and resolved flag; a resolve line's comment id
    posted_how = make_live.how_posted(piece, next((e.body for e in reversed(rows) if e.kind == "posted"), None))
    running, why_not, stale, timed_out = await recheck_state(session, actor, piece)
    ed = (await step_people(session, piece))[0]
    back = piece.id in await comments.with_author(session, [piece])  # in review, waiting for the author to answer a reviewer's comment
    again = {"waiting_on_author": back, "check_stale": stale, "can_recheck": may_recheck(actor, piece, ed) and why_not is None, "rechecking": running, "recheck_note": (why_not or timed_out) if may_recheck(actor, piece, ed) else None}  # the piece's own re-check state (the list leaves these at their defaults)
    applies = await piece_extras.checker_applies(session, piece)
    if not applies:
        again["recheck_note"] = None  # no checker step on this channel: no 'Pick the agent' line and no Re-check
    return ContentPieceDetail(**{**(await items(session, actor, [piece]))[0].model_dump(), **again}, events=events, open_comments=comments.open_in(list(rows)), publish=await publish.block(session, actor, piece), finding=await site_fix.block(session, piece), staging_link=staging_link(piece), checker_applies=applies, run_cost=[PieceCostLine(**line) for line in await piece_cost.lines(session, piece.id)], theme_task_id=await piece_extras.theme_task_id(session, piece) if not (piece.body or "").strip() else None, posted_how=posted_how, run_actions=await piece_run_actions.block(session, actor, piece, await piece_extras.run_of(session, piece.id)), measure_note=make_live.NO_MEASURE if posted_how == "no_link" else None, readable=readable.applies(piece.kind) and await readable.switch_on(session), fact_names=await fact_names.names(session, piece.body),
                              faq_items=[PieceFaqItem(**i) for i in faq.split(piece.body)] if piece.kind == "article" else [])  # fmt: skip


def may_recheck(actor: Actor, piece: Piece, step: frozenset[uuid.UUID] = frozenset()) -> bool:
    """Asking the Checker to read a draft again is a paid run: its author, its current owner or an admin."""
    return actor.is_admin or actor.user_id in (piece.author_id, piece.owner_id) or actor.user_id in step


async def recheck_state(session: AsyncSession, actor: Actor, piece: Piece) -> tuple[bool, str | None, bool, str | None]:
    """(a check is running, why a new one can't start, edited since the last check, the last check got no answer in time) for the Checker panel."""
    from gtm.modules.content_sequences import recheck  # lazy: the sequences package imports this one

    running, why_not, lapsed = await recheck.notes(session, piece)
    return running, why_not, recheck.stale(piece), (recheck.TIMED_OUT if lapsed else None)


async def get(session: AsyncSession, piece_id: uuid.UUID) -> Piece:
    piece = await session.get(Piece, piece_id)
    if piece is None:
        raise NotFound("That piece doesn't exist.")
    return piece


def log(session: AsyncSession, piece: Piece, actor: Actor, kind: str, body: str | None = None) -> None:
    session.add(Event(piece_id=piece.id, kind=kind, by_id=actor.user_id, body=body, created_at=utc_now_naive()))
    piece.updated_at = utc_now_naive()


async def check_approver(session: AsyncSession, approver_id: uuid.UUID | None) -> None:
    if approver_id is not None and await session.get(UserRecord, approver_id) is None:
        raise NotFound("That approver doesn't exist.")


async def check_byline(session: AsyncSession, byline_id: uuid.UUID | None) -> uuid.UUID | None:
    """The person a founder or leader post is written for must be an active teammate."""
    if byline_id is not None and await session.scalar(select(UserRecord.id).where(UserRecord.id == byline_id, UserRecord.is_active.is_(True))) is None:
        raise Unprocessable("The person the post is for must be an active teammate.")
    return byline_id


TAB_OF = {"mine": "waiting_on_me", "approving": "to_approve", "authored": "my_drafts", "all": "all", "ready": "ready_to_make_live"}


async def listing(session: AsyncSession, actor: Actor, scope: str, status: str | None) -> list[Piece]:
    """One tab's rows: the same queue (content/queues.py) its count comes from, test pieces left out for everyone."""
    query = queues.query(TAB_OF[scope], actor.user_id)
    if status:
        query = query.where(Piece.status == status)
    return list((await session.scalars(query.limit(500))).all())


async def counts(session: AsyncSession, actor: Actor) -> dict[str, int]:
    return dict(await queues.counts(session, actor.user_id))


def need(allowed: bool, message: str) -> None:
    if not allowed:
        raise Forbidden(message)


def need_status(piece: Piece, *statuses: str) -> None:
    if piece.status not in statuses:
        raise Conflict(f"That can't be done while the piece is {piece.status.replace('_', ' ')}.")


def tidy(value: str | None) -> str | None:
    return (value or "").strip() or None


def need_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise Unprocessable("A piece needs a title.")
    return title


def need_approver(piece: Piece) -> None:
    if piece.approver_id is None:
        raise Unprocessable("Pick who approves it before sending it for review.")


def need_someone_else(actor: Actor, piece: Piece) -> None:
    if reviews_own(actor, piece):
        raise Conflict("Someone else has to approve this.")
