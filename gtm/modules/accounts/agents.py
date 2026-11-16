"""What the agents have said about an account, read from their own tables.

Sourcing 1's fit and the facts it found, and Intent 1's latest score, signals and open alert. The list joins these once
each rather than asking per row, because its filters, sorts and counts cover every account.
"""
from __future__ import annotations

import re
import uuid
from datetime import timedelta
from typing import Any, NamedTuple

from sqlalchemy import Boolean, Integer, Select, String, column, false, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.schemas import AgentIntent, IntentAlertNote, IntentSignalNote
from gtm.modules.accounts.vocabulary import EMPTY
from gtm.platform.schemas import FieldSource
from gtm.platform.types import utc_now_naive

# Intent 1's own line: a score of 6 or more is high intent.
HIGH_INTENT = 6
SIGNALS_SHOWN = 12
SIGNAL_WINDOW = timedelta(days=90)
# Marks a value on the account that came from Sourcing 1, not from the record itself.
SOURCING_MARK = "sourcing_1"

_sourcing = table(
    "sourcing_accounts", column("id", UUID), column("company_id", UUID), column("tier", String), column("icp_fit", Integer), column("is_test", Boolean),
    column("research", JSONB), column("category", String), column("hq", String), column("employees_best", String), column("last_round_type", String),
    column("ownership", String), column("updated_at"),
)  # fmt: skip
_scores = table("intent_score_history", column("domain", String), column("score", Integer), column("trend", String), column("created_at"))
_alerts = table("intent_alerts", column("domain", String), column("title", String), column("kind", String), column("payload", JSONB), column("status", String), column("snoozed_until"), column("created_at"))
_signals = table(
    "intent_signal", column("id", UUID), column("domain", String), column("company_id", UUID), column("source", String), column("polarity", String), column("type", String),
    column("detail", String), column("date", String), column("source_url", String), column("strength", String), column("triage", String), column("created_at"), column("acted_on_at"),
)  # fmt: skip

# Only what research found: the backlog migration seeded its rows' fit from the old score and left their research empty.
LATEST_SOURCING = (
    select(_sourcing.c.company_id, _sourcing.c.tier, _sourcing.c.icp_fit, _sourcing.c.category, _sourcing.c.hq, _sourcing.c.employees_best, _sourcing.c.last_round_type, _sourcing.c.ownership)
    .where(_sourcing.c.company_id.is_not(None), _sourcing.c.is_test.is_(False), _sourcing.c.research.cast(String) != "{}")
    .distinct(_sourcing.c.company_id)
    .order_by(_sourcing.c.company_id, _sourcing.c.updated_at.desc())
    .subquery("latest_sourcing")
)
LATEST_SCORE = (
    select(_scores.c.domain, _scores.c.score, _scores.c.trend)
    .where(_scores.c.score.is_not(None))
    .distinct(_scores.c.domain)
    .order_by(_scores.c.domain, _scores.c.created_at.desc())
    .subquery("latest_score")
)
_is_open = (_alerts.c.status == "open", or_(_alerts.c.snoozed_until.is_(None), _alerts.c.snoozed_until <= func.current_date()))
OPEN_ALERT = (
    select(_alerts.c.domain, _alerts.c.title).where(*_is_open).distinct(_alerts.c.domain).order_by(_alerts.c.domain, _alerts.c.created_at.desc()).subquery("open_alert")
)


class AgentView(NamedTuple):
    tier: str | None = None
    fit: int | None = None
    category: str | None = None
    hq: str | None = None
    employees_best: str | None = None
    last_round_type: str | None = None
    ownership: str | None = None
    intent_score: int | None = None
    intent_trend: str | None = None
    alert_title: str | None = None


_COLUMNS = (
    LATEST_SOURCING.c.tier, LATEST_SOURCING.c.icp_fit, LATEST_SOURCING.c.category, LATEST_SOURCING.c.hq, LATEST_SOURCING.c.employees_best, LATEST_SOURCING.c.last_round_type,
    LATEST_SOURCING.c.ownership, LATEST_SCORE.c.score, LATEST_SCORE.c.trend, OPEN_ALERT.c.title,
)  # fmt: skip


def with_agents(stmt: Select) -> Select:
    """The account statement with AgentView's columns added last."""
    a = AccountRecord
    return (
        stmt.outerjoin(LATEST_SOURCING, LATEST_SOURCING.c.company_id == a.id)
        .outerjoin(LATEST_SCORE, LATEST_SCORE.c.domain == func.lower(a.domain))
        .outerjoin(OPEN_ALERT, OPEN_ALERT.c.domain == func.lower(a.domain))
        .add_columns(*_COLUMNS)
    )


async def view_of(session: AsyncSession, account_id: uuid.UUID) -> AgentView:
    row = (await session.execute(with_agents(select(AccountRecord.id).where(AccountRecord.id == account_id)))).first()
    return AgentView(*row[1:]) if row else AgentView()


def fit_clause(values: tuple[str, ...]) -> ColumnElement:
    """Accounts whose latest Sourcing 1 tier is one of these, or (EMPTY) that have none."""
    tiers = [value for value in values if value != EMPTY]
    matched = AccountRecord.id.in_(select(LATEST_SOURCING.c.company_id).where(LATEST_SOURCING.c.tier.in_(tiers))) if tiers else false()
    return or_(matched, AccountRecord.id.not_in(select(LATEST_SOURCING.c.company_id).where(LATEST_SOURCING.c.tier.is_not(None))) if EMPTY in values else false())


def intent_clause(values: tuple[str, ...]) -> ColumnElement:
    """Accounts Intent 1 scored high or low, or (EMPTY) hasn't scored yet."""
    domain = func.lower(AccountRecord.domain)
    score = LATEST_SCORE.c.score
    clauses = []
    if "high" in values:
        clauses.append(domain.in_(select(LATEST_SCORE.c.domain).where(score >= HIGH_INTENT)))
    if "low" in values:
        clauses.append(domain.in_(select(LATEST_SCORE.c.domain).where(score < HIGH_INTENT)))
    if EMPTY in values:
        clauses.append(domain.not_in(select(LATEST_SCORE.c.domain)))
    return or_(*clauses, false())


def _employees(value: str | None) -> int | None:
    """The first number in Sourcing 1's headcount ("1,200 (LinkedIn)"), which reads as text."""
    found = re.search(r"\d[\d,]*", value or "")
    return int(found.group().replace(",", "")) if found else None


def sourcing_facts(agents: AgentView) -> dict[str, Any]:
    """Sourcing 1's value for each company fact an account can be missing."""
    return {
        "industry": agents.category,
        "headquarters": agents.hq,
        "employee_count": _employees(agents.employees_best),
        "funding_stage": agents.last_round_type or agents.ownership,
    }


def sourcing_marks(account: AccountRecord, agents: AgentView) -> dict[str, FieldSource]:
    """The facts on the account page that come from Sourcing 1, because the record itself has nothing there."""
    return {name: FieldSource(source=SOURCING_MARK, at=None) for name, value in sourcing_facts(agents).items() if value not in (None, "") and getattr(account, name) in (None, "")}


async def evidence_row(session: AsyncSession, account_id: uuid.UUID) -> uuid.UUID | None:
    """The account's latest sourcing row with anything in it, as the agents' own context reads it; seeded rows hold no research."""
    rows = await session.execute(
        select(_sourcing.c.id, _sourcing.c.research).where(_sourcing.c.company_id == account_id, _sourcing.c.is_test.is_(False)).order_by(_sourcing.c.updated_at.desc())
    )
    return next((row.id for row in rows if row.research), None)


async def account_intent(session: AsyncSession, account_id: uuid.UUID, domain: str) -> AgentIntent | None:
    """Intent 1's read of the account: the score, what's open, and the signals behind them (a person's triage queue stays out)."""
    key = domain.lower()
    score = (await session.execute(
        select(_scores.c.score, _scores.c.trend, _scores.c.created_at).where(_scores.c.domain == key, _scores.c.score.is_not(None)).order_by(_scores.c.created_at.desc()).limit(1)
    )).first()  # fmt: skip
    alert = (await session.execute(select(_alerts.c.title, _alerts.c.kind, _alerts.c.payload).where(_alerts.c.domain == key, *_is_open).order_by(_alerts.c.created_at.desc()).limit(1))).first()
    rows = (await session.execute(
        select(_signals).where(or_(_signals.c.company_id == account_id, _signals.c.domain == key), _signals.c.triage.is_(None), _signals.c.created_at >= utc_now_naive() - SIGNAL_WINDOW)
        .order_by(_signals.c.created_at.desc()).limit(SIGNALS_SHOWN)
    )).all()  # fmt: skip
    if score is None and alert is None and not rows:
        return None
    payload = alert.payload if alert is not None and isinstance(alert.payload, dict) else {}
    return AgentIntent(
        score=score.score if score else None,
        trend=score.trend if score else None,
        checked_at=score.created_at if score else None,
        high=bool(score and score.score >= HIGH_INTENT),
        alert=IntentAlertNote(title=alert.title, kind=alert.kind, why_now=payload.get("why_now"), next_step=payload.get("suggested_next_step")) if alert else None,
        signals=[
            IntentSignalNote(id=row.id, polarity=row.polarity, source=row.source, type=row.type, detail=row.detail, date=row.date, url=row.source_url, strength=row.strength, acted_on_at=row.acted_on_at)
            for row in rows if row.detail
        ],
    )  # fmt: skip
