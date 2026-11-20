"""Which model reads FAQ call transcripts (a setting, no deploy), and what each model cost, from the ``ai_calls`` log, so Haiku and Sonnet can be compared.

The setting ``faq_model_name`` lives in ``settings.event_sweeps`` beside the switch and the cap: ``{"value": "claude-sonnet-5-5"}``. Only the models in ``ALLOWED`` can be chosen. Prices come from the CRM's own table (``gtm.platform.ai.PRICES``): Haiku 5.5 0.10 / 0.50 USD and Sonnet 5.5 2.00 / 10.00 USD per million input / output tokens (the repo's figures, not checked against a bill).
"""
from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform import ai
from gtm.platform.config import get_settings
from gtm.platform.errors import Unprocessable

FEATURE = "faq.meeting_extract"
MODEL_KEY = "faq_model_name"
ALLOWED: dict[str, str] = {"claude-haiku-5-5": "Haiku 5.5", "claude-sonnet-5-5": "Sonnet 5.5"}  # model id -> the name people see
DEFAULT_MODEL = "claude-haiku-5-5"
RECENT_DAYS = 7


def default_model() -> str:
    """The model used when nothing is chosen: ``FAQ_EXTRACT_MODEL`` if it is an allowed one, else Haiku 5.5."""
    return get_settings().faq_extract_model if get_settings().faq_extract_model in ALLOWED else DEFAULT_MODEL


def label(model: str) -> str:
    return ALLOWED.get(model, model)


def resolve(choice: str) -> str:
    """The model id for a chosen id or name ("claude-sonnet-5-5" or "Sonnet 5.5"); anything else is a clear 422."""
    wanted = (choice or "").strip().lower()
    for model, name in ALLOWED.items():
        if wanted in (model, name.lower()):
            return model
    raise Unprocessable(f"Choose one of: {', '.join(ALLOWED.values())}. \"{(choice or '')[:40]}\" is not allowed.")


def from_settings(stored: dict | None) -> str:
    """The chosen model from the settings map, or the default when it is unset or not an allowed model."""
    value = ((stored or {}).get(MODEL_KEY) or {}).get("value")
    return value if isinstance(value, str) and value in ALLOWED else default_model()


class ModelUsage(BaseModel):
    model: str
    label: str
    calls: int
    failed: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    avg_cost_usd: float


async def totals(session: AsyncSession, days: int) -> list[ModelUsage]:
    """Per model, over the last ``days`` calendar days counting today (days=1 is today): calls that answered, calls that failed (timeout, API error), tokens, cost and the average cost of an answered call."""
    since = func.date_trunc("day", func.now()) - func.make_interval(0, 0, 0, days - 1)
    ok = ai.AiCall.outcome == "ok"
    rows = (await session.execute(select(
        ai.AiCall.model, func.count().filter(ok), func.count().filter(~ok), func.coalesce(func.sum(case((ok, ai.AiCall.input_tokens), else_=0)), 0),
        func.coalesce(func.sum(case((ok, ai.AiCall.output_tokens), else_=0)), 0), func.coalesce(func.sum(ai.AiCall.cost_usd), 0),
    ).where(ai.AiCall.feature == FEATURE, ai.AiCall.created_at >= since).group_by(ai.AiCall.model).order_by(ai.AiCall.model))).all()  # fmt: skip
    return [ModelUsage(model=m, label=label(m), calls=int(n), failed=int(bad), input_tokens=int(i), output_tokens=int(o), cost_usd=float(Decimal(c).quantize(Decimal("0.00001"))),
                       avg_cost_usd=float((Decimal(c) / int(n)).quantize(Decimal("0.00001"))) if n else 0.0) for m, n, bad, i, o, c in rows]  # fmt: skip
