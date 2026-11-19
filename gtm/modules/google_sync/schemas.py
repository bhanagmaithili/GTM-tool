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
    counts: dict[str, float] = Field(default_factory=dict, description="What the run wrote (the numeric counts only).")


class GoogleSyncStatus(BaseModel):
    enabled: bool = Field(description="The switch. Off by default; while off nothing calls Google.")
    gsc_site: str
    ga4_property: str
    has_key: bool = Field(description="A service account key is saved. The key itself is never shown.")
    service_account_email: str | None = Field(
        None, description="Add this address as a user of the Search Console property and the GA4 property."
    )
    calculator_event: str | None = Field(
        None, description="The GA4 event name that counts a finished ROI calculator. Empty: not counted."
    )
    can_save_key: bool = Field(description="False when the CRM has no encryption key, so a key cannot be saved safely.")
    last_synced_at: datetime | None = None
    last_week_start: date | None = None
    last_status: str | None = Field(None, description="ok or failed.")
    last_error: str | None = None
    recent: list[GoogleSyncRunView]


class GoogleSyncKeyBody(BaseModel):
    key: str = Field(
        min_length=2,
        max_length=20000,
        description="The whole service account JSON file. Write-only: it is sealed and never returned.",
    )


class GoogleSyncSwitchBody(BaseModel):
    enabled: bool


class GoogleSyncDryRunBody(BaseModel):
    week_start: date | None = Field(None, description="A Monday that has finished. Default: the last full week.")


class GoogleSyncTestResult(BaseModel):
    search_console: str = Field(description="'ok' or what Google said.")
    ga4: str = Field(description="'ok' or what Google said.")


class GoogleSyncBackfillBody(BaseModel):
    weeks: int = Field(12, ge=1, le=52, description="How many finished weeks back to cover (default 12).")
    dry_run: bool = Field(
        True, description="Default true: read the next few weeks and show what would be written; keep nothing."
    )


class GoogleSyncBackfillResult(BaseModel):
    dry_run: bool
    missing: int = Field(description="Weeks in the range that have not been synced yet, before this call.")
    remaining: int = Field(description="Weeks still to do after this call. Press again until it is 0.")
    previews: list[GoogleSyncWeek] = Field(description="Dry run only: what each of the next weeks would write.")
    done: list[date] = Field(description="Real run only: the weeks that were synced.")
    failed: str | None = Field(None, description="Real run only: why it stopped. A task was left for a person.")


class GoogleSyncRereadResult(BaseModel):
    weeks: list[date] = Field(description="The finished weeks that were read again and written (oldest first). Only the site numbers are read (GA4 and Search Console totals, the event counts and the listing referrals), not the per-page pass.")
    site_rows_written: int = Field(description="Site numbers written or replaced across those weeks.")
    site_rows_skipped_manual: int = Field(description="Site numbers left alone because someone typed or uploaded them.")
    page_rows_written: int
    page_rows_skipped_manual: int
    failed: str | None = Field(None, description="Why it stopped. A task was left for a person.")


class GoogleSyncSettingsBody(BaseModel):
    calculator_event: str | None = Field(
        None, max_length=100, description="The GA4 event name for a finished ROI calculator. Empty clears it."
    )
