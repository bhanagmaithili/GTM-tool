"""Motion A gap list (/marketing/gaps): Search Console Queries and Pages uploads, the gaps they hold, and Make brief."""
from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Query, UploadFile

from gtm.modules.marketing_briefs.schemas import MarketingBrief
from gtm.modules.marketing_gaps import service
from gtm.modules.marketing_gaps.schemas import MarketingGapBriefWrite, MarketingGapList, MarketingSearchUpload
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing/gaps", tags=["marketing-gaps"])


@router.post("/upload", response_model=MarketingSearchUpload, status_code=201)
async def upload_search_console_rows(
    session: DbSession,
    actor: CurrentActor,
    file: UploadFile = File(...),
    as_of: Annotated[date | None, Form(description="The last day the 28-day export covers; today when left out.")] = None,
    preview: Annotated[bool, Form(description="Check the file and count its gaps, store nothing.")] = False,
) -> MarketingSearchUpload:
    """A Search Console Queries or Pages CSV (28 days). The newest upload of each kind is the one the list reads."""
    data = await file.read(service.MAX_BYTES + 1)
    return await service.upload(session, actor, data=data, file_name=file.filename or "upload.csv", as_of=as_of, preview=preview)


@router.get("", response_model=MarketingGapList)
async def list_marketing_gaps(
    session: DbSession,
    actor: CurrentActor,
    kind: Annotated[Literal["query", "page"] | None, Query()] = None,
    channel: Annotated[Literal["SEO", "AEO"] | None, Query()] = None,
    reason: Annotated[Literal["position_8_30", "low_ctr_top_10"] | None, Query()] = None,
) -> MarketingGapList:
    return await service.listing(session, actor, kind, channel, reason)


@router.post("/brief", response_model=MarketingBrief, status_code=201)
async def make_marketing_gap_brief(body: MarketingGapBriefWrite, session: DbSession, actor: CurrentActor) -> MarketingBrief:
    """Make a brief (owner Vinay, program Motion A, due in 14 days) from a gap row. A second ask for the same row is refused."""
    return await service.make_brief(session, actor, body)
