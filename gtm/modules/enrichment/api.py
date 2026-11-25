"""The provider order and what each provider has spent, for admins."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select

from gtm.modules.enrichment import alerts, providers, spend
from gtm.modules.enrichment.models import ProviderCallRecord
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/enrichment", tags=["enrichment"])
_c = ProviderCallRecord


class ProviderOrder(BaseModel):
    phone: list[str] = Field(description="Tried in this order: moltsets (the Studio agents), then apollo. crustdata may be listed; it is always the third step and asks only while its own switch is on.")
    email: list[str] = Field(description="Tried in this order: moltsets, then apollo.")
    linkedin_url: list[str] = Field(description="Tried in this order: moltsets, then apollo.")


class EnrichmentSettings(BaseModel):
    order: ProviderOrder
    phone_token_floor: int = Field(description="MoltSets isn't asked for a phone at or below this many phone tokens left.")
    records_per_hour: int = Field(description="MoltSets isn't asked for an email or LinkedIn address past this many records in an hour.")
    alert_emails: list[str] = Field(description="Told, besides the sales reviewers, when a provider fails or MoltSets can't serve a field.")
    phone_tokens_left: int | None = Field(description="The count the CRM goes by: Studio's last report or the one an admin typed, unless it is older than tokens_stale_hours (then unknown, and phone is served).")
    phone_tokens_last: int | None = Field(description="The count as last given, even when too old to go by.")
    phone_tokens_at: datetime | None = Field(description="When that count was reported or typed.")
    phone_tokens_source: str | None = Field(description="studio or admin.")
    phone_tokens_set_by: str | None = Field(description="Who typed it, when an admin did.")
    phone_tokens_stale: bool
    tokens_stale_hours: int
    apollo_fill_on: bool = Field(description="Apollo fills what a finished Studio run left blank. Off until an admin turns it on.")
    apollo_daily_alert: int = Field(description="The CRM emails the alert people once a day when the last 24 hours of Apollo credits pass this number. It never blocks anything.")
    apollo_credits_24h: int = Field(description="Apollo credits used in the last 24 hours (an estimate: 1 an email, 5 a phone).")
    crustdata_fill_on: bool = Field(description="Crustdata, the third source, asks for what MoltSets and Apollo left blank (and for an account neither knows). Off until an admin turns it on.")
    crustdata_daily_cap: int = Field(description="Crustdata asks no more once this many credits were used in any 24 hours. 0 means no cap.")
    crustdata_credits_24h: int = Field(description="Crustdata credits used in the last 24 hours, as logged (each call rounded up to whole credits).")
    prospeo_fill_on: bool = Field(description="Prospeo, the fourth source, asks for a mobile number that MoltSets, Apollo and Crustdata left blank (the email that comes with it is kept when the person has none). Off until an admin turns it on.")
    prospeo_credits_24h: int = Field(description="Prospeo credits used in the last 24 hours, as worked out from what was found (1 an email, 10 a mobile).")
    provider_alerts_on: bool = Field(description="Heads-ups before MoltSets or Exa runs out, and when runs keep finding nothing. Off until an admin turns it on; sends only the provider-problem mail, once a day.")
    moltsets_low_at: int = Field(description="Heads-up when MoltSets phone tokens are at or below this (and above the floor). Default 3 x the floor.")
    exa_low_at: int = Field(description="Heads-up when Studio reports Exa credits left at or below this. Needs Studio to report exa_credits_left.")
    no_success_runs: int = Field(description="Heads-up when the last this-many finished runs of a provider's jobs all failed or found nothing.")
    exa_credits_left: int | None = Field(description="The last Exa credit count Studio reported, None when it never has.")
    records_last_hour: int
    serving: dict[str, bool] = Field(description="Whether Studio is asked for each field right now.")


class EnrichmentSettingsChange(BaseModel):
    order: ProviderOrder
    phone_token_floor: int = Field(ge=0)
    records_per_hour: int = Field(ge=1)
    alert_emails: list[str] = Field(default_factory=list)
    tokens_stale_hours: int | None = Field(None, ge=1, description="A Studio count older than this is unknown.")
    apollo_fill_on: bool | None = Field(None, description="Turn Apollo's fill after Studio runs on or off. Left out, it stays as it is.")
    apollo_daily_alert: int | None = Field(None, ge=1, description="The Apollo daily alert level. Left out, it stays as it is.")
    crustdata_fill_on: bool | None = Field(None, description="Turn the Crustdata third step on or off. Left out, it stays as it is.")
    crustdata_daily_cap: int | None = Field(None, ge=0, description="Crustdata credits allowed in any 24 hours; 0 means no cap. Left out, it stays as it is.")
    prospeo_fill_on: bool | None = Field(None, description="Turn the Prospeo fourth step on or off. Left out, it stays as it is.")
    phone_tokens_now: int | None = Field(None, ge=0, description="The count MoltSets shows now; it stands until Studio reports a newer one.")
    provider_alerts_on: bool | None = Field(None, description="Turn the low-balance and no-success heads-ups on or off. Left out, it stays as it is.")
    moltsets_low_at: int | None = Field(None, ge=0, description="MoltSets low-balance level, in phone tokens. Left out, it stays as it is.")
    exa_low_at: int | None = Field(None, ge=0, description="Exa low-balance level, in credits. Left out, it stays as it is.")
    no_success_runs: int | None = Field(None, ge=1, description="How many finished runs in a row with nothing found raise the heads-up. Left out, it stays as it is.")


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
    tokens = await providers.phone_tokens(session, now)
    levels = alerts.settings_of(settings.blocked, settings.phone_token_floor)
    who = await session.scalar(select(UserRecord.name).where(UserRecord.id == tokens.by_id)) if tokens.by_id else None
    return EnrichmentSettings(
        order=ProviderOrder(**settings.order), phone_token_floor=settings.phone_token_floor, records_per_hour=settings.records_per_hour, alert_emails=settings.alert_emails,
        phone_tokens_left=tokens.value, phone_tokens_last=tokens.last, phone_tokens_at=tokens.at, phone_tokens_source=tokens.source, phone_tokens_set_by=who, phone_tokens_stale=tokens.stale, tokens_stale_hours=settings.tokens_stale_hours, apollo_fill_on=settings.apollo_fill_on, apollo_daily_alert=await spend.daily_alert_level(session), apollo_credits_24h=await spend.credits_last_24_hours(session, now), crustdata_fill_on=settings.crustdata_fill_on, crustdata_daily_cap=settings.crustdata_daily_cap, crustdata_credits_24h=await spend.credits_last_24_hours(session, now, "crustdata"), prospeo_fill_on=settings.prospeo_fill_on, prospeo_credits_24h=await spend.credits_last_24_hours(session, now, "prospeo"), records_last_hour=await guards.records_since(session, now - _td(hours=1)), serving=await providers.availability(session, now),
        provider_alerts_on=levels["on"], moltsets_low_at=levels["moltsets_low_at"], exa_low_at=levels["exa_low_at"], no_success_runs=levels["no_success_runs"], exa_credits_left=await alerts.exa_credits(session, now, 24 * 365),
    )  # fmt: skip


@router.get("/settings", response_model=EnrichmentSettings)
async def get_enrichment_settings(session: DbSession, actor: CurrentActor) -> EnrichmentSettings:
    _admin(actor)
    return await _view(session)


@router.put("/settings", response_model=EnrichmentSettings)
async def put_enrichment_settings(body: EnrichmentSettingsChange, session: DbSession, actor: CurrentActor) -> EnrichmentSettings:
    _admin(actor)
    await providers.save_settings(session, body.order.model_dump(), body.phone_token_floor, body.records_per_hour, body.alert_emails, actor.user_id, utc_now_naive(), tokens_stale_hours=body.tokens_stale_hours, tokens_now=body.phone_tokens_now, apollo_fill_on=body.apollo_fill_on, apollo_daily_alert=body.apollo_daily_alert, crustdata_fill_on=body.crustdata_fill_on, crustdata_daily_cap=body.crustdata_daily_cap, prospeo_fill_on=body.prospeo_fill_on, alerts={alerts.ON_KEY: body.provider_alerts_on, alerts.MOLTSETS_LOW_KEY: body.moltsets_low_at, alerts.EXA_LOW_KEY: body.exa_low_at, alerts.RUNS_KEY: body.no_success_runs})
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
            func.sum(case((_c.outcome == "found", 1), else_=0)).label("found"), func.sum(case((_c.outcome.in_(("none", "mismatch", "kept")), 1), else_=0)).label("none"),
            func.sum(case((_c.outcome.in_(("error", "out_of_credits")), 1), else_=0)).label("errors"), func.coalesce(func.sum(_c.credits), 0).label("credits"),
        ).where(_c.at >= since).group_by(day, _c.provider, _c.field).order_by(day.desc(), _c.provider, _c.field)
    )).all()  # fmt: skip
    out = [SpendRow(day=r.day, provider=r.provider, field=r.field, calls=r.calls, found=int(r.found or 0), none=int(r.none or 0), errors=int(r.errors or 0), credits=int(r.credits or 0)) for r in rows]
    totals: dict[str, int] = {}
    for row in out:
        totals[row.provider] = totals.get(row.provider, 0) + row.credits
    return ProviderSpend(days=days, rows=out, totals=totals)


class CrustdataBalance(BaseModel):
    connected: bool = Field(description="A Crustdata API key is saved (Settings > Integrations).")
    credits_left: float | None = Field(description="What Crustdata says the account has left (a free call), None when it couldn't be read.")
    message: str | None = Field(description="Why the balance couldn't be read, in plain words. Never the key or Crustdata's own text.")
    used_24h: int = Field(description="Credits the CRM logged against Crustdata in the last 24 hours.")


@router.get("/crustdata-balance", response_model=CrustdataBalance)
async def get_crustdata_balance(session: DbSession, actor: CurrentActor) -> CrustdataBalance:
    """The Crustdata credits left, read live with the saved key (free), beside what the CRM logged. Admins only."""
    from gtm.integrations.crustdata import CrustdataClient, CrustdataError
    from gtm.modules.enrichment import crustdata_fill

    _admin(actor)
    used = await spend.credits_last_24_hours(session, utc_now_naive(), "crustdata")
    key = await crustdata_fill.saved_key(session)
    if key is None:
        return CrustdataBalance(connected=False, credits_left=None, message="No Crustdata API key is saved yet (Settings, Integrations).", used_24h=used)
    try:
        account = (await CrustdataClient(key).balance()).data.get("account")
    except CrustdataError as error:
        return CrustdataBalance(connected=True, credits_left=None, message=str(error), used_24h=used)
    left = account.get("credits") if isinstance(account, dict) else None
    ok = isinstance(left, int | float) and not isinstance(left, bool)
    return CrustdataBalance(connected=True, credits_left=float(left) if ok else None, message=None if ok else "Crustdata didn't say how many credits are left.", used_24h=used)


class ProspeoBalance(BaseModel):
    connected: bool = Field(description="A Prospeo API key is saved (Settings > Integrations).")
    credits_left: int | None = Field(description="What Prospeo says the account has left (a free call), None when it couldn't be read.")
    plan: str | None = Field(description="The Prospeo plan, as Prospeo names it.")
    message: str | None = Field(description="Why the balance couldn't be read, in plain words. Never the key or Prospeo's own text.")
    used_24h: int = Field(description="Credits the CRM logged against Prospeo in the last 24 hours.")


@router.get("/prospeo-balance", response_model=ProspeoBalance)
async def get_prospeo_balance(session: DbSession, actor: CurrentActor) -> ProspeoBalance:
    """The Prospeo credits left, read live with the saved key (free), beside what the CRM logged. Admins only."""
    from gtm.integrations.prospeo import ProspeoClient, ProspeoError
    from gtm.modules.enrichment import prospeo_fill

    _admin(actor)
    used = await spend.credits_last_24_hours(session, utc_now_naive(), "prospeo")
    key = await prospeo_fill.saved_key(session)
    if not key:
        return ProspeoBalance(connected=False, credits_left=None, plan=None, message="No Prospeo API key is saved yet (Settings, Integrations).", used_24h=used)
    try:
        account = ((await ProspeoClient(key).account()).data or {}).get("response") or {}
    except ProspeoError as error:
        return ProspeoBalance(connected=True, credits_left=None, plan=None, message=str(error), used_24h=used)
    left = account.get("remaining_credits")
    ok = isinstance(left, int) and not isinstance(left, bool)
    plan = str(account.get("current_plan") or "")[:40] or None
    return ProspeoBalance(connected=True, credits_left=left if ok else None, plan=plan, message=None if ok else "Prospeo didn't say how many credits are left.", used_24h=used)

