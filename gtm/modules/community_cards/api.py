"""Community cards (Marketing): threads in a community that someone should answer, Mark as answered with the link to the reply, and the weekly answered count. Nothing is posted or sent."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from gtm.modules.community_cards import service
from gtm.modules.community_cards.models import CommunityCardRecord as Card
from gtm.modules.community_cards.schemas import AnsweredBody, CardStatus, CardSummary, CommunityCard, CommunityCardChange, CommunityCardCreate, Platform, SkipBody
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/community-cards", tags=["community"])


@router.get("", response_model=list[CommunityCard])
async def list_community_cards(session: DbSession, actor: CurrentActor, status: CardStatus | None = None, platform: Platform | None = None, mine: bool = False) -> list[CommunityCard]:
    """Cards, open ones first then newest. 'mine' keeps only the ones you answer."""
    service.require_marketing(actor)
    query = select(Card).order_by((Card.status != "new"), Card.created_at.desc()).limit(500)
    for column, value in ((Card.status, status), (Card.platform, platform)):
        if value:
            query = query.where(column == value)
    if mine:
        query = query.where(Card.owner_id == actor.user_id)
    return await service.items(session, actor, list((await session.scalars(query)).all()))


@router.get("/summary", response_model=CardSummary)
async def get_community_summary(session: DbSession, actor: CurrentActor, weeks: Annotated[int, Query(ge=1, le=26)] = 8) -> CardSummary:
    """Open cards and how many were answered each week (this week first)."""
    service.require_marketing(actor)
    return await service.summary(session, weeks)


@router.post("", response_model=CommunityCard, status_code=201)
async def create_community_card(body: CommunityCardCreate, session: DbSession, actor: CurrentActor) -> CommunityCard:
    """Add a thread to answer. The owner gets a Marketing task for it. Nothing is posted."""
    service.require_marketing(actor)
    question = service.tidy(body.question)
    if not question:
        raise Unprocessable("Say what the question is.")
    owner = body.owner_id or actor.user_id
    await service.need_user(session, owner)
    if body.account_id:
        await service.need_account(session, body.account_id)
    now = utc_now_naive()
    card = Card(id=uuid.uuid4(), platform=body.platform, thread_url=service.web_link(body.thread_url, "The thread link"), asked_by_name=service.tidy(body.asked_by_name), question=question,
                suggested_reply=service.tidy(body.suggested_reply), owner_id=owner, account_id=body.account_id, status="new", created_by_id=actor.user_id, created_at=now, updated_at=now)  # fmt: skip
    session.add(card)
    await session.flush()
    await service.open_task(session, card, actor)
    await session.commit()
    return (await service.items(session, actor, [card]))[0]


@router.patch("/{card_id}", response_model=CommunityCard)
async def change_community_card(card_id: uuid.UUID, body: CommunityCardChange, session: DbSession, actor: CurrentActor) -> CommunityCard:
    """Change a new card: its owner or an admin. A closed card (answered or skipped) is final."""
    service.require_marketing(actor)
    card = await service.get(session, card_id)
    service.need_may_change(actor, card)
    sent = body.model_dump(exclude_unset=True)
    if sent.get("owner_id"):
        await service.need_user(session, sent["owner_id"])
    if sent.get("account_id"):
        await service.need_account(session, sent["account_id"])
    for key in ("question", "thread_url", "platform"):
        if key in sent and not (sent[key] or "").strip():
            raise Unprocessable("That can't be empty.")
    if sent.get("thread_url"):
        sent["thread_url"] = service.web_link(sent["thread_url"], "The thread link")
    for key, value in sent.items():
        setattr(card, key, service.tidy(value) if isinstance(value, str) else value)
    card.updated_at = utc_now_naive()
    await session.commit()
    return (await service.items(session, actor, [card]))[0]


@router.post("/{card_id}/answered", response_model=CommunityCard)
async def mark_card_answered(card_id: uuid.UUID, body: AnsweredBody, session: DbSession, actor: CurrentActor) -> CommunityCard:
    """Mark as answered: the link to your reply is required. Closes the owner's task. Its owner or an admin."""
    service.require_marketing(actor)
    card = await service.get(session, card_id)
    service.need_may_change(actor, card)
    card.answer_url = service.web_link(body.answer_url, "The link to your answer")
    card.status, card.answered_at, card.answered_by_id, card.updated_at = "answered", utc_now_naive(), actor.user_id, utc_now_naive()
    await service.close_task(session, card, "answered")
    await session.commit()
    from gtm.modules.community_watch import answer_check

    await answer_check.request(session, card, actor.user_id)  # Waiting for check, or Not checked (check is off): never verified until a check says so
    await session.refresh(card)
    return (await service.items(session, actor, [card]))[0]


@router.post("/{card_id}/skip", response_model=CommunityCard)
async def skip_community_card(card_id: uuid.UUID, body: SkipBody, session: DbSession, actor: CurrentActor) -> CommunityCard:
    """Not worth answering: closes the card and its task, with an optional reason. Its owner or an admin."""
    service.require_marketing(actor)
    card = await service.get(session, card_id)
    service.need_may_change(actor, card)
    card.status, card.skip_reason, card.updated_at = "skipped", service.tidy(body.reason), utc_now_naive()
    await service.close_task(session, card, "skipped")
    await session.commit()
    return (await service.items(session, actor, [card]))[0]
