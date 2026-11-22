"""The ONE source of truth for Marketing's Review & send queues, per person (My day's tile, the Review load and the page's tabs all read here).

Every tab's rows and its count come from the same ``where`` clause, so a count equals its rows for everyone by construction.
Pieces whose title marks them as a test (``[TEST]``, ``TEST``, ``TEST-VERIFY``) are left out of every queue and count: a display
rule only, nothing is deleted or changed. The Sales and Partnerships Review & send (outreach) does not use this module.
"""
from __future__ import annotations

import re
import uuid
from typing import Literal

from sqlalchemy import ColumnElement, Select, String, cast, func, not_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep
from gtm.modules.content_sequences.models import ContentStepRecord as Step

Tab = Literal["waiting_on_me", "to_approve", "ready_to_make_live", "my_drafts", "all"]
TABS: tuple[Tab, ...] = ("waiting_on_me", "to_approve", "ready_to_make_live", "my_drafts", "all")
WAITING_STATUSES = ("draft", "in_review", "sent_back")  # an approved piece is no longer waiting: it is Ready to make live
DRAFTING_STATUSES = ("draft", "sent_back")  # My drafts: what I wrote and am still writing (a piece sent back is written again). In review, approved and posted pieces are not drafts: they are in To approve, Ready to make live or All
# One pattern for Python and Postgres (both read \s and the lookahead the same way): "[TEST] x", "TEST x", "TEST-VERIFY x", not "Testing" or "Test results".
TEST_TITLE = r"^\s*\[?TEST(-VERIFY)?\]?(?![A-Za-z0-9])"
_TEST = re.compile(TEST_TITLE)


def is_test_title(title: str | None) -> bool:
    """A test piece by its title (the display rule every queue uses)."""
    return bool(_TEST.match(title or ""))


def not_test() -> ColumnElement[bool]:
    return not_(func.coalesce(Piece.title, "").op("~")(TEST_TITLE))


def publisher_expr() -> ColumnElement[uuid.UUID | None]:
    """Who makes an approved piece live, as SQL: the assignee of its sequence's make-live (publish) step (the step's person, else the sequence's owner),
    falling back to the piece's owner (the author, set at approval) when the piece has no such step. The only place that decides it."""
    step = (
        select(func.coalesce(Step.user_id, Sequence.owner_id))
        .select_from(Run)
        .join(Step, (Step.sequence_id == Run.sequence_id) & (Step.kind == "publish"))
        .join(Sequence, Sequence.id == Run.sequence_id)
        .where((Run.piece_id == Piece.id) | Run.agent_piece_ids.op("@>")(func.jsonb_build_array(cast(Piece.id, String))))
        .order_by(Step.position)
        .limit(1)
        .correlate(Piece)
        .scalar_subquery()
    )
    # A run with NO sequence (a new-flow channel's run, sequence_id NULL) has no sequence step above (that subquery is unchanged, so an old run reads exactly as before): its make-live person is the publish step of the run's own copy of the steps.
    own = (
        select(RunStep.user_id)
        .select_from(Run)
        .join(RunStep, (RunStep.run_id == Run.id) & (RunStep.kind == "publish") & RunStep.enabled.is_(True))
        .where(Run.sequence_id.is_(None), (Run.piece_id == Piece.id) | Run.agent_piece_ids.op("@>")(func.jsonb_build_array(cast(Piece.id, String))))
        .order_by(RunStep.position)
        .limit(1)
        .correlate(Piece)
        .scalar_subquery()
    )
    return func.coalesce(step, own, Piece.owner_id)


async def publisher_of(session: AsyncSession, piece: Piece) -> uuid.UUID | None:
    """The person who makes this piece live (branch B's Make live and the piece_approved_make_live bell both ask here)."""
    return await session.scalar(select(publisher_expr()).where(Piece.id == piece.id))


def where_for(tab: Tab, user_id: uuid.UUID) -> ColumnElement[bool]:
    """The condition of one tab for one person, test titles left out."""
    if tab == "waiting_on_me":
        return (Piece.owner_id == user_id) & Piece.status.in_(WAITING_STATUSES) & not_test()
    if tab == "to_approve":  # the current chain step is mine: approver_id holds the step's person while the piece is in review
        return (Piece.approver_id == user_id) & (Piece.status == "in_review") & not_test()
    if tab == "ready_to_make_live":  # the publisher: publisher_expr (make-live step assignee, else the piece's owner)
        return (publisher_expr() == user_id) & (Piece.status == "approved") & not_test()
    if tab == "my_drafts":
        return (Piece.author_id == user_id) & Piece.status.in_(DRAFTING_STATUSES) & not_test()
    return not_test()


def query(tab: Tab, user_id: uuid.UUID) -> Select[tuple[Piece]]:
    return select(Piece).where(where_for(tab, user_id)).order_by(Piece.updated_at.desc(), Piece.id)


async def step_approver_extra(session: AsyncSession, user_id: uuid.UUID, have: set[uuid.UUID]) -> list[Piece]:
    """In-review NEW-FLOW pieces whose current approval step is on this person by the channel's template (step_person.piece_people), whoever the approver column holds. The one rule behind the To approve tab, its count and My day."""
    from gtm.modules.content_plan import step_person  # noqa: PLC0415 - lazy: Plan imports this package

    found = (await session.scalars(select(Piece).where(Piece.status == "in_review", not_test()).order_by(Piece.updated_at.desc(), Piece.id))).all()
    return [p for p in found if p.id not in have and user_id in (await step_person.piece_people(session, p))[1]]


async def rows(session: AsyncSession, user_id: uuid.UUID, tab: Tab) -> list[Piece]:
    found = list((await session.scalars(query(tab, user_id))).all())
    if tab == "to_approve":
        found += await step_approver_extra(session, user_id, {p.id for p in found})
    return found


async def waiting_on_me(session: AsyncSession, user_id: uuid.UUID) -> list[Piece]:
    return await rows(session, user_id, "waiting_on_me")


async def to_approve(session: AsyncSession, user_id: uuid.UUID) -> list[Piece]:
    return await rows(session, user_id, "to_approve")


async def ready_to_make_live(session: AsyncSession, user_id: uuid.UUID) -> list[Piece]:
    return await rows(session, user_id, "ready_to_make_live")


async def my_drafts(session: AsyncSession, user_id: uuid.UUID) -> list[Piece]:
    return await rows(session, user_id, "my_drafts")


async def all_pieces(session: AsyncSession, user_id: uuid.UUID) -> list[Piece]:
    return await rows(session, user_id, "all")


async def count(session: AsyncSession, user_id: uuid.UUID, tab: Tab) -> int:
    if tab == "to_approve":
        return len(await rows(session, user_id, tab))
    return await session.scalar(select(func.count()).select_from(Piece).where(where_for(tab, user_id))) or 0


async def counts(session: AsyncSession, user_id: uuid.UUID) -> dict[Tab, int]:
    """Every tab's number for this person, from the same conditions as its rows; any person, any Marketing role, zero when nothing waits."""
    return {tab: await count(session, user_id, tab) for tab in TABS}


async def to_approve_count(session: AsyncSession, user_id: uuid.UUID) -> int:
    """What the My day tile and the Review load's "Waiting for you" show: exactly the To approve tab's rows."""
    return await count(session, user_id, "to_approve")
