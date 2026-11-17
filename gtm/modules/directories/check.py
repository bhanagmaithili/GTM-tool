"""The weekly listing live check (slot marketing.listing_check, seeded OFF): a Studio job that opens each listing's address and says whether our listing is live (and links to us).

It is one of the audit slots (see marketing_plan/audits_known.py and audits_schedule.py), so it runs only when the audit switch and this audit's own switch are on and an admin has pasted a Studio
agent id; nothing here calls anything outside the CRM. Studio answers the usual audit callback; the answer carries ``results``: [{listing_id, ok, note?}]. A listing that passes becomes Posted through
the same code as Mark as posted (a person-less run, so the history says "weekly check"). A listing that fails is never un-posted: the row records "check failed" with the date and the note, and a person decides.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.directories import service
from gtm.modules.directories.models import DirectoryListingRecord as Listing
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
KEY = "listing_check"
SLOT = "marketing.listing_check"
KNOWN = {"key": KEY, "name": "Directory listing live check", "motion": "be-there", "kind": "studio", "slot": SLOT, "schedule": "weekly", "day": 0, "off": True}


async def studio_listings(session: AsyncSession) -> list[dict[str, Any]]:
    """What Studio is asked to check: every active listing that has an address and is not Not listed."""
    rows = (await session.scalars(select(Listing).where(Listing.archived.is_(False), Listing.listing_url.is_not(None), Listing.status != "not_listed").order_by(Listing.name))).all()
    assets = {r.id: await service.ensure_asset(session, r, None) for r in rows} if rows else {}
    return [{"listing_id": str(r.id), "name": r.name, "url": r.listing_url, "expect_link": service.tracked_link(r, assets.get(r.id)) or r.destination_url, "status": r.status} for r in rows]


def _results(out: dict[str, Any]) -> list[dict[str, Any]]:
    raw = out.get("results") if isinstance(out, dict) else None
    return [r for r in raw if isinstance(r, dict)] if isinstance(raw, list) else []


async def take_in(session: AsyncSession, audit: Any, run: Any, out: dict[str, Any]) -> dict[str, int]:
    """Apply one check answer. Each listing is handled in its own savepoint, so one bad row never loses the others. Returns {passed, failed, skipped}."""
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    now = utc_now_naive()
    for raw in _results(out):
        try:
            row = await session.get(Listing, uuid.UUID(str(raw.get("listing_id"))))
        except (ValueError, TypeError):
            row = None
        if row is None or row.archived or not isinstance(raw.get("ok"), bool):
            counts["skipped"] += 1  # an unknown row, or an answer that is not a clear yes or no, changes nothing
            continue
        note = (str(raw.get("note") or "").strip() or None)
        try:
            async with session.begin_nested():
                row.last_check_at, row.last_check_ok, row.last_check_note = now, raw["ok"], (note or "")[:500] or None
                if raw["ok"]:
                    if row.status != "posted":
                        await service.set_posted(session, row, None, None, "weekly check")
                    else:
                        await service.log(session, row, None, "check_passed", "Weekly check: still live.")
                    counts["passed"] += 1
                else:
                    row.check_failed_at = now
                    await service.log(session, row, None, "check_failed", f"Check failed on {now.date().isoformat()}." + (f" {note}" if note else "") + (" It stays Posted." if row.status == "posted" else ""))
                    counts["failed"] += 1
        except Exception:  # noqa: BLE001  one row's problem must not lose the rest of the answer
            logger.exception("Listing check answer for %s could not be applied", raw.get("listing_id"))
            counts["skipped"] += 1
    run.found, run.new_found, run.fixed = counts["failed"], counts["failed"], counts["passed"]
    return counts
