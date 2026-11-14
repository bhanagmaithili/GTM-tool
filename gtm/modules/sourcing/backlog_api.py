"""Account Backlog: approved accounts, the ones that need an owner on priority, and assigning them to AEs."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.sourcing import backlog
from gtm.modules.sourcing.move_schemas import AssignPreview, MovePreview
from gtm.modules.sourcing.review_api import allowed_sections, result_of
from gtm.modules.sourcing.schemas import AssignAccounts, AssignSdr, BacklogOverview, BacklogPage, BacklogSort, BacklogView, DismissAccounts, ReviewResult, SnoozeAccounts, SourcingBadges
from gtm.modules.sourcing.vocabulary import Section
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.pagination import Paging
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/sourcing", tags=["sourcing"])


def _require(actor: CurrentActor, section: str) -> None:
    if section not in allowed_sections(actor):
        raise Forbidden("This sourcing section isn't part of your role.")


@router.get("/badges", response_model=SourcingBadges)
async def get_sourcing_badges(session: DbSession, actor: CurrentActor) -> SourcingBadges:
    """The sidebar's counts. A section this person can't see counts nothing."""
    allowed = allowed_sections(actor)
    today = utc_now_naive().date()
    return SourcingBadges(
        sales=await backlog.action_item_count(session, "sales", today) if "sales" in allowed else 0,
        partner=await backlog.action_item_count(session, "partner", today) if "partner" in allowed else 0,
    )


@router.get("/backlog", response_model=BacklogPage)
async def list_sourcing_backlog(
    section: Section, session: DbSession, actor: CurrentActor, paging: Paging, view: BacklogView = "unassigned", sort: BacklogSort = "rank", q: str | None = None,
) -> BacklogPage:  # fmt: skip
    _require(actor, section)
    items, total = await backlog.list_backlog(session, section, view, sort, q, paging.limit, paging.offset, utc_now_naive().date())
    return BacklogPage(items=items, total=total, limit=paging.limit, offset=paging.offset)


@router.get("/backlog/overview", response_model=BacklogOverview)
async def get_sourcing_backlog_overview(section: Section, session: DbSession, actor: CurrentActor) -> BacklogOverview:
    """Counts, the action items card, the floor and the quarterly assignment window."""
    _require(actor, section)
    return await backlog.overview(session, section, utc_now_naive().date())


@router.post("/backlog/assign", response_model=ReviewResult)
async def assign_sourced_accounts(body: AssignAccounts, session: DbSession, actor: CurrentActor) -> ReviewResult:
    """Give these to an AE now. The account's owner is written and the AE told within a minute. With prospects still waiting for review it answers 409 unless assign_anyway."""
    return result_of(await backlog.assign(
        session, actor, allowed_sections(actor), body.ids, body.ae_id, utc_now_naive(), anyway=body.assign_anyway, confirm_move=body.confirm_move, move_motion=body.move_motion,
    ))  # fmt: skip


@router.post("/backlog/move-preview", response_model=list[MovePreview])
async def preview_backlog_moves(body: AssignPreview, session: DbSession, actor: CurrentActor) -> list[MovePreview]:
    """What picking this AE would move to the other side (Sales or Partnerships): the account, its people, open campaigns and drafts that stop, and open deals that stay. Empty when nothing moves."""
    return await backlog.move_previews(session, allowed_sections(actor), body.ids, body.ae_id)


@router.post("/backlog/assign-sdr", response_model=ReviewResult)
async def assign_sourced_accounts_sdr(body: AssignSdr, session: DbSession, actor: CurrentActor) -> ReviewResult:
    """Give these an SDR, before or after their AE. The account's SDR is written, with its prospects, and the SDR told within a minute of there being an account."""
    return result_of(await backlog.assign_sdr(session, allowed_sections(actor), body.ids, body.sdr_id, utc_now_naive()))


@router.post("/backlog/snooze", response_model=ReviewResult)
async def snooze_sourced_accounts(body: SnoozeAccounts, session: DbSession, actor: CurrentActor) -> ReviewResult:
    now = utc_now_naive()
    return result_of(await backlog.snooze(session, allowed_sections(actor), body.ids, body.until, now.date(), now))


@router.post("/backlog/dismiss", response_model=ReviewResult)
async def dismiss_sourced_accounts(body: DismissAccounts, session: DbSession, actor: CurrentActor) -> ReviewResult:
    return result_of(await backlog.dismiss(session, allowed_sections(actor), body.ids, body.reason, utc_now_naive()))
