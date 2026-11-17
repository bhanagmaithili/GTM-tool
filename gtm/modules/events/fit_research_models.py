"""What the events.fit_research agent said about an event (F3): one row per event and workspace. Kept apart from the retired ``event_fit`` so that old result still reads."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.events.models import EventRecord  # noqa: F401  (the foreign keys below resolve through it)
from gtm.modules.sourcing.models import StudioRunRecord  # noqa: F401
from gtm.platform.db import Base


class EventFitResearchRecord(Base):
    __tablename__ = "event_fit_research"
    __table_args__ = (UniqueConstraint("event_id", "workspace", name="uq_event_fit_research_event"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), nullable=False)
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    verdict: Mapped[str | None] = mapped_column(String(20))  # the FINAL verdict, computed by the CRM: go | go_small | skip | not_enough_evidence
    research_verdict: Mapped[str | None] = mapped_column(String(20))  # what the research agent said before the CRM joined its own data
    why: Mapped[str | None] = mapped_column(Text)
    gates: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    evidence_mix: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    confidence: Mapped[str | None] = mapped_column(String(10))
    complete: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true"
    )  # false: the agent says its research is partial; never gated on
    audience_profile: Mapped[str | None] = mapped_column(Text)
    own_commitment: Mapped[str | None] = mapped_column(
        Text
    )  # what Beacon itself is doing at the event (from the Beacon company row); a note, never an account
    companies: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    sources: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    conflicts: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))  # research and CRM disagree about a company
    competitors_present: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    themes: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    gaps: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    issues: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    thresholds: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))  # the numbers the verdict was computed with (and whether the Tier 1 list is loaded)
    source: Mapped[str] = mapped_column(
        String(10), default="run", server_default="run"
    )  # run: a Run fit check; intake: arrived with a Studio-suggested event
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("studio_run_log.id", ondelete="SET NULL")
    )
    scored_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
