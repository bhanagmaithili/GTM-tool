"""When MEDDPICC was last looked at: evidence written, a level changed, or someone said there's nothing new.

What a deal's stage asks of its MEDDPICC, and the reminders about it, are gtm.modules.meddpicc's.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from gtm.modules.deals import meddpicc

REVIEWED_KEY = "meddpicc_reviewed_at"  # A rep changed a level, or said there's nothing new. Not evidence, so a green's 30 days don't restart.


def last_looked(qualification: Any) -> datetime | None:
    """When evidence was last written, a level changed or someone said there's nothing new. The old auto-fill stamps nothing, so it doesn't count."""
    data = qualification if isinstance(qualification, dict) else {}
    stamps = [meddpicc.evidence_updated_at(detail) for detail in meddpicc.details(data).values()]
    stamps.append(meddpicc.evidence_updated_at({"updated_at": data.get(REVIEWED_KEY)}))
    return max((stamp for stamp in stamps if stamp), default=None)
