"""Settings -> FAQs: the switch for reading call transcripts with a model, which model (Haiku 5.5 or Sonnet 5.5), its daily spend cap and what each model cost. Admin only; the switch is OFF by default and turning it on is spend."""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from gtm.modules.faq import model_extract, model_usage
from gtm.platform import ai
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/faqs/model-settings", tags=["faqs"])


class FaqModelSettings(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    on: bool = Field(description="Read client meeting transcripts with a model for FAQ suggestions. Off by default; on is paid.")
    daily_cap_usd: float
    spent_today_usd: float
    calls_today: int
    configured: bool = Field(description="False when the CRM has no Claude key, so the rules run even with the switch on.")
    model_name: str = Field(description="The model id that reads transcripts: claude-haiku-5-5 (default) or claude-sonnet-5-5.")
    model_label: str
    allowed_models: dict[str, str] = Field(description="The models that can be chosen: id to the name shown (Haiku 5.5, Sonnet 5.5).")
    today: list[model_usage.ModelUsage] = Field(description="Per model, today: calls, tokens, cost and average cost per call, from the AI call log (feature faq.meeting_extract). Read-only, for comparing models.")
    recent: list[model_usage.ModelUsage] = Field(description="The same per model over the last recent_days days, today included.")
    recent_days: int = model_usage.RECENT_DAYS


class FaqModelSettingsChange(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    on: bool | None = None
    daily_cap_usd: float | None = Field(None, ge=0, le=20)
    model_name: str | None = Field(None, description="Haiku 5.5 or Sonnet 5.5 (the id, claude-haiku-5-5 or claude-sonnet-5-5, or the name). Anything else is refused. Takes effect at the next run, no deploy.")


async def _view(session: DbSession) -> FaqModelSettings:
    spent, calls = await model_extract.spent_today(session)
    return FaqModelSettings(on=await model_extract.switch_on(session), daily_cap_usd=await model_extract.daily_cap(session), spent_today_usd=float(spent.quantize(Decimal("0.0001"))), calls_today=calls, configured=ai.claude_client() is not None,
                            model_name=(name := await model_extract.model_name(session)), model_label=model_usage.label(name), allowed_models=model_usage.ALLOWED,
                            today=await model_usage.totals(session, 1), recent=await model_usage.totals(session, model_usage.RECENT_DAYS))


def _admin(actor: CurrentActor) -> None:
    if not actor.is_admin:
        raise Forbidden("Only an admin can change this.")


@router.get("", response_model=FaqModelSettings)
async def get_faq_model_settings(session: DbSession, actor: CurrentActor) -> FaqModelSettings:
    _admin(actor)
    return await _view(session)


@router.put("", response_model=FaqModelSettings)
async def put_faq_model_settings(body: FaqModelSettingsChange, session: DbSession, actor: CurrentActor) -> FaqModelSettings:
    _admin(actor)
    if body.model_name is not None:
        model_usage.resolve(body.model_name)  # refused (422) before anything is changed
    await model_extract.set_settings(session, body.on, body.daily_cap_usd, body.model_name)
    await session.commit()
    return await _view(session)
