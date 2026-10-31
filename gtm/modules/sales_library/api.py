"""Settings → Sales Library and Settings → Beacon facts."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.sales_library import service
from gtm.modules.sales_library.service import FactsChange, FactsPage, LibraryChange, LibraryPage
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["sales-library"])


@router.get("/sales-library", response_model=LibraryPage)
async def get_sales_library(session: DbSession, actor: CurrentActor) -> LibraryPage:
    return await service.page(session, actor)


@router.put("/sales-library", response_model=LibraryPage)
async def change_sales_library(body: LibraryChange, session: DbSession, actor: CurrentActor) -> LibraryPage:
    return await service.change(session, actor, body, utc_now_naive())


@router.post("/sales-library/sync", response_model=LibraryPage)
async def sync_sales_library(session: DbSession, actor: CurrentActor) -> LibraryPage:
    """Sync now: the worker reads the sheet within a minute, with your Google access."""
    return await service.request_sync(session, actor, utc_now_naive())


@router.get("/beacon-facts", response_model=FactsPage)
async def get_beacon_facts(session: DbSession, actor: CurrentActor) -> FactsPage:
    return await service.facts_page(session, actor)


@router.put("/beacon-facts", response_model=FactsPage)
async def save_beacon_facts(body: FactsChange, session: DbSession, actor: CurrentActor) -> FactsPage:
    return await service.save_facts(session, actor, body, utc_now_naive())
