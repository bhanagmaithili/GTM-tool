"""An event happened: find the rules it matches and queue what they say. The caller commits, so a send can't outlive what caused it."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.notifications import audience as who
from gtm.modules.notifications import render
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.deals.models import DealRecord
from gtm.modules.notifications.models import ChatSpaceRecord, NotificationRuleRecord, NotificationSendRecord, NotificationSettingsRecord
from gtm.modules.notifications.vocabulary import COUNTS_FOR_DEDUPE, EVENTS, NO_OWNER_TEXT
from gtm.platform import workspace

_s = NotificationSendRecord
# Partnerships' chat space (46.10). Its alerts go there and never to Sales' spaces; until it has a webhook, to the person only.
PARTNER_SPACE = "partner_leads"
# Marketing's own chat space (D8) has no row yet, so its alerts go to the person only and nothing posts. When the row exists (key below), its webhook is the only place they go; never Sales' or Partnerships' spaces.
SPACES = {workspace.PARTNER: PARTNER_SPACE, workspace.MARKETING: "marketing_alerts"}


def matches(rule: NotificationRuleRecord, details: dict[str, Any]) -> bool:
    """What the rule's filter says. A filter left empty lets everything through."""
    filters = rule.filters or {}
    stages, motions, kinds, segments = filters.get("stages"), filters.get("motions"), filters.get("kinds"), filters.get("segments")
    if stages and details.get("stage_id") not in stages:
        return False
    if motions and details.get("motion") not in motions:
        return False
    if kinds and details.get("kind") not in kinds:
        return False
    if segments and details.get("segment") not in segments:
        return False
    if filters.get("workspace") and details.get("workspace") != filters["workspace"]:
        return False
    min_score = filters.get("min_score")
    if min_score is not None and (details.get("score") is None or details["score"] < min_score):
        return False
    owner = filters.get("owner")
    if owner == "has" and not details.get("owner"):
        return False
    if owner == "none" and details.get("owner"):
        return False
    below = filters.get("qualified_below")
    if below is not None and not details.get("failed") and (details.get("qualified") is None or details["qualified"] >= below):
        return False
    return True


async def _deduped(session: AsyncSession, rule: NotificationRuleRecord, key: str | None, now: datetime) -> bool:
    if not key or not rule.dedupe_hours:
        return False
    found = await session.scalar(
        select(_s.id).where(_s.rule_id == rule.id, _s.dedupe_key == key, _s.is_test.is_(False), _s.status.in_(COUNTS_FOR_DEDUPE), _s.created_at >= now - timedelta(hours=rule.dedupe_hours)).limit(1)
    )
    return found is not None


def _tokens_for(details: dict[str, Any], *, chat: bool, tags: list[str], settings: NotificationSettingsRecord, test: bool = False) -> dict[str, str]:
    """The event's details as the channel should say them. In chat, outside text can't carry markup, and the owner's a mention."""
    tokens = {name: (render.chat_safe(str(value)) if chat else str(value)) for name, value in (details.get("tokens") or {}).items() if value is not None}
    if chat:
        # What the sender has shaped for chat and made safe itself, so its markup stands.
        tokens.update({name: str(value) for name, value in (details.get("chat_tokens") or {}).items() if value})
    owner = details.get("owner")
    if "owner" in (details.get("tokens") or {}) or owner is not None or details.get("has_owner_line"):
        name = (owner or {}).get("name") or "none"
        tokens["owner"] = who.mention(owner["email"], settings, render.chat_safe(name)) if chat and owner and not test else (render.chat_safe(name) if chat else name)
        note = "" if owner else f" · {NO_OWNER_TEXT}"
        if chat and not test and not owner and tags:
            note = f"{note} {' '.join(who.mention(email, settings) for email in tags)}"
        tokens["owner_note"] = note
    return tokens


def queue(
    session: AsyncSession, rule: NotificationRuleRecord, details: dict[str, Any], settings: NotificationSettingsRecord, now: datetime, *, status: str, key: str | None, test_email: str | None = None,
) -> int:  # fmt: skip
    """Write what the rule says as rows for the tick to deliver. A test goes to whoever pressed it, and pings nobody."""
    test = test_email is not None
    tags = [] if test else who.tagged(rule, details, settings)
    payload = {name: details[name] for name in ("alert_id", "deal_id", "sourcing_account_id", "domain", "run_id", "section", "owner_id") if details.get(name)}
    if details.get("owner"):
        payload["owner_email"] = details["owner"]["email"]
    url = (details.get("tokens") or {}).get("url") or None
    label = details.get("button_label") or render.BUTTON_LABEL
    queued = 0
    followup_due = now + timedelta(hours=rule.followup_hours) if rule.followup_hours and not test and details.get("alert_id") else None
    # Only a rule that posts to chat does: Partnerships' space takes the place of its space, never adds one to an email-only rule.
    chosen = bool(details.get("chat_space_chosen"))
    space = (details["chat_space_id"] if "chat_space_id" in details else rule.chat_space_id) if (rule.chat_space_id or chosen) and rule.chat_template.strip() else None
    if space:
        tokens = _tokens_for(details, chat=True, tags=tags, settings=settings, test=test)
        body = render.fill(rule.chat_template, tokens)
        # Someone the owner line didn't already tag.
        extra = [email for email in tags if details.get("owner") and email != details["owner"]["email"]] or ([] if details.get("has_owner_line") else tags)
        if extra:
            body = f"{body}\n{' '.join(who.mention(email, settings) for email in extra)}"
        session.add(_s(
            id=uuid.uuid4(), rule_id=rule.id, rule_name=rule.name, event=rule.event, channel="chat", chat_space_id=space, recipients=tags, body=f"[Test] {body}" if test else body, payload=payload,
            dedupe_key=key, status=status, is_test=test, followup_due_at=followup_due, created_at=now,
        ))  # fmt: skip
        queued += 1
        followup_due = None
    if rule.send_email:
        people = {test_email: "You sent this test."} if test else who.recipients(rule, details, settings).people
        tokens = _tokens_for(details, chat=False, tags=[], settings=settings)
        subject = render.subject_of(rule.email_subject, tokens)
        body = render.fill(rule.email_template, tokens)
        # What the sender has laid out for email and made safe itself, so its markup stands.
        shaped_body = render.laid_out(rule.email_template, tokens, details.get("email_tokens") or {})
        if not people:
            session.add(_s(id=uuid.uuid4(), rule_id=rule.id, rule_name=rule.name, event=rule.event, channel="email", recipients=[], subject=subject, body=body, payload=payload, dedupe_key=key, status="skipped", error="The rule has nobody to send to.", is_test=test, created_at=now))
            return queued
        for email, why in people.items():
            session.add(_s(
                id=uuid.uuid4(), rule_id=rule.id, rule_name=rule.name, event=rule.event, channel="email", recipients=[email], subject=f"[Test] {subject}" if test else subject, body=render.email_text(body, url, why, label), html=render.email_html(body, url, why, shaped_body=shaped_body, label=label),
                payload=payload, dedupe_key=key, status=status, is_test=test, followup_due_at=followup_due, created_at=now,
            ))  # fmt: skip
            followup_due = None
            queued += 1
    return queued


async def fire(session: AsyncSession, rule: NotificationRuleRecord, details: dict[str, Any], settings: NotificationSettingsRecord, now: datetime) -> int:
    """One rule, for one event: paused, a repeat, or queued, and logged whichever."""
    key = f"{details['dedupe']}" if details.get("dedupe") else None
    if settings.paused:
        session.add(_s(id=uuid.uuid4(), rule_id=rule.id, rule_name=rule.name, event=rule.event, channel="chat" if rule.chat_space_id else "email", recipients=[], body="", payload={}, dedupe_key=key, status="skipped", error="Notifications are paused.", created_at=now))
        return 0
    if await _deduped(session, rule, key, now):
        session.add(_s(id=uuid.uuid4(), rule_id=rule.id, rule_name=rule.name, event=rule.event, channel="chat" if rule.chat_space_id else "email", recipients=[], body="", payload={}, dedupe_key=key, status="deduped", error=f"Already told in the last {rule.dedupe_hours} hours.", created_at=now))
        return 0
    return queue(session, rule, details, settings, now, status="waiting" if rule.timing == "digest" and not (EVENTS[rule.event].scheduled if rule.event in EVENTS else None) else "pending", key=key)


async def with_workspace(session: AsyncSession, details: dict[str, Any]) -> dict[str, Any]:
    """Which workspace the event is about: its deal's, else the one it was raised in. A partner event's chat goes to
    Partnerships' space once it has a webhook, and nowhere else."""
    found = details.get("workspace") or (workspace.PARTNER if details.get("section") == workspace.PARTNER else None)
    if found is None and details.get("deal_id"):
        found = await session.scalar(select(DealRecord.workspace).where(DealRecord.id == uuid.UUID(str(details["deal_id"]))).execution_options(**workspace.ALL_WORKSPACES))
    found = found or workspace.current(session)
    if found not in SPACES:
        return {**details, "workspace": found}
    space = await session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == SPACES[found], ChatSpaceRecord.enabled.is_(True)))
    return {**details, "workspace": found, "chat_space_id": space.id if space is not None and notification_settings.webhook_of(space) else None}


def usable(space: ChatSpaceRecord | None) -> bool:
    """A space a post can go to: there, on, and with a webhook."""
    return space is not None and space.enabled and bool(notification_settings.webhook_of(space))


async def _picked(session: AsyncSession, rule: NotificationRuleRecord, side: str | None) -> ChatSpaceRecord | None:
    """The space the rule's picker names for this side, when it can be posted to. Sales (and a rule with one side) is the main picker."""
    wanted = rule.chat_space_id if side in (None, workspace.SALES) else (rule.chat_space_by_workspace or {}).get(side)
    if not wanted:
        return None
    try:
        space = await session.get(ChatSpaceRecord, uuid.UUID(str(wanted)))
    except ValueError:
        return None
    return space if usable(space) else None


async def post_space(session: AsyncSession, rule_key: str, side: str | None, legacy_key: str) -> tuple[ChatSpaceRecord | None, bool]:
    """Where a chat post the CRM writes itself goes, and whether its rule lets it post. The rule's chosen space for this side; if that is missing,
    off or has no webhook, the space it has always gone to (by its key), so nothing is lost. A rule switched off stops the post."""
    rule = await session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == rule_key))
    if rule is not None and not rule.enabled:
        return None, False
    picked = await _picked(session, rule, side) if rule is not None else None
    return picked or await session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == legacy_key).limit(1)), True


async def _side_space(session: AsyncSession, rule: NotificationRuleRecord, found: str | None) -> ChatSpaceRecord | None:
    return await _picked(session, rule, found) if found in (workspace.PARTNER, workspace.MARKETING) else None


async def emit(session: AsyncSession, event: str, details: dict[str, Any], now: datetime) -> int:
    """Run every rule on the event. Never for a do-not-target account (spec 10.4)."""
    if details.get("do_not_target"):
        return 0
    details = await with_workspace(session, details)
    settings = await notification_settings.load(session)
    rules = (await session.scalars(select(NotificationRuleRecord).where(NotificationRuleRecord.event == event, NotificationRuleRecord.enabled.is_(True)).order_by(NotificationRuleRecord.position, NotificationRuleRecord.created_at))).all()
    fired = 0
    took_exclusive = False
    for rule in rules:
        if not matches(rule, details):
            continue
        if rule.exclusive:
            if took_exclusive:
                continue
            took_exclusive = True
        side_space = await _side_space(session, rule, details.get("workspace"))
        fired += await fire(session, rule, {**details, "chat_space_id": side_space.id, "chat_space_chosen": True} if side_space is not None else details, settings, now)
    return fired
