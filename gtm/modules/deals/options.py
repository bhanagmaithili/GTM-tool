"""Everything the pipeline's filters and forms choose from."""
from __future__ import annotations

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals.filters import marketing_parts
from gtm.modules.deals.models import DealRecord
from gtm.modules.deals.schemas import DealOptions, StageOption
from gtm.modules.deals.stages import load as load_settings
from gtm.modules.deals.vocabulary import ENTITY
from gtm.platform import picklists

_LISTS = {
    "stage_rules": "stage_rules", "priorities": "priority", "healths": "health", "geographies": "geography",
    "sources": "source", "marketing_sources": "marketing_source", "close_reasons": "close_reason",
    "use_cases": "use_case", "meeting_with": "meeting_booked_with", "meeting_from": "meeting_booked_from",
    "meddpicc_levels": "meddpicc_level", "meddpicc_dimensions": "meddpicc_dimension",
    "email_templates": "email_template", "zippy_documents": "zippy_document",
}  # fmt: skip


async def get_options(session: AsyncSession) -> DealOptions:
    settings = await load_settings(session)
    live = (DealRecord.pipeline_type == "deal", DealRecord.deleted_at.is_(None))
    tag = func.jsonb_array_elements_text(DealRecord.tags).table_valued("value").alias("tag")
    tags = await session.scalars(
        select(tag.c.value).select_from(DealRecord).join(tag, text("true")).where(*live).distinct().order_by(tag.c.value)
    )
    sources = await session.scalars(select(DealRecord.marketing_source).where(*live, DealRecord.marketing_source.like("events:%")).distinct())
    configured = await session.scalar(text("SELECT event_options FROM workspace_settings WHERE id = 1"))
    events = [str(event) for event in configured or [] if str(event).strip()]
    for value in sources:
        name = marketing_parts(value)[1].strip()
        if name and name.lower() not in {event.lower() for event in events}:
            events.append(name)
    lists = {field: await picklists.options(session, ENTITY, name) for field, name in _LISTS.items()}
    # One rules list serves both pipelines; each workspace gets only its own stages' rules (spec 46.5).
    lists["stage_rules"] = [rule for rule in lists["stage_rules"] if rule.value in {stage.id for stage in settings.stages}]
    return DealOptions(
        stages=[
            StageOption(
                id=stage.id, label=stage.label, color=stage.color, group=stage.group,
                probability=settings.probabilities.get(stage.id), stall_days=settings.stall_threshold(stage.id),
            )  # fmt: skip
            for stage in settings.stages
        ],
        funnel=settings.funnel,
        visible_cards=settings.visible_cards,
        tags=[value for value in tags if value and value.strip()],
        events=events,
        **lists,
    )
