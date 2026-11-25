"""Settings → FAQs: the approved list, the suggestions waiting for an admin, and what an agent is given."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.faq import audience, history, suggest, words
from gtm.modules.faq.models import FaqRecord, FaqSuggestionRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable

log = logging.getLogger(__name__)
EDITOR = "review_sales_sourcing"
MAX_FAQS, MAX_GAPS = 300, 3
BOTH = "both"
# Sent with the FAQs so an agent adapts them, and flags a gap instead of inventing an answer.
FAQ_RULE = "Answer a client question only from the faqs given and the Beacon facts. Adapt the answer to the conversation, never paste it. List the ids you used as faq_used. If a factual question has no answer there, do not guess: say you will check, and list the question in general words as faq_gap."
_f, _s = FaqRecord, FaqSuggestionRecord
Where = Literal["sales", "partner", "both"]


class FaqIn(BaseModel):
    question: str = Field(max_length=words.MAX_QUESTION)
    answer: str = Field(max_length=words.MAX_ANSWER)
    product_area: str | None = Field(default=None, max_length=60)
    motion: str | None = Field(default=None, max_length=60)
    persona: str | None = Field(default=None, max_length=60)
    workspace: Where = "sales"
    # An answer that mentions a price, legal term, security claim or commitment needs this ticked: the admin has read it closely.
    reviewed: bool = False


class FaqHistoryRead(BaseModel):
    """One time a suggestion became part of this FAQ, or the FAQ was added by hand: a kind and dates, never a company or a name of who was asked."""

    how: Literal["accepted", "merged", "added"]
    kind: str  # "Email reply", "Meeting", "Asked through Zippy", "Asked by a rep" or "Added by hand"
    source_at: datetime | None = None  # when the email or call happened
    suggested_at: datetime | None = None
    decided_at: datetime | None = None  # when it was accepted, merged or added
    by: str | None = None  # the reviewer who did it


class FaqRead(BaseModel):
    id: uuid.UUID
    question: str
    answer: str
    product_area: str | None
    motion: str | None
    persona: str | None
    workspace: Where
    approved_by: str | None
    use_count: int
    updated_at: datetime
    history: list[FaqHistoryRead] = []


class SuggestionRead(BaseModel):
    id: uuid.UUID
    question: str
    proposed_answer: str | None
    rep_answers: list[str]
    review_for: list[str]
    asked_count: int
    workspace: Where
    created_at: datetime
    # Set when Zippy added it for someone: who asked, and that it came through Zippy. No answer yet means a person has to write one.
    added_by: str | None = None
    added_via: str | None = None
    needs_answer: bool = False
    kind: str = "Email reply"  # where it came from, as a kind: shown with source_at as "Email reply, 12 Nov"
    source_at: datetime | None = None


class IgnoredRead(BaseModel):
    """A suggestion a reviewer ignored: its words are kept here, and it can be put back."""

    id: uuid.UUID
    question: str
    proposed_answer: str | None
    asked_count: int
    workspace: Where
    kind: str
    source_at: datetime | None = None
    suggested_at: datetime
    ignored_at: datetime | None = None
    ignored_by: str | None = None


class FaqSourceCheck(BaseModel):
    """One source of suggestions (email, meetings) at the last daily run: how many it added, or why it failed."""

    source: str
    found: int
    error: str | None = None
    calls: int = 0  # meetings: calls with a text that was read
    no_turns: int = 0  # of those, calls with no speaker turns
    cut: int = 0  # of those, calls whose text is still cut at the cap (no complete tl;dv copy to fall back to)
    notes_text: int = 0  # of those, calls read from the deal cycle's notes
    tldv: int = 0  # of those, calls read from tl;dv's transcript
    cut_at_cap: int = 0  # of those, calls whose notes were cut at the cap and were read from tl;dv instead
    partner_calls: int = 0  # of those, calls that are Partnerships'
    method: str = "rules"  # meetings: which extractor ran, "rules" or "model"
    note: str | None = None  # meetings, model only: calls made, ~USD spent today, cap reached, why rules were used for a call


class FaqCheck(BaseModel):
    """When the daily step that finds suggestions last ran, and how many it added."""

    on: str
    found: int
    error: str | None = None
    sources: list[FaqSourceCheck] = []


class FaqPage(BaseModel):
    faqs: list[FaqRead]
    suggestions: list[SuggestionRead]
    ignored: list[IgnoredRead] = []
    can_edit: bool
    last_checked: FaqCheck | None = None


class FaqMerge(BaseModel):
    faq_id: uuid.UUID
    answer: str = Field(max_length=words.MAX_ANSWER)
    reviewed: bool = False


class FaqAsk(BaseModel):
    question: str = Field(max_length=words.MAX_QUESTION)


def _editor(actor: Actor, where: str | None = None) -> None:
    """Sales reviewers (and admins) change any FAQ; a Partnerships-only reviewer (review_partner_faq) only FAQs of the Partnerships workspace (``where``)."""
    if not actor.can(EDITOR) and not (actor.can(audience.PARTNER) and where in ("partner",)):
        raise Forbidden("Only an admin can change FAQs.")


def _review(actor: Actor, row: FaqSuggestionRecord) -> None:
    """A suggestion is reviewed by the people its origin names (audience.py): Sales ones by review_sales_sourcing, Partnerships ones by review_partner_faq."""
    if not audience.sees(audience.held(actor.can), row.added_via, row.workspace):
        raise Forbidden("Only a reviewer of these suggestions can change them.")


def _tag(value: str | None) -> str | None:
    return (value or "").strip() or None


def _checked(question: str, answer: str, reviewed: bool) -> None:
    if not question or not answer:
        raise Unprocessable("A FAQ needs a question and an answer.")
    reasons = words.review_reasons(answer)
    if reasons and not reviewed:
        raise Unprocessable(f"This answer talks about {', '.join(reasons)}. Read it closely and tick \"I've checked this answer\" to approve it.")


async def _names(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    from gtm.platform.identity import UserRecord

    wanted = {i for i in ids if i}
    return {u.id: u.name for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(wanted)))).all()} if wanted else {}


def _when(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _history(row: FaqRecord, names: dict[uuid.UUID, str]) -> list[FaqHistoryRead]:
    """How this FAQ got in: each suggestion accepted or merged into it, or, with none, that it was added by hand."""
    if not row.provenance:
        return [FaqHistoryRead(how="added", kind="Added by hand", decided_at=row.created_at, by=names.get(row.created_by) if row.created_by else None)]
    return [
        FaqHistoryRead(how=e["how"], kind=e["kind"], source_at=_when(e.get("source_at")), suggested_at=_when(e.get("suggested_at")), decided_at=_when(e.get("decided_at")), by=names.get(uuid.UUID(e["by"])) if e.get("by") else None)
        for e in row.provenance
    ]


async def page(session: AsyncSession, actor: Actor) -> FaqPage:
    mine = audience.held(actor.can)
    editor = bool(mine)
    here = workspace.current(session)
    suggested = [here] if here == workspace.MARKETING else [here, BOTH]  # Marketing lists only its own pending suggestions: 'both' ones (found in Sales and Partnerships calls) are not its to review; approved FAQs marked 'both' still show
    faqs = (await session.scalars(select(_f).where(_f.status == "approved", _f.workspace.in_([here, BOTH])).order_by(_f.product_area.nulls_last(), _f.question))).all()
    pending = (await session.scalars(select(_s).where(_s.status == "pending", _s.workspace.in_(suggested)).order_by(_s.asked_count.desc(), _s.created_at.desc()).limit(300))).all() if editor else []
    pending = [r for r in pending if audience.sees(mine, r.added_via, r.workspace)][:100]
    ignored = (await session.scalars(select(_s).where(_s.status == "dismissed", _s.question != "", _s.workspace.in_(suggested)).order_by(_s.decided_at.desc().nulls_last()).limit(300))).all() if editor else []
    ignored = [r for r in ignored if audience.sees(mine, r.added_via, r.workspace)][:200]
    deciders = {uuid.UUID(entry["by"]) for row in faqs for entry in row.provenance or [] if entry.get("by")}
    names = await _names(session, {row.approved_by for row in faqs} | {row.created_by for row in faqs} | deciders | {row.added_by for row in pending} | {row.decided_by_id for row in ignored})
    extras = await suggest.last_extras(session) if editor else {}
    return FaqPage(
        faqs=[FaqRead(id=r.id, question=r.question, answer=r.answer, product_area=r.product_area, motion=r.motion, persona=r.persona, workspace=r.workspace, approved_by=names.get(r.approved_by) if r.approved_by else None, use_count=r.use_count or 0, updated_at=r.updated_at, history=_history(r, names)) for r in faqs],  # type: ignore[arg-type]
        suggestions=[SuggestionRead(id=r.id, question=r.question, proposed_answer=r.rep_answer, rep_answers=list(r.answers or []), review_for=list(r.review_for or []), asked_count=r.asked_count, workspace=r.workspace if r.workspace in ("sales", "partner") else BOTH, created_at=r.created_at, added_by=names.get(r.added_by) if r.added_by else None, added_via=r.added_via, needs_answer=r.rep_answer is None, kind=history.kind_of(r), source_at=r.source_at or r.created_at) for r in pending],  # type: ignore[arg-type]
        ignored=[IgnoredRead(id=r.id, question=r.question, proposed_answer=r.rep_answer, asked_count=r.asked_count, workspace=r.workspace if r.workspace in ("sales", "partner") else BOTH, kind=history.kind_of(r), source_at=r.source_at or r.created_at, suggested_at=r.created_at, ignored_at=r.decided_at, ignored_by=names.get(r.decided_by_id) if r.decided_by_id else None) for r in ignored],  # type: ignore[arg-type]
        can_edit=editor,
        last_checked=FaqCheck(on=checked[0], found=checked[1], error=checked[2], sources=[FaqSourceCheck(source=n, found=f, error=e, **(extras.get(n) or {})) for n, f, e in await suggest.last_sources(session)]) if (checked := await suggest.last_checked(session) if editor else None) else None,
    )  # fmt: skip


def _fill(row: FaqRecord, body: FaqIn, actor: Actor, now: datetime) -> None:
    row.question, row.answer = body.question.strip(), body.answer.strip()
    row.product_area, row.motion, row.persona, row.workspace = _tag(body.product_area), _tag(body.motion), _tag(body.persona), body.workspace
    row.approved_by, row.updated_at = actor.user_id, now


async def add(session: AsyncSession, actor: Actor, body: FaqIn, now: datetime) -> FaqPage:
    _editor(actor, body.workspace)
    _checked(body.question.strip(), body.answer.strip(), body.reviewed)
    if len((await session.scalars(select(_f.id).where(_f.status == "approved"))).all()) >= MAX_FAQS:
        raise Unprocessable(f"That's {MAX_FAQS} FAQs. Archive some before adding more.")
    row = _f(id=uuid.uuid4(), status="approved", created_by=actor.user_id, created_at=now, use_count=0)
    _fill(row, body, actor, now)
    session.add(row)
    await session.commit()
    return await page(session, actor)


async def edit(session: AsyncSession, actor: Actor, faq_id: uuid.UUID, body: FaqIn, now: datetime) -> FaqPage:
    row = await session.get(_f, faq_id)
    if row is None or row.status != "approved":
        raise NotFound("That FAQ has gone.")
    _editor(actor, row.workspace if body.workspace == row.workspace else None)
    _checked(body.question.strip(), body.answer.strip(), body.reviewed)
    _fill(row, body, actor, now)
    await session.commit()
    return await page(session, actor)


async def archive(session: AsyncSession, actor: Actor, faq_id: uuid.UUID, now: datetime) -> FaqPage:
    row = await session.get(_f, faq_id)
    if row is None:
        raise NotFound("That FAQ has gone.")
    _editor(actor, row.workspace)
    row.status, row.updated_at = "archived", now
    await session.commit()
    return await page(session, actor)


async def _suggestion(session: AsyncSession, suggestion_id: uuid.UUID) -> FaqSuggestionRecord:
    row = await session.get(_s, suggestion_id)
    if row is None or row.status != "pending":
        raise NotFound("That suggestion has gone.")
    return row


async def accept(session: AsyncSession, actor: Actor, suggestion_id: uuid.UUID, body: FaqIn, now: datetime) -> FaqPage:
    """Accept, or edit then accept: it moves into Approved with the wording sent, and the FAQ keeps where it came from and who accepted it, as a kind and dates. The suggestion, and the rep's words in it, are then deleted."""
    row = await _suggestion(session, suggestion_id)
    _review(actor, row)
    if body.workspace == "sales":
        _editor(actor)  # a Partnerships-only reviewer approves into Partnerships or both, never into a Sales-only FAQ
    _checked(body.question.strip(), body.answer.strip(), body.reviewed or not (row.review_for or words.review_reasons(body.answer)))
    faq = _f(id=uuid.uuid4(), status="approved", created_by=actor.user_id, created_at=now, use_count=0)
    _fill(faq, body, actor, now)
    history.keep(faq, row, "accepted", actor.user_id, now)
    session.add(faq)
    await session.delete(row)
    await session.commit()
    return await page(session, actor)


async def merge(session: AsyncSession, actor: Actor, suggestion_id: uuid.UUID, body: FaqMerge, now: datetime) -> FaqPage:
    """Fold a suggestion into an FAQ that exists: the admin sends the merged answer. The suggestion is deleted."""
    row = await _suggestion(session, suggestion_id)
    _review(actor, row)
    target = await session.get(_f, body.faq_id)
    if target is None or target.status != "approved":
        raise NotFound("That FAQ has gone.")
    _editor(actor, target.workspace)
    _checked(target.question, body.answer.strip(), body.reviewed)
    target.answer, target.approved_by, target.updated_at = body.answer.strip(), actor.user_id, now
    history.keep(target, row, "merged", actor.user_id, now)
    await session.delete(row)
    await session.commit()
    return await page(session, actor)


async def dismiss(session: AsyncSession, actor: Actor, suggestion_id: uuid.UUID, now: datetime) -> FaqPage:
    """Ignored: never suggested again. It moves to the Ignored tab with its cleaned question and answer, where it came from, who ignored it and when, and can be put back."""
    row = await _suggestion(session, suggestion_id)
    _review(actor, row)
    row.status, row.decided_at, row.decided_by_id = "dismissed", now, actor.user_id
    await session.commit()
    return await page(session, actor)


async def restore(session: AsyncSession, actor: Actor, suggestion_id: uuid.UUID) -> FaqPage:
    """Puts an ignored suggestion back in Suggestions."""
    row = await session.get(_s, suggestion_id)
    if row is None or row.status != "dismissed" or not row.question:
        raise NotFound("That isn't an ignored suggestion.")
    _review(actor, row)
    row.status, row.decided_at, row.decided_by_id = "pending", None, None
    await session.commit()
    return await page(session, actor)


async def ask(session: AsyncSession, actor: Actor, body: FaqAsk, now: datetime) -> None:
    """A rep sends a question no FAQ covered to Suggestions. Kept only if nothing in it names a person, and only once."""
    question = body.question.strip()
    if len(question) < 15 or not words.is_clean(question, (), strict=True):
        raise Unprocessable("Reword it in general terms first: no names, companies, emails, links or figures.")
    known = [q for (q,) in (await session.execute(select(_f.question).where(_f.status == "approved").union(select(_s.question).where(_s.question != "")))).all()]
    keys = (await session.scalars(select(_s.question_key).where(_s.status == "dismissed"))).all()
    if any(words.same_question(question, other) for other in known) or words.key_of(question) in keys:
        return
    session.add(_s(id=uuid.uuid4(), question=question, rep_answer=None, answers=[], review_for=[], question_key=words.key_of(question), asked_count=1, status="pending", workspace=workspace.current(session), created_at=now))
    await session.commit()


async def for_generation(session: AsyncSession, of: str, query: str | None) -> list[dict[str, str]]:
    """Up to five approved FAQs that share words with this message or step, for the agent to adapt. Never raises: a FAQ problem must not stop a draft."""
    if not (query or "").strip() or of not in (workspace.SALES, workspace.PARTNER):
        return []  # Marketing has no FAQs of its own yet, and never borrows Sales' (D4)
    try:
        rows = (await session.execute(select(_f.id, _f.question, _f.answer, _f.product_area, _f.motion, _f.persona).where(_f.status == "approved", _f.workspace.in_([of, BOTH])))).all()
        return words.pick([(str(i), question, answer, " ".join(t for t in (area, motion, persona) if t)) for i, question, answer, area, motion, persona in rows], query)
    except Exception:  # noqa: BLE001 - the FAQs are an extra, never a reason a draft or reply isn't written
        log.exception("faq: couldn't pick FAQs for generation")
        return []


async def for_reply(session: AsyncSession, partner: bool, reply_text: str | None) -> dict[str, Any]:
    """What a reply job's data gets: how to use FAQs, and the matching ones."""
    return {"faq_rule": FAQ_RULE, "faqs": await for_generation(session, "partner" if partner else "sales", reply_text)}


async def notes_from(session: AsyncSession, output: dict[str, Any] | None) -> dict[str, Any]:
    """What a draft shows the rep, when Studio returned it: which approved FAQs it used (and counts them), and the factual questions no FAQ covered. Never raises."""
    try:
        used_ids = [uuid.UUID(str(v)) for v in (output or {}).get("faq_used") or [] if v][:5]
        gaps = [g.strip()[: words.MAX_QUESTION] for g in (output or {}).get("faq_gap") or [] if isinstance(g, str) and g.strip()][:MAX_GAPS]
        notes: dict[str, Any] = {}
        if used_ids:
            rows = (await session.execute(select(_f.id, _f.question).where(_f.id.in_(used_ids), _f.status == "approved"))).all()
            if rows:
                notes["faq_used"] = [{"id": str(i), "question": q} for i, q in rows]
                await session.execute(update(_f).where(_f.id.in_([i for i, _ in rows])).values(use_count=_f.use_count + 1))
        if gaps:
            notes["faq_gap"] = gaps
        return notes
    except Exception:  # noqa: BLE001
        log.exception("faq: couldn't read what the agent says it used")
        return {}
