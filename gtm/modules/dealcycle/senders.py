"""Who writes and sends each deal cycle draft: the SDR for the drafts listed here, the deal's AE for everything else.

The run tells the agent who that is for every prompt it asks for (payload.py), and the one check on what goes out keeps the
sign-off to that person (outreach.message_check), so a draft from the AE's mailbox never ends as the SDR.
"""
from __future__ import annotations

import uuid
from typing import Any

SDR_SENDS = ("deal.intro_email", "deal.thanks_answers", "deal.followup_not_accepted", "deal.followup_accepted", "deal.reschedule_confirm", "deal.reschedule_options", "deal.cancelled")


def sender_for(deal: Any, key: str) -> uuid.UUID | None:
    if key in SDR_SENDS and deal.sdr_id:
        return deal.sdr_id  # type: ignore[no-any-return]
    return deal.assigned_to_id or deal.sdr_id  # type: ignore[no-any-return]


def role_of(deal: Any, key: str) -> str:
    """AE or SDR: which of the deal's two people the draft is from."""
    return "SDR" if deal.sdr_id is not None and sender_for(deal, key) == deal.sdr_id else "AE"
