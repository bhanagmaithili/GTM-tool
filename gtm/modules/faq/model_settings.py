"""Settings -> FAQs: the switch for reading call transcripts with a model, and its daily spend cap. Admin only; the switch is OFF by default and turning it on is spend."""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from gtm.modules.faq import model_extract
from gtm.platform import ai
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/faqs/model-settings", tags=["faqs"])


class FaqModelSettings(BaseModel):
    on: bool = Field(description="Read client meeting transcripts with a model for FAQ suggestions. Off by default; on is paid.")
    daily_cap_usd: float
    spent_today_usd: float
    calls_today: int
    configured: bool = Field(description="False when the CRM has no Claude key, so the rules run even with the switch on.")


class FaqModelSettingsChange(BaseModel):
    on: bool | None = None
    daily_cap_usd: float | None = Field(None, ge=0, le=20)


async def _view(session: DbSession) -> FaqModelSettings:
    spent, calls = await model_extract.spent_today(session)
    return FaqModelSettings(on=await model_extract.switch_on(session), daily_cap_usd=await model_extract.daily_cap(session), spent_today_usd=float(spent.quantize(Decimal("0.0001"))), calls_today=calls, configured=ai.claude_client() is not None)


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
    await model_extract.set_settings(session, body.on, body.daily_cap_usd)
    await session.commit()
    return await _view(session)
