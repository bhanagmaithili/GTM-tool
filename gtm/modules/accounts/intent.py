"""Why an account might be ready: Recotap intent, news, the AI research's signals and warm intros.

Recotap scores accounts 0-100 from ad, website, G2 and Bombora activity (0 means
"not scored yet", not "no intent"). An account can carry more than one Recotap
row (one per domain); they merge as the classic app merges them: the highest
score, and the furthest journey stage, where the stage derived from a live deal
wins over Recotap's own. News comes from Google News (free); the research
signals from the ICP research run (web search and Claude); warm intros from the
angel investor mappings.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Integer, String, column, func, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID, array
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.schemas import AccountSignals, NewsSignal, RecotapIntent, ResearchSignal, ResearchSignals, WarmIntro, WarmIntroPerson
from gtm.modules.accounts.vocabulary import JOURNEY_STAGES, engagement_of
from gtm.platform.errors import NotFound

_recotap = table(
    "recotap_accounts", column("company_id", UUID), column("journey_stage", String), column("crm_journey_stage", String),
    column("score", Integer), column("icp_fit", String), column("advertising_activity_score", Integer), column("website_intent_score", Integer),
    column("g2_intent_score", Integer), column("bombora_intent_score", Integer), column("last_account_date"), column("pulled_at"), column("source", String),
)  # fmt: skip
_signals = table(
    "signals", column("id", UUID), column("company_id", UUID), column("signal_type", String), column("source", String), column("title", String),
    column("url", String), column("summary", String), column("published_at"), column("created_at"),
)  # fmt: skip
_companies = table("companies", column("id", UUID), column("intent_signals", JSONB), column("deleted_at"))
_angels = table("angel_investors", column("id", UUID), column("name", String), column("current_role", String), column("current_company", String), column("linkedin_url", String))
_mappings = table(
    "angel_mappings", column("id", UUID), column("contact_id", UUID), column("company_id", UUID), column("angel_investor_id", UUID), column("strength", Integer),
    column("rank", Integer), column("connection_path", String), column("why_it_works", String), column("recommended_strategy", String),
)  # fmt: skip
_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("first_name", String), column("last_name", String), column("title", String))

NEWS_SHOWN = 8
_STAGES = array(JOURNEY_STAGES)


def _effective_stage():
    return func.coalesce(func.nullif(_recotap.c.crm_journey_stage, ""), func.nullif(_recotap.c.journey_stage, ""))


def intent_score_subquery(account_column):
    """An account's Recotap intent score (its best-scored row), for the list column, filter and sort."""
    return select(func.max(_recotap.c.score)).where(_recotap.c.company_id == account_column, _recotap.c.score > 0).scalar_subquery()


def journey_subquery(account_column):
    """An account's furthest journey stage across its Recotap rows (a deal's stage before Recotap's)."""
    furthest = func.max(func.array_position(_STAGES, _effective_stage()))
    return select(_STAGES[furthest]).where(_recotap.c.company_id == account_column).scalar_subquery()


async def _recotap_intent(session: AsyncSession, account_id: uuid.UUID) -> RecotapIntent | None:
    rows = (await session.execute(select(_recotap).where(_recotap.c.company_id == account_id))).all()
    if not rows:
        return None

    def best(name: str) -> int | None:
        return max((value for row in rows if (value := getattr(row, name)) is not None), default=None)

    def furthest(values: list[str | None]) -> str | None:
        known = [value for value in values if value in JOURNEY_STAGES]
        return max(known, key=JOURNEY_STAGES.index) if known else None

    crm, recotap = furthest([row.crm_journey_stage for row in rows]), furthest([row.journey_stage for row in rows])
    score = best("score")
    return RecotapIntent(
        score=score if score and score > 0 else None,
        engagement=engagement_of(score),
        journey_stage=crm or recotap,
        journey_source="crm" if crm else "recotap" if recotap else None,
        recotap_stage=recotap,
        icp_fit=next((row.icp_fit for row in rows if row.icp_fit), None),
        website=best("website_intent_score"),
        g2=best("g2_intent_score"),
        bombora=best("bombora_intent_score"),
        advertising=best("advertising_activity_score"),
        last_activity_at=max((row.last_account_date for row in rows if row.last_account_date), default=None),
        synced_at=max((row.pulled_at for row in rows if row.pulled_at), default=None),
        sample=all(row.source == "seed" for row in rows),
    )


def _research(intent_signals: Any) -> ResearchSignals | None:
    """The latest research run's signals (or the imported analyst's when it hasn't run)."""
    if not isinstance(intent_signals, dict):
        return None
    found = intent_signals.get("generated_signals") or intent_signals.get("uploaded_signals") or {}

    def read(items: Any) -> list[ResearchSignal]:
        return [
            ResearchSignal(label=str(item.get("label") or item.get("key") or "Signal"), detail=str(item["value"]))
            for item in items if isinstance(item, dict) and item.get("value")
        ] if isinstance(items, list) else []  # fmt: skip

    positive, negative = read(found.get("positive")), read(found.get("negative"))
    classification = intent_signals.get("generated_classification") or intent_signals.get("uploaded_classification")
    if not (positive or negative or classification):
        return None
    return ResearchSignals(
        positive=positive,
        negative=negative,
        classification=classification,
        confidence=intent_signals.get("generated_confidence") or intent_signals.get("uploaded_confidence"),
        evidence=intent_signals.get("research_evidence_level"),
    )


async def _warm_intros(session: AsyncSession, account_id: uuid.UUID) -> list[WarmIntro]:
    m, a, c = _mappings, _angels, _contacts
    rows = (
        await session.execute(
            select(m, a.c.name.label("angel"), a.c.current_role, a.c.current_company, a.c.linkedin_url, c.c.first_name, c.c.last_name, c.c.title)
            .join(a, a.c.id == m.c.angel_investor_id)
            .join(c, c.c.id == m.c.contact_id)
            .where((m.c.company_id == account_id) | (c.c.company_id == account_id))
            .order_by(m.c.rank, m.c.strength.desc())
        )
    ).all()
    return [
        WarmIntro(
            id=row.id,
            through=row.angel,
            through_role=" at ".join(part for part in (row.current_role, row.current_company) if part) or None,
            through_linkedin=row.linkedin_url,
            to=WarmIntroPerson(id=row.contact_id, name=" ".join(p for p in (row.first_name, row.last_name) if p) or "Unnamed prospect", title=row.title),
            strength=row.strength,
            path=row.connection_path,
            why=row.why_it_works,
            approach=row.recommended_strategy,
        )
        for row in rows
    ]


async def account_signals(session: AsyncSession, account_id: uuid.UUID) -> AccountSignals:
    company = (await session.execute(select(_companies.c.intent_signals).where(_companies.c.id == account_id, _companies.c.deleted_at.is_(None)))).first()
    if company is None:
        raise NotFound("This account doesn't exist or was deleted.")
    s = _signals
    news = (
        await session.execute(
            select(s).where(s.c.company_id == account_id).order_by(func.coalesce(s.c.published_at, s.c.created_at).desc()).limit(NEWS_SHOWN)
        )
    ).all()
    return AccountSignals(
        recotap=await _recotap_intent(session, account_id),
        news=[
            NewsSignal(id=row.id, kind=row.signal_type, source=row.source, title=row.title, url=row.url, summary=row.summary, published_at=row.published_at or row.created_at)
            for row in news
        ],
        research=_research(company.intent_signals),
        warm_intros=await _warm_intros(session, account_id),
    )
