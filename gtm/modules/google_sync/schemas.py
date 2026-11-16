"""What a sync run reports. Names start with GoogleSync so they stay unique in the OpenAPI document."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class GoogleSyncUnmatched(BaseModel):
    page: str
    clicks: float = 0
    sessions: float = 0


class GoogleSyncWeek(BaseModel):
    week_start: date
    week_end: date
    dry_run: bool
    pages_read: int = Field(description="Distinct pages Google reported, Search Console and GA4 together.")
    pages_matched: int = Field(description="Pages that belong to an asset (matched on host and path).")
    page_rows_written: int = Field(description="Per-page numbers written (or that would be written in a dry run).")
    page_rows_skipped_manual: int = Field(
        description="Left alone because someone uploaded or typed that number: manual wins."
    )
    site_rows_written: int
    site_rows_skipped_manual: int
    unmatched: list[GoogleSyncUnmatched] = Field(
        description="The busiest pages that no asset has. They still count in the site totals."
    )
    site: dict[str, float] = Field(description="The site totals this week, by metric key.")


class GoogleSyncRunView(BaseModel):
    week_start: date
    kind: str
    status: str
    error: str | None = None
    finished_at: datetime
