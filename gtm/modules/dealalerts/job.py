"""The deal alerts job: each morning, one post to the AE daily briefing space, and on Mondays the weekly clean-up.

It runs as a scheduled notification rule (``deal.alerts``), so the rule is the kill switch: off, it never runs. On, with ``dry_run`` set in its filters
(how it is seeded), it builds the post and writes it to the send log as a skipped send saying Dry run, sending nothing and marking nothing as told. Live, it queues the
post through the notifications rule like any other, and records which events it told so each is told once. Nothing here writes to a deal."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealalerts import data as snapshot
from gtm.modules.dealalerts.core import PT, event_key
from gtm.modules.dealalerts.engine import build
from gtm.modules.dealalerts.data import Config, Outcome
from gtm.modules.dealcycle import store
from gtm.modules.notifications import audience as who
from gtm.modules.notifications import events, render, service
from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSendRecord, NotificationSettingsRecord
from gtm.modules.notifications.vocabulary import COUNTS_FOR_DEDUPE

STALLED_DAYS = (1, 4)   # Tuesday and Friday mornings, Pacific
WEEKLY_DAY = 0          # Monday


def _dry(rule: NotificationRuleRecord) -> bool:
    return bool((rule.filters or {}).get("dry_run"))


async def _told_keys(session: AsyncSession, rule: NotificationRuleRecord) -> frozenset[str]:
    """The events already told in a live post: an event is told once."""
    rows = (await session.scalars(select(NotificationSendRecord.payload).where(NotificationSendRecord.rule_id == rule.id, NotificationSendRecord.status.in_(COUNTS_FOR_DEDUPE), NotificationSendRecord.is_test.is_(False)))).all()
    return frozenset(key for payload in rows for key in (payload or {}).get("event_keys", []))


def _mentions(text: str, people: dict[str, str], settings: NotificationSettingsRecord) -> str:
    """Chat-safe text with ``@Name`` turned into a mention. The text is escaped first: deal names come from outside."""
    safe = render.chat_safe(text)
    for name in sorted(people, key=len, reverse=True):
        safe = safe.replace(f"@{name}", who.mention(people[name], settings, name))
    return safe


CHAT_LIMIT = 3800   # Google Chat refuses a message over 4096 characters


def chunks(text: str, limit: int = CHAT_LIMIT) -> list[str]:
    """The post as messages Chat will take: split between lines, never inside one. A line is never cut, as one is never near the limit."""
    out: list[str] = []
    current = ""
    for line in text.split("\n"):
        if current and len(current) + 1 + len(line) > limit:
            out.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        out.append(current)
    return out


def _lines(outcome: Outcome) -> list[str]:
    """Every line posted, and why each other thing was left out: the log a person reads to trust the post."""
    out = []
    for c in outcome.conds:
        deal = c["deal"]["name"]
        out.append(f"posted: {deal}: {c['kind']}: {c['text']}" if c.get("posts") else f"left out: {deal}: {c['kind']}: {c['drop']}")
    return out


def _event_keys(outcome: Outcome) -> list[str]:
    return sorted({event_key(c["kind"], c["deal"]["id"], c["at"], c["owner"]) for c in outcome.conds if c.get("posts") and not c["state"] and c["kind"] != "waiting"})


def _has_content(outcome: Outcome, stalled_day: bool) -> bool:
    return bool(outcome.waiting or outcome.told or (stalled_day and (outcome.stalled or outcome.needs_owner or outcome.date_fixes)))


async def _config(session: AsyncSession, rule: NotificationRuleRecord, data: snapshot.Data) -> Config:
    cycle = await store.settings_of(session)
    by_email = {(u["email"] or "").lower(): u["id"] for u in data.users.values()}
    return Config(crm_url=events.crm_url(""), john_id=by_email.get((cycle.john_email or "").lower()), rakesh_id=by_email.get((cycle.rakesh_email or "").lower()), told=await _told_keys(session, rule))


async def _post(session: AsyncSession, rule: NotificationRuleRecord, settings: NotificationSettingsRecord, now: datetime, *, text: str, dedupe: str, people: dict[str, str], keys: list[str], log: list[str]) -> int:
    """Dry: written to the send log and nothing else. Live: queued through the rule, and its events recorded as told."""
    if _dry(rule):
        session.add(NotificationSendRecord(
            id=uuid.uuid4(), rule_id=rule.id, rule_name=rule.name, event=rule.event, channel="chat", chat_space_id=rule.chat_space_id, recipients=[], body=text, payload={"why": log, "event_keys": [], "dry_run": True},
            dedupe_key=dedupe, status="skipped", error="Dry run: this is what would have posted. Nothing was sent.", created_at=now,
        ))  # fmt: skip
        return 0
    queued = 0
    for number, part in enumerate(chunks(_mentions(text, people, settings))):
        suffix = "" if number == 0 else f":{number + 1}"
        queued += await service.fire(session, rule, {"dedupe": f"{dedupe}{suffix}", "tokens": {"post": part, "url": events.crm_url("/my-day")}, "chat_tokens": {"post": part}}, settings, now)
    first = await session.scalar(select(NotificationSendRecord).where(NotificationSendRecord.rule_id == rule.id, NotificationSendRecord.dedupe_key == dedupe).order_by(NotificationSendRecord.created_at.desc()).limit(1))
    if first is not None:   # the events are recorded as told on the first message: a later part that fails is retried, an event is never lost
        first.payload = {**(first.payload or {}), "event_keys": keys, "why": log}
    return queued


async def run(session: AsyncSession, rule: NotificationRuleRecord, settings: NotificationSettingsRecord, day: str, now: datetime) -> int:
    """One morning's posts for the rule. Returns how many were queued (a dry run queues none)."""
    if settings.paused:
        return 0
    data = await snapshot.load(session, now)
    outcome = build(data, await _config(session, rule, data), now)
    local = now.replace(tzinfo=timezone.utc).astimezone(PT)
    stalled_day = local.weekday() in STALLED_DAYS
    people = {u["name"]: u["email"] for u in data.users.values() if u.get("name") and u.get("email")}
    cycle = await store.settings_of(session)
    if cycle.john_email:
        people["John"] = cycle.john_email
    log, queued = _lines(outcome), 0
    if _has_content(outcome, stalled_day):
        queued += await _post(session, rule, settings, now, text=outcome.render(stalled_day), dedupe=f"deal-alerts:{day}:daily", people=people, keys=_event_keys(outcome), log=log)
    if local.weekday() == WEEKLY_DAY and outcome.weekly:
        queued += await _post(session, rule, settings, now, text=outcome.weekly, dedupe=f"deal-alerts:{day}:weekly", people=people, keys=[], log=[])
    return queued


async def due(session: AsyncSession, now: datetime, rules: list[tuple[NotificationRuleRecord, str]], settings: NotificationSettingsRecord) -> int:
    fired = 0
    for rule, day in rules:
        rule.last_run_on = day
        fired += await run(session, rule, settings, day, now)
    await session.commit()
    return fired

