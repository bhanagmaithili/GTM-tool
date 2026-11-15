"""Settings → Sales Library and Settings → Beacon facts."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.sales_library import my_templates, service
from gtm.modules.sales_library.service import FactsChange, FactsPage, LibraryChange, LibraryPage, PartnerFolderChange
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


@router.put("/sales-library/partner-folder", response_model=LibraryPage)
async def change_partner_folder(body: PartnerFolderChange, session: DbSession, actor: CurrentActor) -> LibraryPage:
    """Set the Partnerships Data room folder, or clear it (blank) to turn that sync off. Starts blank."""
    return await service.change_partner_folder(session, actor, body, utc_now_naive())


@router.post("/sales-library/partner-folder/sync", response_model=LibraryPage)
async def sync_partner_folder(session: DbSession, actor: CurrentActor) -> LibraryPage:
    """Sync now for the Partnerships folder: the worker reads it within a minute, with your Google access."""
    return await service.request_partner_folder_sync(session, actor, utc_now_naive())


@router.get("/sales-library/my-templates", response_model=my_templates.TemplatesPage)
async def get_my_templates(session: DbSession, actor: CurrentActor) -> my_templates.TemplatesPage:
    """Your own wording for each kind of deal-cycle email and campaign reply, beside the team's default."""
    return await my_templates.page(session, actor)


@router.put("/sales-library/my-templates/{kind}", response_model=my_templates.TemplatesPage)
async def save_my_template(kind: str, body: my_templates.TemplateChange, session: DbSession, actor: CurrentActor) -> my_templates.TemplatesPage:
    """Save your wording for one kind, and whether the writer follows it (Personalized) or the default."""
    return await my_templates.save(session, actor, kind, body, utc_now_naive())


@router.get("/beacon-facts", response_model=FactsPage)
async def get_beacon_facts(session: DbSession, actor: CurrentActor) -> FactsPage:
    return await service.facts_page(session, actor)


@router.put("/beacon-facts", response_model=FactsPage)
async def save_beacon_facts(body: FactsChange, session: DbSession, actor: CurrentActor) -> FactsPage:
    return await service.save_facts(session, actor, body, utc_now_naive())
