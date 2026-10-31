"""The settings around the rules, and the shape every read of them gets."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import google_chat
from gtm.modules.notifications.models import ChatSpaceRecord, NotificationSettingsRecord
from gtm.modules.notifications.vocabulary import DEMOS_SPACE
from gtm.platform.config import get_settings
from gtm.platform.secrets import unseal


async def load(session: AsyncSession) -> NotificationSettingsRecord:
    row = await session.get(NotificationSettingsRecord, 1)
    if row is None:
        row = NotificationSettingsRecord(id=1, paused=False, intent_silent_mode=True, fallback_emails=[], sales_reviewers=[], partner_reviewers=[], chat_user_ids={}, state={})
        session.add(row)
        await session.flush()
    return row


def webhook_of(space: ChatSpaceRecord | None) -> str | None:
    """The space's webhook. The demos space keeps using the server's old setting until someone pastes one here."""
    if space is None:
        return None
    saved = unseal(space.webhook_sealed)
    if saved:
        return saved
    return (get_settings().google_chat_webhook_url or None) if space.key == DEMOS_SPACE else None


def clean_emails(values: Any) -> list[str]:
    seen: list[str] = []
    for value in values if isinstance(values, list) else []:
        email = str(value or "").strip().lower()
        if email and email not in seen:
            seen.append(email)
    return seen


def can_post(space: ChatSpaceRecord | None) -> str | None:
    """Why this space can't be posted to right now, or None."""
    if space is None:
        return "The rule's chat space is gone."
    if not space.enabled:
        return f"{space.name} is switched off."
    url = webhook_of(space)
    if not url:
        return f"{space.name} has no webhook yet."
    return None if google_chat.is_webhook(url) else f"{space.name}'s webhook isn't a Google Chat address."
