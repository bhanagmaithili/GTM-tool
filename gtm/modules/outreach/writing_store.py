"""Where the writing rules are kept (one place, edited in Settings → Writing rules), and the log of what agents' words broke."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import settings as outreach_settings_module
from gtm.modules.outreach.models import WritingCheckLogRecord
from gtm.modules.outreach import writing_rules
from gtm.modules.outreach.writing_rules import DEFAULT_CAPS, DEFAULT_OPENERS, DEFAULT_PHRASES, KINDS, RULE_LABELS, Problem, Rules, rules_from
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden

log_ = logging.getLogger(__name__)
KEY = "writing_rules"
COUNT_DAYS = 30
RETRIED = "writing_retry"


class WritingRulesChange(BaseModel):
    """Only what's sent is changed."""

    phrases: list[str] | None = Field(default=None, max_length=200)
    openers: list[str] | None = Field(default=None, max_length=200)
    caps: dict[str, int] | None = None
    partner_caps: dict[str, int] | None = None
    partner_tone: str | None = Field(default=None, max_length=writing_rules.MAX_TONE_CHARS)
    retry: bool | None = None


class RuleCount(BaseModel):
    message_type: str
    rule: str
    label: str
    count: int


class WritingRulesView(BaseModel):
    phrases: list[str]
    openers: list[str]
    caps: dict[str, int]
    partner_caps: dict[str, int]
    partner_tone: str
    default_partner_tone: str
    retry: bool
    default_phrases: list[str]
    default_openers: list[str]
    default_caps: dict[str, int]
    counts: list[RuleCount]
    days: int = COUNT_DAYS
    can_edit: bool


async def load(session: AsyncSession) -> Rules:
    return rules_from((await outreach_settings_module.state_of(session)).get(KEY))


async def save(session: AsyncSession, actor: Actor, change: WritingRulesChange, now: datetime) -> WritingRulesView:
    if not actor.is_admin:
        raise Forbidden("Only an admin can change the writing rules.")
    current = (await outreach_settings_module.state_of(session)).get(KEY)
    stored: dict[str, Any] = dict(current) if isinstance(current, dict) else {}
    stored.update({key: value for key, value in change.model_dump(exclude_none=True).items() if not (key == "partner_tone" and not value.strip())})
    # An empty list is a choice, so it's kept; anything invalid falls back inside rules_from.
    await outreach_settings_module.save_state(session, {KEY: stored})
    await session.commit()
    return await view(session, actor, now)


async def view(session: AsyncSession, actor: Actor, now: datetime) -> WritingRulesView:
    rules = await load(session)
    since = now - timedelta(days=COUNT_DAYS)
    rows = (await session.execute(
        select(WritingCheckLogRecord.message_type, WritingCheckLogRecord.rule, func.count()).where(WritingCheckLogRecord.created_at >= since).group_by(WritingCheckLogRecord.message_type, WritingCheckLogRecord.rule).order_by(func.count().desc())
    )).all()  # fmt: skip
    return WritingRulesView(
        phrases=list(rules.phrases), openers=list(rules.openers), caps={kind: rules.caps[kind] for kind in KINDS}, partner_caps={kind: rules.partner_caps[kind] for kind in KINDS}, partner_tone=rules.partner_tone, default_partner_tone=writing_rules.DEFAULT_PARTNER_TONE, retry=rules.retry, default_phrases=list(DEFAULT_PHRASES), default_openers=list(DEFAULT_OPENERS), default_caps=dict(DEFAULT_CAPS),
        counts=[RuleCount(message_type=kind, rule=rule, label=RULE_LABELS.get(rule, rule), count=count) for kind, rule, count in rows], can_edit=actor.is_admin,
    )  # fmt: skip


def log(session: AsyncSession, draft_id: uuid.UUID | None, message_type: str, found: list[Problem], *, retried: bool, now: datetime) -> None:
    for item in found:
        session.add(WritingCheckLogRecord(draft_id=draft_id, message_type=message_type, rule=item.rule, retried=retried, created_at=now))


PLAIN_RULES = (
    "Plain short sentences with one concrete detail and one clear ask. No stock openers or closers, no buzzwords, no em dashes, no \"not just X, but Y\", no lists of three."
)


def for_agent(rules: Rules, kind: str, of: str | None = None) -> dict[str, Any]:
    """What an agent is told about one item, in the shape of /data/handover/studio-contract-writing.md. Studio may ignore it: nothing here is needed for a draft to be written. Partnerships gets its own cap and a tone line."""
    partner = of == writing_rules.PARTNER
    return {"banned_phrases": [*rules.phrases, *rules.openers], "word_cap": writing_rules.caps_for(rules, of).get(kind), "plain_rules": f"{PLAIN_RULES} {rules.partner_tone}" if partner else PLAIN_RULES, **({"tone": rules.partner_tone} if partner else {})}


async def record(session: AsyncSession, draft_id: uuid.UUID | None, message_type: str, body: str | None, now: datetime) -> None:
    """Logs what an agent's words broke, for a message that isn't a prospect draft (a deal-cycle email). Flags only, and never raises: it must not stop a draft being kept."""
    try:
        async with session.begin_nested():
            from gtm.modules.outreach.writing_rules import problems

            log(session, draft_id, message_type, problems(body, message_type, await load(session)), retried=False, now=now)
    except Exception:  # noqa: BLE001
        log_.exception("writing rules: couldn't log a %s", message_type)
