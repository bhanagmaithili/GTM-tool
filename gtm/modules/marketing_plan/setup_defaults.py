"""Per-channel defaults for the setup fields Phase 1 wants pre-selected, shown as defaults, editable and saved with the first Save (never over a value already saved).

Voice is the Beacon voice for every channel that has a Content template. The piece type and the destination come from the channel itself, per the field spec's channel table (3.1), and the publish mode follows the
destination without ever being automatic: Framer and Brevo stage a draft, everything else is a hand-off. A channel not listed here gets no piece type or destination default (a person chooses).
Nothing here sends, posts or schedules.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import channel_types
from gtm.platform.identity import UserRecord

# registry channel name -> (piece type, destination)
CHANNELS: dict[str, tuple[str, str]] = {
    "Blog articles": ("article", "Framer"),
    "Case studies": ("article", "Framer"),
    "Comparison pages": ("page", "Framer"),
    "Pillar pages": ("page", "Framer"),
    "Newsletter": ("email_issue", "Brevo"),
    "LinkedIn company page": ("social_post", "LinkedIn company page"),
    "Founder and leader posts": ("social_post", "LinkedIn profile"),
    "Employee share kit": ("social_post", "Internal chat space"),
    "YouTube": ("video_script", "YouTube"),
    "Community answers": ("short_answer", "Reddit"),
    "Reddit and communities": ("short_answer", "Reddit"),
}
STAGED = ("Framer", "Brevo")  # destinations where the CRM stages a draft and a person publishes


def for_section(channel_name: str | None, section: str) -> dict[str, Any]:
    """The defaults of one setup section for a channel: {field key: value}. Empty for a section without any."""
    entry = channel_types.entry_of(channel_name)
    if entry is None:
        return {}
    sections = channel_types.BY_KEY[entry.type].sections
    if section == "Content template" and section in sections:
        piece_type = CHANNELS.get(entry.name, (None, None))[0]
        return {"voice": "beacon", **({"piece_type": piece_type} if piece_type else {})}
    if section == "Destination and publishing" and section in sections:
        destination = CHANNELS.get(entry.name, (None, None))[1]
        return {"destination": destination, "publish_mode": "draft" if destination in STAGED else "hand_off"} if destination else {}
    return {}


def fill(channel_name: str | None, section_names: tuple[str, ...], sections: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The sections with the channel defaults added under every value that is not saved (a saved value is never changed)."""
    out = {k: dict(v) for k, v in sections.items()}
    for name in section_names:
        for key, value in for_section(channel_name, name).items():
            out.setdefault(name, {}).setdefault(key, value)
    return out


async def default_approver(session: AsyncSession) -> uuid.UUID | None:
    """Raghav, the Content approver by the spec: the one active user whose name starts with Raghav (None when there is none or more than one, so nobody is guessed)."""
    found = (await session.scalars(select(UserRecord.id).where(UserRecord.is_active.is_(True), UserRecord.name.ilike("Raghav%")))).all()
    return found[0] if len(found) == 1 else None
