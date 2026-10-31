"""Settings → Prompts as versions: every edit is a new one, with who and why, and how each did (spec 33.9).

The campaign prompts keep working off ``prompt_settings``, so the active version of one of those is copied there. Nothing is lost either way.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import Boolean, DateTime, Integer, String, Text, column, func, select, table, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.integrations.google_workspace import GoogleError, Workspace, file_id_of
from gtm.modules.prompts.deal_catalog import DEAL_PROMPTS, flowchart_for
from gtm.modules.prompts.models import PromptRecord
from gtm.modules.prompts.vocabulary import MAX_INSTRUCTIONS, PROMPTS, VOICE
from gtm.modules.sales_library.models import LibrarySettingsRecord
from gtm.platform.auth import Actor
from gtm.platform.db import Base
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

EDITOR_CAPABILITIES = ("manage_sequences", "review_sales_sourcing")
MAX_TEXT = 12_000


class PromptVersionRecord(Base):
    __tablename__ = "prompt_versions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    samples: Mapped[list[str]] = mapped_column(JSONB, default=list)
    example_output: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8), default="active")
    change_note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


_v = PromptVersionRecord
_deal_drafts = table(
    "deal_cycle_drafts", column("prompt_key", String), column("prompt_version", Integer), column("status", String), column("sent_at", DateTime),
    column("replied_at", DateTime), column("positive_reply", Boolean), column("meeting_booked_at", DateTime),
)  # fmt: skip
_campaign_drafts = table("outreach_draft", column("prompt_key", String), column("prompt_version", Integer), column("status", String))


@dataclass(frozen=True)
class Info:
    title: str
    purpose: str
    step: str
    channel: str
    sender: str
    text: str
    example: str


_CAMPAIGN = {"voice": ("All", "Rep"), "email_new": ("email", "Rep's outreach inbox"), "email_reply": ("email", "Rep's outreach inbox"), "linkedin_connect": ("linkedin", "Rep"), "linkedin_message": ("linkedin", "Rep"), "signal_touch": ("email", "Rep's outreach inbox")}


def info_of(key: str) -> Info | None:
    deal = DEAL_PROMPTS.get(key)
    if deal is not None:
        return Info(deal.title, deal.purpose, deal.step, deal.channel, deal.sender, deal.text, deal.example)
    campaign = PROMPTS.get(key)
    if campaign is None:
        return None
    channel, sender = _CAMPAIGN.get(key, ("email", "Rep"))
    return Info(campaign.label, campaign.description, "Campaign drafts", channel, sender, campaign.default, "")


def all_keys() -> list[str]:
    return [*PROMPTS, *DEAL_PROMPTS]


@dataclass(frozen=True)
class Active:
    version: int
    text: str


async def ensure_seeded(session: AsyncSession) -> None:
    """Version 1 of anything without one: what someone already wrote for it, else how it starts."""
    known = set((await session.scalars(select(_v.key).distinct())).all())
    missing = [key for key in all_keys() if key not in known]
    if not missing:
        return
    written = {row.key: row for row in (await session.scalars(select(PromptRecord))).all()}
    for key in missing:
        info = info_of(key)
        row = written.get(key)
        session.add(_v(key=key, version=1, text=row.instructions if row is not None else info.text, samples=list(row.samples or []) if row is not None else [], example_output=info.example or None, status="active", change_note="How it started", created_by_id=row.updated_by_id if row is not None else None))
    await session.flush()


async def active_map(session: AsyncSession, keys: list[str] | None = None) -> dict[str, Active]:
    await ensure_seeded(session)
    query = select(_v).where(_v.status == "active")
    if keys is not None:
        query = query.where(_v.key.in_(keys))
    return {row.key: Active(row.version, _with_samples(row.text, row.samples)) for row in (await session.scalars(query)).all()}


def _with_samples(text: str, samples: list[str] | None) -> str:
    if not samples:
        return text
    examples = "\n\n".join(f"Example {index}:\n{sample}" for index, sample in enumerate(samples, start=1))
    return f"{text}\n\nExamples the team likes. Learn the tone and shape from them, and don't copy them:\n{examples}"


class VersionPerformance(BaseModel):
    sent: int = 0
    replied: int = 0
    positive_replies: int = 0
    meetings_booked: int = 0
    avg_hours_to_reply: float | None = None


class VersionView(BaseModel):
    version: int
    status: str
    text: str
    samples: list[str]
    example_output: str | None
    change_note: str | None
    by: PersonRef | None
    at: UtcDatetime | None
    performance: VersionPerformance


class PromptEntry(BaseModel):
    key: str
    title: str
    purpose: str
    step: str
    flowchart_url: str | None
    flowchart_title: str | None
    channel: str
    sender: str
    group: str
    active_version: int
    versions: list[VersionView]


class PromptLibrary(BaseModel):
    can_edit: bool
    prompts: list[PromptEntry]


class NewVersion(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    samples: list[str] = Field(default_factory=list, max_length=5)
    example_output: str | None = Field(default=None, max_length=MAX_TEXT)
    change_note: str = Field(min_length=3, max_length=2000)
    status: str = Field(default="active", pattern="^(active|draft)$")


def can_edit(actor: Actor) -> bool:
    return any(actor.can(capability) for capability in EDITOR_CAPABILITIES)


def _require(actor: Actor, key: str) -> None:
    if not can_edit(actor):
        raise Forbidden("Only Annie and admins can change prompts.")
    if info_of(key) is None:
        raise NotFound("There's no such prompt.")


async def _performance(session: AsyncSession) -> dict[tuple[str, int], VersionPerformance]:
    d = _deal_drafts.c
    reply_hours = func.avg(func.extract("epoch", d.replied_at - d.sent_at) / 3600.0).filter(d.replied_at.is_not(None), d.sent_at.is_not(None))
    found: dict[tuple[str, int], VersionPerformance] = {}
    rows = await session.execute(
        select(d.prompt_key, d.prompt_version, func.count().filter(d.sent_at.is_not(None)), func.count().filter(d.replied_at.is_not(None)), func.count().filter(d.positive_reply.is_(True)), func.count().filter(d.meeting_booked_at.is_not(None)), reply_hours)
        .where(d.prompt_key.is_not(None), d.prompt_version.is_not(None)).group_by(d.prompt_key, d.prompt_version)
    )  # fmt: skip
    for key, version, sent, replied, positive, booked, hours in rows.all():
        found[(key, version)] = VersionPerformance(sent=sent, replied=replied, positive_replies=positive, meetings_booked=booked, avg_hours_to_reply=round(float(hours), 1) if hours is not None else None)
    c = _campaign_drafts.c
    for key, version, sent in (await session.execute(select(c.prompt_key, c.prompt_version, func.count()).where(c.prompt_key.is_not(None), c.prompt_version.is_not(None), c.status == "sent").group_by(c.prompt_key, c.prompt_version))).all():
        found.setdefault((key, version), VersionPerformance()).sent += sent
    return found


async def library(session: AsyncSession, actor: Actor) -> PromptLibrary:
    await ensure_seeded(session)
    rows = (await session.scalars(select(_v).order_by(_v.key, _v.version.desc()))).all()
    authors = {row.created_by_id for row in rows if row.created_by_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(authors)))).tuples().all()) if authors else {}
    performance = await _performance(session)
    by_key: dict[str, list[PromptVersionRecord]] = {}
    for row in rows:
        by_key.setdefault(row.key, []).append(row)
    entries = []
    for key in all_keys():
        info = info_of(key)
        versions = by_key.get(key, [])
        chart = flowchart_for(info.step) if key in DEAL_PROMPTS else None
        entries.append(PromptEntry(
            key=key, title=info.title, purpose=info.purpose, step=info.step, flowchart_url=chart.url if chart else None, flowchart_title=chart.title if chart else None, channel=info.channel, sender=info.sender,
            group="deal" if key.startswith("deal.") else "replies" if key.startswith("reply_") else "campaign",
            active_version=next((row.version for row in versions if row.status == "active"), 0),
            versions=[VersionView(
                version=row.version, status=row.status, text=row.text, samples=list(row.samples or []), example_output=row.example_output, change_note=row.change_note,
                by=PersonRef(id=row.created_by_id, name=names.get(row.created_by_id, "Former teammate")) if row.created_by_id else None, at=row.created_at,
                performance=performance.get((key, row.version), VersionPerformance()),
            ) for row in versions],
        ))  # fmt: skip
    return PromptLibrary(can_edit=can_edit(actor), prompts=entries)


async def _mirror(session: AsyncSession, row: PromptVersionRecord, now: datetime) -> None:
    """The campaign prompts read prompt_settings, and the Templates doc needs a new copy."""
    if row.key in PROMPTS:
        existing = await session.get(PromptRecord, row.key)
        samples = list(row.samples or []) if row.key != VOICE else []
        if len(row.text) > MAX_INSTRUCTIONS:
            raise Unprocessable(f"Campaign prompts stay under {MAX_INSTRUCTIONS} characters.")
        if existing is None:
            session.add(PromptRecord(key=row.key, instructions=row.text, samples=samples, updated_by_id=row.created_by_id, updated_at=now))
        else:
            existing.instructions, existing.samples, existing.updated_by_id, existing.updated_at = row.text, samples, row.created_by_id, now
    await session.execute(update(LibrarySettingsRecord).where(LibrarySettingsRecord.templates_doc.is_not(None)).values(templates_export_pending=True))


async def record(session: AsyncSession, key: str, text: str, samples: list[str], actor_id: uuid.UUID | None, note: str, now: datetime, *, status: str = "active", example: str | None = None) -> PromptVersionRecord:
    """A new version. If it's active, the one before it steps down."""
    await ensure_seeded(session)
    latest = await session.scalar(select(func.max(_v.version)).where(_v.key == key)) or 0
    if status == "active":
        await session.execute(update(_v).where(_v.key == key, _v.status == "active").values(status="retired"))
    previous_example = example if example is not None else await session.scalar(select(_v.example_output).where(_v.key == key, _v.version == latest))
    row = _v(key=key, version=latest + 1, text=text, samples=samples, example_output=previous_example, status=status, change_note=note, created_by_id=actor_id, created_at=now)
    session.add(row)
    await session.flush()
    return row


async def save_version(session: AsyncSession, actor: Actor, key: str, body: NewVersion, now: datetime) -> PromptLibrary:
    _require(actor, key)
    text = body.text.strip()
    if not text:
        raise Unprocessable("Write the prompt, or leave this as it is.")
    samples = [sample.strip() for sample in body.samples if sample.strip()]
    row = await record(session, key, text, samples, actor.user_id, body.change_note.strip(), now, status=body.status, example=(body.example_output or "").strip() or None)
    if row.status == "active":
        await _mirror(session, row, now)
    await session.commit()
    return await library(session, actor)


async def activate(session: AsyncSession, actor: Actor, key: str, version: int, now: datetime) -> PromptLibrary:
    """Publish a draft, or go back to an earlier version."""
    _require(actor, key)
    row = await session.scalar(select(_v).where(_v.key == key, _v.version == version))
    if row is None:
        raise NotFound("There's no such version.")
    if row.status == "active":
        raise Conflict("That version's already the active one.")
    await session.execute(update(_v).where(_v.key == key, _v.status == "active").values(status="retired"))
    await session.flush()
    row.status = "active"
    await _mirror(session, row, now)
    await session.commit()
    return await library(session, actor)


def templates_html(rows: list[PromptVersionRecord]) -> str:
    """The Templates doc: read-only, and replaced whole whenever a version changes."""
    parts = ["<html><body><h1>Templates (from Settings → Prompts)</h1><p>A read-only copy. Change these in the CRM.</p>"]
    for row in sorted(rows, key=lambda item: item.key):
        info = info_of(row.key)
        title = info.title if info else row.key
        text = row.text.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>")
        parts.append(f"<h2>{title} <small>({row.key}, version {row.version})</small></h2><p>{text}</p>")
    parts.append("</body></html>")
    return "".join(parts)


async def export_templates(session: AsyncSession, google: Workspace, now: datetime) -> bool:
    """When a version changed and there's a Templates doc to keep up to date."""
    settings = await session.get(LibrarySettingsRecord, 1)
    if settings is None or not settings.templates_export_pending or not settings.templates_doc or settings.reader_id is None:
        return False
    file_id = file_id_of(settings.templates_doc)
    if file_id is None:
        return False
    await ensure_seeded(session)
    rows = list((await session.scalars(select(_v).where(_v.status == "active"))).all())
    try:
        await google.replace_doc(settings.reader_id, file_id, templates_html(rows))
    except GoogleError as error:
        if error.status not in (403, 404):
            settings.last_error = f"The Templates doc didn't update: {error}"
            await session.commit()
            return False
        # The CRM may only change files it made, and someone else's doc isn't one. So it keeps its own, and says so.
        made = await google.upload_doc(settings.reader_id, "Templates (from Settings → Prompts)", templates_html(rows), None)
        settings.templates_doc = made.url
        settings.last_error = "The CRM can't edit the doc that was linked, so it made its own. Link that one in the Sales Library."
    settings.templates_export_pending, settings.templates_exported_at = False, now
    await session.commit()
    return True
