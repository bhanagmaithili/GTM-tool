from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, text

from gtm.modules.accounts import service
from gtm.modules.accounts.engagement import account_engagement
from gtm.modules.accounts.intent import account_signals
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.repo import AccountFilters
from gtm.modules.accounts.schemas import (
    AccountDetail,
    AccountEngagement,
    AccountSignals,
    AccountListItem,
    AccountOptions,
    AccountPatch,
    AccountSort,
    AccountSummary,
    Option,
)
from gtm.modules.accounts.vocabulary import (
    DISPOSITION_LABELS,
    JOURNEY_STAGES,
    LANE_LABELS,
    QUIET_AFTER,
    STATUS_LABELS,
    TIER_LABELS,
    UNASSIGNED,
)
from gtm.platform.schemas import HistoryEntry
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.pagination import Page, Paging

router = APIRouter(prefix="/accounts", tags=["accounts"])


def _people(values: list[str], label: str) -> tuple[str, ...]:
    for value in values:
        if value != UNASSIGNED:
            try:
                uuid.UUID(value)
            except ValueError:
                raise Unprocessable(f"{label} must be a user id or {UNASSIGNED}.") from None
    return tuple(values)


def account_filters(
    actor: CurrentActor,
    q: str | None = None,
    mine: bool = False,
    ae: Annotated[list[str], Query()] = [],
    sdr: Annotated[list[str], Query()] = [],
    status: Annotated[list[str], Query()] = [],
    tier: Annotated[list[str], Query()] = [],
    disposition: Annotated[list[str], Query()] = [],
    lane: Annotated[list[str], Query()] = [],
    event: Annotated[list[str], Query()] = [],
    origin: Literal["marketing", "all"] | None = None,
    batch_id: uuid.UUID | None = None,
    enriched: bool | None = None,
    intent: Annotated[list[Literal["hot", "warm", "cold", "__empty__"]], Query()] = [],
    journey: Annotated[list[str], Query()] = [],
    touched: Literal["never", "quiet", "recent"] | None = None,
) -> AccountFilters:
    return AccountFilters(
        q=q,
        mine_for=actor.user_id if mine else None,
        ae_ids=_people(ae, "ae"),
        sdr_ids=_people(sdr, "sdr"),
        statuses=tuple(status),
        tiers=tuple(tier),
        dispositions=tuple(disposition),
        lanes=tuple(lane),
        events=tuple(event),
        origin=origin,
        batch_id=batch_id,
        enriched=enriched,
        intent=tuple(intent),
        journey=tuple(journey),
        touched=touched,
    )


Filters = Annotated[AccountFilters, Depends(account_filters)]


async def editable_account(account_id: uuid.UUID, actor: CurrentActor, session: DbSession) -> Actor:
    await service.ensure_can_edit(session, actor, account_id)
    return actor


@router.get("", response_model=Page[AccountListItem])
async def list_accounts(session: DbSession, filters: Filters, paging: Paging, sort: AccountSort = "recent"):
    return await service.list_accounts(session, filters, sort, paging)


@router.get("/summary", response_model=AccountSummary)
async def get_account_summary(session: DbSession, filters: Filters) -> AccountSummary:
    return await service.summarize(session, filters)


@router.get("/options", response_model=AccountOptions)
async def get_account_options(session: DbSession, _actor: CurrentActor) -> AccountOptions:
    configured = await session.scalar(text("SELECT event_options FROM workspace_settings WHERE id = 1"))
    events = {str(e.get("name") if isinstance(e, dict) else e) for e in configured or [] if e}
    used = await session.scalars(select(func.unnest(AccountRecord.events)).distinct())
    events.update(e for e in used if e)
    return AccountOptions(
        statuses=[Option(value=v, label=label) for v, label in STATUS_LABELS.items()],
        tiers=[Option(value=v, label=label) for v, label in TIER_LABELS.items()],
        dispositions=[Option(value=v, label=label) for v, label in DISPOSITION_LABELS.items()],
        lanes=[Option(value=v, label=label) for v, label in LANE_LABELS.items()],
        events=sorted(events, key=str.lower),
        journey_stages=list(JOURNEY_STAGES),
        quiet_after_days=QUIET_AFTER.days,
    )


@router.get("/{account_id}", response_model=AccountDetail)
async def get_account(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> AccountDetail:
    return await service.get_account(session, account_id)


@router.patch("/{account_id}", response_model=AccountDetail)
async def update_account(
    account_id: uuid.UUID,
    patch: AccountPatch,
    session: DbSession,
    actor: Annotated[Actor, Depends(editable_account)],
) -> AccountDetail:
    return await service.update_account(session, actor, account_id, patch)


@router.get("/{account_id}/history", response_model=list[HistoryEntry])
async def get_account_history(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor):
    return await service.get_history(session, account_id)


@router.get("/{account_id}/engagement", response_model=AccountEngagement)
async def get_account_engagement(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> AccountEngagement:
    """The buying committee, who on the team knows the account, and how recently it was worked."""
    return await account_engagement(session, account_id)


@router.get("/{account_id}/signals", response_model=AccountSignals)
async def get_account_signals(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> AccountSignals:
    """Recotap intent, news, the research's buying signals and warm intros."""
    return await account_signals(session, account_id)
