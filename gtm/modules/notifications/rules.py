"""Settings → Notifications: reading and saving the spaces, the rules and what's around them."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import String, column, func, select, table
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import google_chat
from gtm.modules.mailboxes.models import connections
from gtm.modules.notifications import events as notification_events
from gtm.modules.notifications import service
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import ChatSpaceRecord, NotificationRuleRecord, NotificationSendRecord, NotificationSettingsRecord
from gtm.modules.notifications.render import unknown_tokens
from gtm.modules.notifications.schemas import (
    EventView, NotificationsOverview, QueuedTest, RuleAudience, RuleBody, RuleFilters, RuleSchedule, RuleView, SenderOption, SendPage, SendView, SettingsBody, SpaceBody, SpaceTest, SpaceView,
)  # fmt: skip
from gtm.modules.notifications.vocabulary import DEMOS, EVENTS, HIGH_INTENT
from gtm.platform import access_log
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.secrets import seal, unseal

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
_workspace = table("workspace_settings", column("report_sender_email", String), column("report_sender_connected_email", String), column("id"))


def _emails(values: list[str], label: str) -> list[str]:
    cleaned = notification_settings.clean_emails(values)
    for email in cleaned:
        if not _EMAIL.fullmatch(email):
            raise Unprocessable(f"{email} in {label} isn't an email address.")
    return cleaned


def _space_view(space: ChatSpaceRecord) -> SpaceView:
    url = notification_settings.webhook_of(space)
    return SpaceView(id=space.id, key=space.key, name=space.name, enabled=space.enabled, has_webhook=bool(url), uses_server_webhook=bool(url) and not unseal(space.webhook_sealed), allowed_here=bool(url) and google_chat.allowed_here(url), late_alert_emails=list(space.late_alert_emails or []))


def _problem(rule: NotificationRuleRecord, spaces: dict[uuid.UUID, ChatSpaceRecord], settings: NotificationSettingsRecord) -> str | None:
    if rule.chat_space_id:
        problem = notification_settings.can_post(spaces.get(rule.chat_space_id))
        if problem:
            return problem
    for side, wanted in (rule.chat_space_by_workspace or {}).items():
        space = spaces.get(uuid.UUID(str(wanted))) if wanted else None
        if space is not None and not service.usable(space):
            return f"The {side} side's space ({space.name}) can't be posted to yet, so that side posts where it always has."
    if rule.send_email:
        spec = rule.recipients or {}
        names_people = spec.get("emails") or spec.get("attendees") or spec.get("approvers") or spec.get("owner") or spec.get("ae")
        if spec.get("reviewers") and not (settings.sales_reviewers or settings.partner_reviewers) and not names_people:
            return "No reviewers are set below, so this emails nobody."
        if not names_people and not spec.get("reviewers") and not spec.get("fallback"):
            return "This emails nobody yet."
        if (spec.get("owner") or spec.get("ae") or spec.get("fallback")) and not settings.fallback_emails:
            return "The fallback list is empty, so an alert nobody owns reaches nobody."
    return None


def _by_side(rule: NotificationRuleRecord) -> dict[str, uuid.UUID | None]:
    return {side: (uuid.UUID(str(wanted)) if wanted else None) for side, wanted in (rule.chat_space_by_workspace or {}).items() if side in ("partner", "marketing")}


def _rule_view(rule: NotificationRuleRecord, spaces: dict[uuid.UUID, ChatSpaceRecord], settings: NotificationSettingsRecord) -> RuleView:
    return RuleView(
        id=rule.id, key=rule.key, name=rule.name, event=rule.event, enabled=rule.enabled, exclusive=rule.exclusive, filters=RuleFilters(**(rule.filters or {})), chat_space_id=rule.chat_space_id, chat_space_by_workspace=_by_side(rule), send_email=rule.send_email,
        recipients=RuleAudience(**(rule.recipients or {})), tags=RuleAudience(**(rule.tags or {})), timing=rule.timing, schedule=RuleSchedule(**(rule.schedule or {})), dedupe_hours=rule.dedupe_hours, followup_hours=rule.followup_hours,
        chat_template=rule.chat_template, email_subject=rule.email_subject, email_template=rule.email_template, last_run_on=rule.last_run_on, problem=_problem(rule, spaces, settings) if rule.enabled else None,
    )  # fmt: skip


async def overview(session: AsyncSession, *, can_edit: bool, now: datetime) -> NotificationsOverview:
    settings = await notification_settings.load(session)
    spaces = list((await session.scalars(select(ChatSpaceRecord).order_by(func.lower(ChatSpaceRecord.name)))).all())
    by_id = {space.id: space for space in spaces}
    keyed = {space.key: space for space in spaces if space.key}
    rules = (await session.scalars(select(NotificationRuleRecord).order_by(NotificationRuleRecord.position, NotificationRuleRecord.created_at))).all()
    sender = (await session.execute(select(_workspace.c.report_sender_email, _workspace.c.report_sender_connected_email).limit(1))).first()
    report_sender = sender.report_sender_connected_email if sender and sender.report_sender_connected_email else None
    mailboxes = (await session.scalars(select(connections.c.email_address).order_by(connections.c.email_address))).all()
    options = [SenderOption(email=email, label=email) for email in dict.fromkeys(mailboxes) if email and email != report_sender]
    failed = await session.scalar(select(func.count()).select_from(NotificationSendRecord).where(NotificationSendRecord.status == "failed", NotificationSendRecord.created_at >= now - timedelta(hours=24))) or 0
    return NotificationsOverview(
        can_edit=can_edit, production=get_settings().is_production, report_sender=report_sender, sender_options=options, spaces=[_space_view(space) for space in spaces], rules=[_rule_view(rule, by_id, settings) for rule in rules],
        settings=SettingsBody(paused=settings.paused, intent_silent_mode=settings.intent_silent_mode, fallback_emails=settings.fallback_emails or [], sales_reviewers=settings.sales_reviewers or [], partner_reviewers=settings.partner_reviewers or [], sender_mailbox=settings.sender_mailbox, chat_user_ids=settings.chat_user_ids or {}),
        events=[EventView(key=key, label=info.label, description=info.description, tokens=list(info.tokens), scheduled=info.scheduled, built_in=info.built_in, sides=info.sides) for key, info in EVENTS.items()],
        side_defaults={side: (found.id if (found := keyed.get(key)) is not None else None) for side, key in service.SPACES.items()}, failed_last_day=failed,
    )  # fmt: skip


async def save_settings(session: AsyncSession, body: SettingsBody, now: datetime, *, actor_id: uuid.UUID | None = None) -> None:
    row = await notification_settings.load(session)
    if row.intent_silent_mode != body.intent_silent_mode:
        await access_log.record(session, actor_id=actor_id, action="intent_silent_mode", target_type="notification_settings", target_id="1", summary=f"Turned intent silent mode {'on' if body.intent_silent_mode else 'off'}", detail={"silent": body.intent_silent_mode})
        row.intent_silent_mode = body.intent_silent_mode
    row.paused, row.fallback_emails, row.sales_reviewers, row.partner_reviewers = body.paused, _emails(body.fallback_emails, "the fallback list"), _emails(body.sales_reviewers, "sales reviewers"), _emails(body.partner_reviewers, "partner reviewers")
    row.sender_mailbox = (body.sender_mailbox or "").strip().lower() or None
    row.chat_user_ids = {email.strip().lower(): value.strip() for email, value in body.chat_user_ids.items() if email.strip() and value.strip()}
    row.updated_at = now
    await session.commit()


def _webhook(value: str | None) -> str | None:
    cleaned = (value or "").strip()
    if not cleaned:
        return None
    if not google_chat.is_webhook(cleaned):
        raise Unprocessable("That isn't a Google Chat webhook address. It starts with https://chat.googleapis.com/v1/spaces/.")
    return seal(cleaned)


async def _space(session: AsyncSession, space_id: uuid.UUID) -> ChatSpaceRecord:
    found = await session.get(ChatSpaceRecord, space_id)
    if found is None:
        raise NotFound("That chat space doesn't exist.")
    return found


async def add_space(session: AsyncSession, body: SpaceBody, now: datetime) -> None:
    session.add(ChatSpaceRecord(id=uuid.uuid4(), name=body.name.strip(), enabled=body.enabled, webhook_sealed=_webhook(body.webhook_url), created_at=now, updated_at=now))
    await session.commit()


async def change_space(session: AsyncSession, space_id: uuid.UUID, body: SpaceBody, now: datetime) -> None:
    space = await _space(session, space_id)
    space.name, space.enabled, space.updated_at = body.name.strip(), body.enabled, now
    if body.webhook_url is not None and body.webhook_url.strip():
        space.webhook_sealed = _webhook(body.webhook_url)
    if body.late_alert_emails is not None:
        space.late_alert_emails = _emails(body.late_alert_emails, "the late alert tags")
    await session.commit()


async def delete_space(session: AsyncSession, space_id: uuid.UUID) -> None:
    space = await _space(session, space_id)
    if space.key:
        raise Conflict(f"Rules rely on {space.name}. Switch it off instead.")
    if await session.scalar(select(NotificationRuleRecord.id).where(NotificationRuleRecord.chat_space_id == space_id).limit(1)):
        raise Conflict("A rule still posts here. Point it somewhere else first.")
    await session.delete(space)
    await session.commit()


async def test_space(session: AsyncSession, space_id: uuid.UUID, actor_name: str) -> SpaceTest:
    """A real post, straight away, so whoever set it up can see it land."""
    space = await _space(session, space_id)
    url = notification_settings.webhook_of(space)
    if not url:
        return SpaceTest(ok=False, detail=f"{space.name} has no webhook yet.")
    if not google_chat.allowed_here(url):
        return SpaceTest(ok=False, detail="Outside production, only allowlisted chat spaces hear anything, and this one isn't on the list.")
    try:
        await google_chat.post(url, f"Test from Beacon CRM, sent by {actor_name}. Notifications will reach {space.name}.")
    except google_chat.ChatError as error:
        return SpaceTest(ok=False, detail=str(error))
    return SpaceTest(ok=True, detail=f"Posted to {space.name}.")


def _check_rule(body: RuleBody) -> None:
    if body.event not in EVENTS:
        raise Unprocessable("Pick what sets this rule off. If this rule is for something Beacon no longer sends, switch it off instead.")
    if not _TIME.fullmatch(body.schedule.time):
        raise Unprocessable("A time must look like 09:00.")
    try:
        ZoneInfo(body.schedule.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise Unprocessable(f"{body.schedule.timezone} isn't a time zone.") from None
    has_chat = bool(body.chat_space_id or any(body.chat_space_by_workspace.values()))
    if not has_chat and not body.send_email:
        raise Unprocessable("A rule needs a chat space, email, or both.")
    if not EVENTS[body.event].built_in:
        if has_chat and not body.chat_template.strip():
            raise Unprocessable("The chat message is empty.")
        if body.send_email and not (body.email_subject.strip() and body.email_template.strip()):
            raise Unprocessable("The email needs a subject and a message.")
        known = EVENTS[body.event].tokens
        for name in unknown_tokens(f"{body.chat_template}\n{body.email_subject}\n{body.email_template}", known):
            raise Unprocessable(f"{{{name}}} isn't something this rule can fill in. It can use {' '.join(f'{{{token}}}' for token in known)}.")


def _apply(rule: NotificationRuleRecord, body: RuleBody, now: datetime) -> None:
    rule.name, rule.event, rule.enabled, rule.exclusive = body.name.strip(), body.event, body.enabled, body.exclusive
    rule.filters, rule.chat_space_id, rule.send_email = body.filters.model_dump(exclude_defaults=True), body.chat_space_id, body.send_email
    rule.chat_space_by_workspace = {side: str(space) for side, space in body.chat_space_by_workspace.items() if space} if EVENTS[body.event].sides else {}
    rule.recipients = {**body.recipients.model_dump(exclude_defaults=True), **({"emails": _emails(body.recipients.emails, "the rule's people")} if body.recipients.emails else {}), **({"exclude": _emails(body.recipients.exclude, "the rule's exceptions")} if body.recipients.exclude else {})}
    rule.tags = {**body.tags.model_dump(exclude_defaults=True), **({"emails": _emails(body.tags.emails, "the rule's tags")} if body.tags.emails else {})}
    rule.timing, rule.schedule, rule.dedupe_hours, rule.followup_hours = body.timing, body.schedule.model_dump(), body.dedupe_hours, body.followup_hours
    rule.chat_template, rule.email_subject, rule.email_template, rule.updated_at = body.chat_template, body.email_subject, body.email_template, now


async def _rule(session: AsyncSession, rule_id: uuid.UUID) -> NotificationRuleRecord:
    found = await session.get(NotificationRuleRecord, rule_id)
    if found is None:
        raise NotFound("That rule doesn't exist.")
    return found


async def _check_space_exists(session: AsyncSession, body: RuleBody) -> None:
    for wanted in (body.chat_space_id, *body.chat_space_by_workspace.values()):
        if wanted and await session.get(ChatSpaceRecord, wanted) is None:
            raise Unprocessable("That chat space doesn't exist.")


async def add_rule(session: AsyncSession, body: RuleBody, now: datetime) -> None:
    _check_rule(body)
    await _check_space_exists(session, body)
    last = await session.scalar(select(func.max(NotificationRuleRecord.position))) or 0
    rule = NotificationRuleRecord(id=uuid.uuid4(), position=last + 10, created_at=now)
    _apply(rule, body, now)
    session.add(rule)
    await session.commit()


async def change_rule(session: AsyncSession, rule_id: uuid.UUID, body: RuleBody, now: datetime) -> None:
    _check_rule(body)
    await _check_space_exists(session, body)
    rule = await _rule(session, rule_id)
    if rule.event != body.event and rule.key:
        raise Conflict("A starting rule keeps its trigger. Add a new rule for something else.")
    _apply(rule, body, now)
    await session.commit()


async def switch_rule(session: AsyncSession, rule_id: uuid.UUID, enabled: bool, now: datetime) -> None:
    rule = await _rule(session, rule_id)
    rule.enabled, rule.updated_at = enabled, now
    await session.commit()


async def delete_rule(session: AsyncSession, rule_id: uuid.UUID) -> None:
    rule = await _rule(session, rule_id)
    if rule.key:
        raise Conflict("A starting rule can be paused, not deleted.")
    await session.delete(rule)
    await session.commit()


async def test_rule(session: AsyncSession, rule_id: uuid.UUID, actor_email: str, now: datetime) -> QueuedTest:
    """Sample details through the real template and the real delivery. Email only reaches whoever pressed it, and chat tags nobody."""
    rule = await _rule(session, rule_id)
    settings = await notification_settings.load(session)
    info = EVENTS.get(rule.event)
    if info is None:
        raise Unprocessable("This rule is for something Beacon no longer sends, so there is nothing to test. Switch it off or delete it.")
    if info.built_in and rule.event != DEMOS:
        raise Unprocessable("The CRM writes this post when the real thing happens. To check where it lands, use Test on the chat space.")
    tokens = {**info.sample, "url": notification_events.crm_url("/settings/notifications")}
    details = {"tokens": tokens}
    if rule.event == HIGH_INTENT:
        details.update(owner={"email": actor_email, "name": "Sample Owner", "role": "ae"}, has_owner_line=True)
    if rule.event == DEMOS:
        session.add(NotificationSendRecord(id=uuid.uuid4(), rule_id=rule.id, rule_name=rule.name, event=rule.event, channel="chat", chat_space_id=rule.chat_space_id, recipients=[], body="[Test] 📅 Tomorrow's Account Meetings: a test of where the digest posts.", payload={}, status="pending", is_test=True, created_at=now))
        await session.commit()
        return QueuedTest(queued=1, detail="Test queued. It goes within a minute; the log below says how it went.")
    queued = service.queue(session, rule, details, settings, now, status="pending", key=None, test_email=actor_email)
    await session.commit()
    return QueuedTest(queued=queued, detail="Test queued. It goes within a minute; the log below says how it went.")


async def sends(session: AsyncSession, *, status: str | None, rule_id: uuid.UUID | None, limit: int, offset: int) -> SendPage:
    _x = NotificationSendRecord
    conditions = [condition for condition in (_x.status == status if status else None, _x.rule_id == rule_id if rule_id else None) if condition is not None]
    total = await session.scalar(select(func.count()).select_from(_x).where(*conditions)) or 0
    rows = (await session.execute(
        select(_x, ChatSpaceRecord.name).outerjoin(ChatSpaceRecord, ChatSpaceRecord.id == _x.chat_space_id).where(*conditions).order_by(_x.created_at.desc(), _x.id).limit(limit).offset(offset)
    )).all()  # fmt: skip
    return SendPage(
        items=[
            SendView(id=row.id, rule_id=row.rule_id, rule_name=row.rule_name, event=row.event, channel=row.channel, space_name=name, recipients=row.recipients or [], subject=row.subject, body=row.body, status=row.status, error=row.error, is_test=row.is_test, created_at=row.created_at, sent_at=row.sent_at)
            for row, name in rows
        ],
        total=total, limit=limit, offset=offset,
    )  # fmt: skip

