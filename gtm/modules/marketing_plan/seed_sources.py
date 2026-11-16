"""Load the 19 lead sources (gtm/modules/marketing_plan/lead_sources.json) into the plan. Idempotent: a source is found by its import key and never overwritten.
No attribution key is loaded: an admin maps each source to the lead fields afterwards, so no count is guessed."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan.models import MotionRecord, SourceRecord

SOURCES_FILE = Path(__file__).resolve().parent / "lead_sources.json"  # inside the package: the image leaves docs/ out


async def apply(session: AsyncSession, *, dry_run: bool, file: Path = SOURCES_FILE) -> dict:
    counts: Counter = Counter()
    for n, row in enumerate(json.loads(file.read_text()), 1):
        motion = await session.scalar(select(MotionRecord).where(MotionRecord.key == row["motion"]))
        if motion is None:
            counts["skipped, motion not loaded"] += 1
            continue
        ikey = hashlib.sha1(f"{row['motion']}|source|{row['source']}".encode()).hexdigest()
        if await session.scalar(select(SourceRecord.id).where(SourceRecord.import_key == ikey)) is not None:
            counts["sources already there"] += 1
            continue
        counts["sources to create"] += 1
        if not dry_run:
            session.add(SourceRecord(motion_id=motion.id, source=row["source"], capture_method=row["capture_method"], reaches_crm=row["reaches_crm"], note=row["note"], sort_order=n, import_key=ikey))
    if not dry_run:
        await session.commit()
    return dict(counts)
