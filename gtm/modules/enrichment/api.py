"""The provider order and what each provider has spent, for admins."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select

from gtm.modules.enrichment import providers
from gtm.modules.enrichment.models import ProviderCallRecord
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/enrichment", tags=["enrichment"])
_c = ProviderCallRecord


class ProviderOrder(BaseModel):
    phone: list[str] = Field(description="Tried in this order: moltsets (the Studio agents), then apollo.")
    email: list[str] = Field(description="Tried in this order: moltsets, then apollo.")
    linkedin_url: list[str] = Field(description="Tried in this order: moltsets, then apollo.")


class EnrichmentSettings(BaseModel):
    order: ProviderOrder
    phone_token_floor: int = Field(description="MoltSets isn't asked for a phone at or below this many phone tokens left.")
    records_per_hour: int = Field(description="MoltSets isn't asked for an email or LinkedIn address past this many records in an hour.")
    alert_emails: list[str] = Field(description="Told, besides the sales reviewers, when a provider fails or MoltSets can't serve a field.")
    phone_tokens_left: int | None = Field(description="The last count Studio reported, if it has.")
    records_last_hour: int
    serving: dict[str, bool] = Field(description="Whether Studio is asked for each field right now.")


class EnrichmentSettingsChange(BaseModel):
    order: ProviderOrder
    phone_token_floor: int = Field(ge=0)
    records_per_hour: int = Field(ge=1)
    alert_emails: list[str] = Field(default_factory=list)


class SpendRow(BaseModel):
    day: str
    provider: str
    field: str
    calls: int
    found: int
    none: int
    errors: int
    credits: int = Field(description="The provider's own credits. An estimate for Apollo (1 an email, 5 a phone): its API doesn't report what a call cost.")


class ProviderSpend(BaseModel):
    days: int
    rows: list[SpendRow]
    totals: dict[str, int] = Field(description="Credits by provider over the period.")


def _admin(actor: Any) -> None:
    if not actor.is_admin:
        raise Forbidden("The provider order and spend are for admins.")


async def _view(session: Any) -> EnrichmentSettings:
    from datetime import timedelta as _td

    from gtm.modules.migration import guards

    now = utc_now_naive()
    settings = await providers.load_settings(session)
    return EnrichmentSettings(
        order=ProviderOrder(**settings.order), phone_token_floor=settings.phone_token_floor, records_per_hour=settings.records_per_hour, alert_emails=settings.alert_emails,
        phone_tokens_left=await guards.tokens_left(session), records_last_hour=await guards.records_since(session, now - _td(hours=1)), serving=await providers.availability(session, now),
    )  # fmt: skip


@router.get("/settings", response_model=EnrichmentSettings)
async def get_enrichment_settings(session: DbSession, actor: CurrentActor) -> EnrichmentSettings:
    _admin(actor)
    return await _view(session)


@router.put("/settings", response_model=EnrichmentSettings)
async def put_enrichment_settings(body: EnrichmentSettingsChange, session: DbSession, actor: CurrentActor) -> EnrichmentSettings:
    _admin(actor)
    await providers.save_settings(session, body.order.model_dump(), body.phone_token_floor, body.records_per_hour, body.alert_emails, actor.user_id, utc_now_naive())
    await session.commit()
    return await _view(session)


@router.get("/provider-spend", response_model=ProviderSpend)
async def get_provider_spend(session: DbSession, actor: CurrentActor, days: int = 30) -> ProviderSpend:
    """Provider calls by day, provider and field, newest first."""
    _admin(actor)
    days = max(1, min(days, 366))
    since = utc_now_naive() - timedelta(days=days)
    day = func.to_char(_c.at, "YYYY-MM-DD")
    rows = (await session.execute(
        select(
            day.label("day"), _c.provider, _c.field, func.count().label("calls"),
            func.sum(case((_c.outcome == "found", 1), else_=0)).label("found"), func.sum(case((_c.outcome == "none", 1), else_=0)).label("none"),
            func.sum(case((_c.outcome.in_(("error", "out_of_credits")), 1), else_=0)).label("errors"), func.coalesce(func.sum(_c.credits), 0).label("credits"),
        ).where(_c.at >= since).group_by(day, _c.provider, _c.field).order_by(day.desc(), _c.provider, _c.field)
    )).all()  # fmt: skip
    out = [SpendRow(day=r.day, provider=r.provider, field=r.field, calls=r.calls, found=int(r.found or 0), none=int(r.none or 0), errors=int(r.errors or 0), credits=int(r.credits or 0)) for r in rows]
    totals: dict[str, int] = {}
    for row in out:
        totals[row.provider] = totals.get(row.provider, 0) + row.credits
    return ProviderSpend(days=days, rows=out, totals=totals)
