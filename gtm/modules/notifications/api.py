"""Settings → Notifications."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from gtm.modules.notifications import rules
from gtm.modules.notifications.schemas import NotificationsOverview, QueuedTest, RuleBody, RuleSwitch, SendPage, SendStatus, SettingsBody, SpaceBody, SpaceTest
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.identity import UserRecord
from gtm.platform.pagination import Paging
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _require(actor: Actor) -> None:
    if not actor.can("manage_alerts"):
        raise Forbidden("Setting up notifications isn't part of your role.")


async def _overview(session: DbSession, actor: Actor) -> NotificationsOverview:
    return await rules.overview(session, can_edit=actor.can("manage_alerts"), now=utc_now_naive())


@router.get("", response_model=NotificationsOverview)
async def get_notifications(session: DbSession, actor: CurrentActor) -> NotificationsOverview:
    _require(actor)
    return await _overview(session, actor)


@router.put("/settings", response_model=NotificationsOverview)
async def save_notification_settings(body: SettingsBody, session: DbSession, actor: CurrentActor) -> NotificationsOverview:
    _require(actor)
    await rules.save_settings(session, body, utc_now_naive(), actor_id=actor.user_id)
    return await _overview(session, actor)


@router.post("/spaces", response_model=NotificationsOverview, status_code=status.HTTP_201_CREATED)
async def add_chat_space(body: SpaceBody, session: DbSession, actor: CurrentActor) -> NotificationsOverview:
    _require(actor)
    await rules.add_space(session, body, utc_now_naive())
    return await _overview(session, actor)


@router.put("/spaces/{space_id}", response_model=NotificationsOverview)
async def save_chat_space(space_id: uuid.UUID, body: SpaceBody, session: DbSession, actor: CurrentActor) -> NotificationsOverview:
    _require(actor)
    await rules.change_space(session, space_id, body, utc_now_naive())
    return await _overview(session, actor)


@router.delete("/spaces/{space_id}", response_model=NotificationsOverview)
async def delete_chat_space(space_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> NotificationsOverview:
    _require(actor)
    await rules.delete_space(session, space_id)
    return await _overview(session, actor)


@router.post("/spaces/{space_id}/test", response_model=SpaceTest)
async def test_chat_space(space_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SpaceTest:
    """Posts to the space now, so you can see it land."""
    _require(actor)
    user = await session.get(UserRecord, actor.user_id)
    return await rules.test_space(session, space_id, user.name if user else "someone")


@router.post("/rules", response_model=NotificationsOverview, status_code=status.HTTP_201_CREATED)
async def add_notification_rule(body: RuleBody, session: DbSession, actor: CurrentActor) -> NotificationsOverview:
    _require(actor)
    await rules.add_rule(session, body, utc_now_naive())
    return await _overview(session, actor)


@router.put("/rules/{rule_id}", response_model=NotificationsOverview)
async def save_notification_rule(rule_id: uuid.UUID, body: RuleBody, session: DbSession, actor: CurrentActor) -> NotificationsOverview:
    _require(actor)
    await rules.change_rule(session, rule_id, body, utc_now_naive())
    return await _overview(session, actor)


@router.patch("/rules/{rule_id}", response_model=NotificationsOverview)
async def switch_notification_rule(rule_id: uuid.UUID, body: RuleSwitch, session: DbSession, actor: CurrentActor) -> NotificationsOverview:
    """Pause or resume one rule."""
    _require(actor)
    await rules.switch_rule(session, rule_id, body.enabled, utc_now_naive())
    return await _overview(session, actor)


@router.delete("/rules/{rule_id}", response_model=NotificationsOverview)
async def delete_notification_rule(rule_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> NotificationsOverview:
    _require(actor)
    await rules.delete_rule(session, rule_id)
    return await _overview(session, actor)


@router.post("/rules/{rule_id}/test", response_model=QueuedTest, status_code=status.HTTP_202_ACCEPTED)
async def test_notification_rule(rule_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> QueuedTest:
    """Sample details through the rule's real template and delivery. Email goes only to you, and chat tags nobody."""
    _require(actor)
    user = await session.get(UserRecord, actor.user_id)
    return await rules.test_rule(session, rule_id, user.email if user else "", utc_now_naive())


@router.get("/sends", response_model=SendPage)
async def list_notification_sends(session: DbSession, actor: CurrentActor, paging: Paging, send_status: SendStatus | None = None, rule_id: uuid.UUID | None = None) -> SendPage:
    """Every send, newest first: as it went, or why it didn't."""
    _require(actor)
    return await rules.sends(session, status=send_status, rule_id=rule_id, limit=paging.limit, offset=paging.offset)
