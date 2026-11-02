"""Why an account might be ready: Intent 1's read, the Recotap activity that feeds it, and warm intros.

Recotap scores accounts 0-100 from ad, website, G2 and Bombora activity (0 means
"not scored yet", not "no intent"). An account can carry more than one Recotap
row (one per domain); they merge as the classic app merges them: the highest
score, and the furthest journey stage, where the stage derived from a live deal
wins over Recotap's own. Warm intros come from the angel investor mappings.
"""
from __future__ import annotations

import uuid

from sqlalchemy import Integer, String, case, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID, array
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.customers import is_customer
from gtm.modules.accounts.lifecycle import has_open_deal

from gtm.modules.accounts.agents import account_intent
from gtm.modules.accounts.schemas import AccountSignals, RecotapIntent, WarmIntro, WarmIntroPerson
from gtm.modules.accounts.vocabulary import JOURNEY_STAGES, engagement_of
from gtm.platform.errors import NotFound

_recotap = table(
    "recotap_accounts", column("company_id", UUID), column("journey_stage", String), column("crm_journey_stage", String),
    column("score", Integer), column("icp_fit", String), column("advertising_activity_score", Integer), column("website_intent_score", Integer),
    column("g2_intent_score", Integer), column("bombora_intent_score", Integer), column("last_account_date"), column("pulled_at"), column("source", String),
)  # fmt: skip
_companies = table("companies", column("id", UUID), column("domain", String), column("deleted_at"))
_angels = table("angel_investors", column("id", UUID), column("name", String), column("current_role", String), column("current_company", String), column("linkedin_url", String))
_mappings = table(
    "angel_mappings", column("id", UUID), column("contact_id", UUID), column("company_id", UUID), column("angel_investor_id", UUID), column("strength", Integer),
    column("rank", Integer), column("connection_path", String), column("why_it_works", String), column("recommended_strategy", String),
)  # fmt: skip
_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("first_name", String), column("last_name", String), column("title", String))

_STAGES = array(JOURNEY_STAGES)


def _effective_stage():
    return func.coalesce(func.nullif(_recotap.c.crm_journey_stage, ""), func.nullif(_recotap.c.journey_stage, ""))


def intent_score_subquery(account_column):
    """An account's Recotap intent score (its best-scored row), for the list column, filter and sort."""
    return select(func.max(_recotap.c.score)).where(_recotap.c.company_id == account_column, _recotap.c.score > 0).scalar_subquery()


def journey_subquery(account_column):
    """An account's journey stage. A live deal says where it really is; failing that, its furthest stage across its Recotap rows (a deal's stage before Recotap's)."""
    furthest = func.max(func.array_position(_STAGES, _effective_stage()))
    recotap = select(_STAGES[furthest]).where(_recotap.c.company_id == account_column).scalar_subquery()
    return case((is_customer(account_column), "Customer"), (has_open_deal(account_column), "Opportunity"), else_=recotap)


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
    domain = await session.scalar(select(_companies.c.domain).where(_companies.c.id == account_id, _companies.c.deleted_at.is_(None)))
    if domain is None:
        raise NotFound("This account doesn't exist or was deleted.")
    return AccountSignals(
        intent=await account_intent(session, account_id, domain),
        recotap=await _recotap_intent(session, account_id),
        warm_intros=await _warm_intros(session, account_id),
    )
