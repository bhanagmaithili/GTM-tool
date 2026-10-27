"""The account's opportunity details: deal facts and MEDDPICC notes AEs keep on the account itself.

These are the classic Opportunity Details panel's columns on ``companies``.
Each deal also has its own MEDDPICC (gtm/modules/deals); this is the
account-level record AEs filled before deals carried it, kept editable.
Values travel as text both ways and are parsed here by kind.
"""
from __future__ import annotations

import re
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer_group

from gtm.modules.accounts.models import OPPORTUNITY, AccountRecord
from gtm.modules.accounts.service import mark_provenance
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

Kind = Literal["text", "long", "money", "number", "percent", "date", "url"]
Group = Literal["opportunity", "meddpicc"]

# (column, label, kind, group), in the order the panel shows them: MEDDPICC as the acronym reads.
FIELDS: tuple[tuple[str, str, Kind, Group], ...] = (
    ("opp_name", "Opportunity name", "text", "opportunity"),
    ("opp_stage", "Stage", "text", "opportunity"),
    ("opp_current_deal_status", "Current deal status", "long", "opportunity"),
    ("opp_amount", "Amount ($)", "money", "opportunity"),
    ("opp_arr", "ARR ($)", "money", "opportunity"),
    ("opp_multiyear_license_fee", "Multi-year licence fee ($)", "money", "opportunity"),
    ("opp_service_fee", "Service fee ($)", "money", "opportunity"),
    ("opp_close_date", "Close date", "date", "opportunity"),
    ("opp_forecast_category", "Forecast category", "text", "opportunity"),
    ("opp_probability", "Probability (%)", "percent", "opportunity"),
    ("opp_owner", "Opportunity owner", "text", "opportunity"),
    ("opp_solution_engineer", "Solution engineer", "text", "opportunity"),
    ("opp_type", "Type", "text", "opportunity"),
    ("opp_sales_category", "Sales category", "text", "opportunity"),
    ("opp_geolocation", "Geolocation", "text", "opportunity"),
    ("opp_poc_start_date", "POC start date", "date", "opportunity"),
    ("opp_poc_status", "POC status", "text", "opportunity"),
    ("opp_aop_doc_link", "AOP doc link", "url", "opportunity"),
    ("opp_msp_doc_link", "MSP doc link", "url", "opportunity"),
    ("medd_metrics", "Metrics", "long", "meddpicc"),
    ("medd_economic_buyer", "Economic buyer", "text", "meddpicc"),
    ("medd_eb_top_2_priorities", "Economic buyer's top 2 priorities", "long", "meddpicc"),
    ("medd_decision_criteria", "Decision criteria", "long", "meddpicc"),
    ("medd_decision_process", "Decision process", "long", "meddpicc"),
    ("medd_paper_process", "Paper process", "long", "meddpicc"),
    ("medd_business_initiatives", "Business initiatives", "long", "meddpicc"),
    ("medd_business_pains", "Business pains", "long", "meddpicc"),
    ("medd_size_business_pain", "Size of business pain ($)", "number", "meddpicc"),
    ("medd_who_impacted_business", "Who is impacted (business)", "long", "meddpicc"),
    ("medd_technical_pains", "Technical pains", "long", "meddpicc"),
    ("medd_size_technical_pain", "Size of technical pain ($)", "number", "meddpicc"),
    ("medd_who_impacted_technical", "Who is impacted (technical)", "long", "meddpicc"),
    ("medd_champion", "Champion", "text", "meddpicc"),
    ("medd_champion_win", "Champion's win", "long", "meddpicc"),
    ("medd_competition", "Competition", "long", "meddpicc"),
)
LABELS = {key: label for key, label, _, _ in FIELDS}
_KINDS: dict[str, Kind] = {key: kind for key, _, kind, _ in FIELDS}
_SCALE = {"k": Decimal(1_000), "m": Decimal(1_000_000), "b": Decimal(1_000_000_000)}
_MAX_TEXT = 10_000


class OpportunityField(BaseModel):
    key: str
    label: str
    kind: Kind
    group: Group
    value: str | None = Field(description="Numbers as plain digits, dates as YYYY-MM-DD.")


class AccountOpportunity(BaseModel):
    fields: list[OpportunityField]
    version: int


class OpportunityPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(description="The account version the edit was based on; a mismatch answers 409.")
    values: dict[str, str | None] = Field(description="Field key to its new value as text; empty or null clears it.")


def _number(text: str, label: str) -> Decimal:
    """Plain or shorthand amounts: "1,200,000", "$1.2m", "250k", "35%"."""
    cleaned = re.sub(r"[\s,$%]", "", text).lower()
    scale = _SCALE.get(cleaned[-1:], Decimal(1))
    if cleaned[-1:] in _SCALE:
        cleaned = cleaned[:-1]
    try:
        value = Decimal(cleaned) * scale
    except InvalidOperation:
        raise Unprocessable(f"{label} must be a number.") from None
    if not value.is_finite() or value < 0:
        raise Unprocessable(f"{label} must be a number, 0 or more.")
    return value


def _parse(key: str, raw: str | None) -> Any:
    text = (raw or "").strip()
    if not text:
        return None
    kind, label = _KINDS[key], LABELS[key]
    if kind in ("money", "number", "percent"):
        value = _number(text, label)
        if kind == "percent" and value > 100:
            raise Unprocessable(f"{label} must be between 0 and 100.")
        return value if kind == "money" else float(value)
    if kind == "date":
        try:
            return date.fromisoformat(text)
        except ValueError:
            raise Unprocessable(f"{label} must be a date (YYYY-MM-DD).") from None
    if len(text) > _MAX_TEXT:
        raise Unprocessable(f"{label} is too long.")
    if kind == "url" and " " not in text and not re.match(r"^https?://", text, re.IGNORECASE):
        return f"https://{text}"
    return text


def _show(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value)
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


async def _load(session: AsyncSession, account_id: uuid.UUID, *, lock: bool = False) -> AccountRecord:
    stmt = select(AccountRecord).options(undefer_group(OPPORTUNITY)).where(AccountRecord.id == account_id, AccountRecord.deleted_at.is_(None))
    if lock:
        stmt = stmt.with_for_update()
    account = await session.scalar(stmt.execution_options(populate_existing=True))
    if account is None:
        raise NotFound("This account doesn't exist or was deleted.")
    return account


def _read(account: AccountRecord) -> AccountOpportunity:
    return AccountOpportunity(
        fields=[OpportunityField(key=key, label=label, kind=kind, group=group, value=_show(getattr(account, key))) for key, label, kind, group in FIELDS],
        version=account.version,
    )


async def get_opportunity(session: AsyncSession, account_id: uuid.UUID) -> AccountOpportunity:
    return _read(await _load(session, account_id))


async def update_opportunity(session: AsyncSession, actor: Actor, account_id: uuid.UUID, patch: OpportunityPatch) -> AccountOpportunity:
    account = await _load(session, account_id, lock=True)
    if account.version != patch.version:
        raise Conflict("Someone else changed this account while you were editing. Reload to see their changes.", current_version=account.version)
    unknown = sorted(set(patch.values) - _KINDS.keys())
    if unknown:
        raise Unprocessable(f"Unknown opportunity field: {unknown[0]}.")
    changes = {key: value for key, value in ((key, _parse(key, raw)) for key, raw in patch.values.items()) if getattr(account, key) != value}
    if changes:
        await bind_actor(session, actor.user_id)
        for key, value in changes.items():
            setattr(account, key, value)
        mark_provenance(account, list(changes), "manual", actor.user_id)
        account.updated_at = utc_now_naive()
        await session.commit()
    return _read(await _load(session, account_id))
