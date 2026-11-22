"""The Technical SEO channel's Audit section, as findings.apply and the run gate read it: "Show findings at least" (Low | Medium | High, default Medium) and the Fix owner.

Hand A's keys (cp1/phase2-setup, confirmed 23 Nov): the threshold is setup["sections"]["Audit"]["min_severity"] ("low" | "medium" | "high"); the fix owner is saved as the channel's owner (ChannelRecord.owner_user_id). The names are only here (SECTION, THRESHOLD), so a rename is one line.
A channel with nothing saved reads the defaults (Medium; the channel's owner, else the existing fallback chain).
Read-only, nothing is sent.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import channel_types
from gtm.modules.marketing_plan.audit_models import AuditRecord
from gtm.modules.marketing_plan.models import ChannelRecord

CHANNEL = "Technical SEO"  # the registry name (channel_types.entry_of) of the channel the site audits belong to: the plan channel "Technical SEO and site fixes"
SECTION, THRESHOLD, RUN, FIX_OWNER = "Audit", "min_severity", "run", "fix_owner"
LEVELS = ("low", "medium", "high")
DEFAULT = "medium"
APPLIES = ("site", "website_sanity")  # the audits this channel's threshold governs


@dataclass(frozen=True)
class AuditSetting:
    min_severity: str = DEFAULT
    fix_owner_id: uuid.UUID | None = None
    run: str = "weekly"  # "weekly" (Monday) or "monthly": the Audit section's Run
    channel_id: uuid.UUID | None = None


def rank(severity: str | None) -> int:
    return LEVELS.index(severity) if severity in LEVELS else LEVELS.index(DEFAULT)


async def read(session: AsyncSession, audit: AuditRecord) -> AuditSetting:
    """The setting for an audit: only the site audits are governed by it (every other audit shows everything and keeps its named owner)."""
    if audit.key not in APPLIES:
        return AuditSetting(min_severity=LEVELS[0])
    for row in await session.scalars(select(ChannelRecord)):
        entry = channel_types.entry_of(row.name)
        if entry is None or entry.name != CHANNEL:
            continue
        sections = (row.setup or {}).get("sections") if isinstance(row.setup, dict) else None
        block = (sections or {}).get(SECTION) or {}
        level = str(block.get(THRESHOLD) or "").strip().lower() if isinstance(block, dict) else ""
        owner = row.owner_user_id  # the Fix owner is saved as the channel's owner; a person picked in the section itself wins
        try:
            owner = uuid.UUID(str(block.get(FIX_OWNER))) if isinstance(block, dict) and block.get(FIX_OWNER) else owner
        except ValueError:
            pass
        run = str(block.get(RUN) or "").strip().lower() if isinstance(block, dict) else ""
        return AuditSetting(min_severity=level if level in LEVELS else DEFAULT, fix_owner_id=owner, run="monthly" if run == "monthly" else "weekly", channel_id=row.id)
    return AuditSetting()
