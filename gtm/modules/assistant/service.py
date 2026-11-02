"""Conversations, cards and Zippy's settings: everything that isn't the model call itself."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, Text, delete, exists, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.assistant.engine import closed
from gtm.modules.assistant.models import ActionRecord, MessageRecord, ThreadRecord
from gtm.modules.assistant.prompt import DEFAULT_CONTEXT
from gtm.modules.assistant.schemas import AiSettingsRead, AiSettingsWrite, Card, MessageView, PageContext, ThreadDetail, ThreadSummary
from gtm.platform.ai import PRICES
from gtm.platform.config import get_settings
from gtm.platform.db import Base
from gtm.platform.errors import NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

MAX_TITLE = 60


class AiSettingsRecord(Base):
    __tablename__ = "ai_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    monthly_limit_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    company_context: Mapped[str | None] = mapped_column(Text)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _summary(thread: ThreadRecord) -> ThreadSummary:
    context = PageContext.model_validate(thread.context) if thread.context else None
    return ThreadSummary(id=thread.id, title=thread.title, pinned=thread.pinned, context=context, updated_at=thread.updated_at)


async def threads(session: AsyncSession, user_id: uuid.UUID, limit: int = 60) -> list[ThreadSummary]:
    # A conversation whose first question was refused (Zippy not set up, over the limit) has nothing in it.
    said = exists().where(MessageRecord.thread_id == ThreadRecord.id)
    rows = await session.scalars(
        select(ThreadRecord).where(ThreadRecord.user_id == user_id, said).order_by(ThreadRecord.pinned.desc(), ThreadRecord.updated_at.desc()).limit(limit)
    )
    return [_summary(thread) for thread in rows]


async def owned(session: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID, lock: bool = False) -> ThreadRecord:
    query = select(ThreadRecord).where(ThreadRecord.id == thread_id, ThreadRecord.user_id == user_id)
    thread = await session.scalar(query.with_for_update() if lock else query)
    if thread is None:
        raise NotFound("That conversation doesn't exist, or it isn't yours.")
    return thread


async def create(session: AsyncSession, user_id: uuid.UUID, context: PageContext | None) -> ThreadSummary:
    thread = ThreadRecord(id=uuid.uuid4(), user_id=user_id, context=context.model_dump(mode="json") if context else None,
                          updated_at=datetime.now(UTC))  # fmt: skip
    session.add(thread)
    await session.commit()
    await session.refresh(thread)
    return _summary(thread)


async def update(session: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID, title: str | None, pinned: bool | None) -> ThreadSummary:
    thread = await owned(session, user_id, thread_id)
    if title is not None:
        thread.title = title.strip()[:200]
    if pinned is not None:
        thread.pinned = pinned
    await session.commit()
    return _summary(thread)


async def remove(session: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID) -> None:
    await owned(session, user_id, thread_id)
    await session.execute(delete(ThreadRecord).where(ThreadRecord.id == thread_id))
    await session.commit()


def _view(message: MessageRecord, actions: dict[str, ActionRecord]) -> MessageView:
    display = message.display or {}
    cards = []
    for card in display.get("cards", []):
        action = actions.get(card["id"])
        cards.append(Card.model_validate({**card, "status": action.status if action else card.get("status", "pending"), "result": action.result if action else None}))
    return MessageView(
        id=message.id, role="user" if message.role == "user" else "zippy", text=display.get("text", ""), steps=display.get("steps", []), failed_steps=[failure["label"] for failure in display.get("failures", [])],
        cards=cards, records=display.get("records", {}), status=message.status, cost_usd=float(message.cost_usd) if message.cost_usd is not None else None,
        created_at=message.created_at,
    )  # fmt: skip


async def detail(session: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID) -> ThreadDetail:
    thread = await owned(session, user_id, thread_id)
    messages = (await session.scalars(select(MessageRecord).where(MessageRecord.thread_id == thread_id).order_by(MessageRecord.seq))).all()
    actions = {str(a.id): a for a in await session.scalars(select(ActionRecord).where(ActionRecord.thread_id == thread_id))}
    return ThreadDetail(**_summary(thread).model_dump(), messages=[_view(message, actions) for message in messages])


async def history(session: AsyncSession, thread_id: uuid.UUID) -> tuple[list[dict[str, Any]], int]:
    """The messages to replay, in order, and the next sequence number."""
    rows = (await session.execute(select(MessageRecord.api_messages, MessageRecord.seq).where(MessageRecord.thread_id == thread_id)
                                  .order_by(MessageRecord.seq))).all()  # fmt: skip
    replay = closed([message for api_messages, _ in rows for message in api_messages])
    return replay, (rows[-1].seq + 1) if rows else 0


def title_from(text: str) -> str:
    """The first question, cut at a word: titles cost nothing this way."""
    words = " ".join(text.split())
    if len(words) <= MAX_TITLE:
        return words
    return words[:MAX_TITLE].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


async def decide(session: AsyncSession, user_id: uuid.UUID, action_id: uuid.UUID, status: str, error: str | None, result: dict[str, Any] | None = None) -> None:
    action = await session.scalar(select(ActionRecord).where(ActionRecord.id == action_id, ActionRecord.user_id == user_id))
    if action is None:
        raise NotFound("That card doesn't exist, or it isn't yours.")
    action.status, action.decided_at = status, datetime.now(UTC)
    action.result = {**(result or {}), **({"error": error} if error else {})} or None
    await session.commit()


async def decisions_since_last_turn(session: AsyncSession, thread_id: uuid.UUID) -> str | None:
    """What happened to the cards of the previous answer, told to Zippy before the next one."""
    last = await session.scalar(select(func.max(MessageRecord.seq)).where(MessageRecord.thread_id == thread_id, MessageRecord.role == "zippy"))
    if last is None:
        return None
    message_id = await session.scalar(select(MessageRecord.id).where(MessageRecord.thread_id == thread_id, MessageRecord.seq == last))
    actions = (await session.scalars(select(ActionRecord).where(ActionRecord.message_id == message_id))).all()
    if not actions:
        return None
    said = {"applied": "applied", "dismissed": "dismissed", "failed": "failed", "pending": "not acted on yet"}
    return "Cards from your last answer: " + "; ".join(
        f"“{a.payload.get('card_title') or a.kind}” {said.get(a.status, a.status)}" + (f" ({a.result['error']})" if a.result and a.result.get("error") else "")
        for a in actions
    )


async def read_settings(session: AsyncSession) -> AiSettingsRead:
    row = await session.get(AiSettingsRecord, 1)
    settings = get_settings()
    editor = await session.get(UserRecord, row.updated_by_id) if row and row.updated_by_id else None
    price = PRICES.get(settings.zippy_model, PRICES["claude-opus-5-5"])
    return AiSettingsRead(
        monthly_limit_usd=float(row.monthly_limit_usd) if row and row.monthly_limit_usd is not None else None,
        workspace_limit_usd=settings.ai_workspace_limit_usd, company_context=(row.company_context or "") if row else "", default_context=DEFAULT_CONTEXT, model=settings.zippy_model,
        effort=settings.zippy_effort, prices=dict(zip(("input", "output", "cache_read", "cache_write"), price, strict=True)),
        updated_at=row.updated_at if row else None, updated_by=PersonRef(id=editor.id, name=editor.name) if editor else None,
    )  # fmt: skip


async def write_settings(session: AsyncSession, body: AiSettingsWrite, actor_id: uuid.UUID) -> AiSettingsRead:
    row = await session.get(AiSettingsRecord, 1) or AiSettingsRecord(id=1)
    row.monthly_limit_usd = Decimal(str(body.monthly_limit_usd)) if body.monthly_limit_usd is not None else None
    row.company_context = body.company_context.strip() or None
    row.updated_by_id, row.updated_at = actor_id, datetime.now(UTC)
    session.add(row)
    await session.commit()
    return await read_settings(session)


async def limits(session: AsyncSession) -> tuple[Decimal | None, str | None]:
    row = await session.get(AiSettingsRecord, 1)
    return (row.monthly_limit_usd, row.company_context) if row else (None, None)

