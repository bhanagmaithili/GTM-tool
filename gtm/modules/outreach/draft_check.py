"""The check on how a message reads (message_check), applied to a stored draft: a draft takes the safe fixes, and a rep's own typing is only ever offered them."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import own_mailbox, tone_read
from gtm.modules.outreach.message_check import Checked, Kind, check
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.schemas import MessageCheck
from gtm.modules.outreach.vocabulary import WRITTEN_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform.identity import UserRecord

TONE_READ = "tone_read"
WRITING_FLAGS = "writing_flags"
_KINDS: dict[str, Kind] = {"email": "email", "reply_email": "email", "linkedin_connect": "linkedin_connect", "linkedin_message": "linkedin_message", "reply_linkedin": "linkedin_message"}


def kind_of(channel: str) -> Kind:
    return _KINDS.get(channel, "email")


def check_words(body: str | None, channel: str, first_name: str | None, sender_name: str | None, *, signed: bool = False) -> Checked:
    return check(body, kind=kind_of(channel), first_name=first_name, sender_name=sender_name, signed=signed)


def kept_tone(draft: OutreachDraftRecord, shown: str | None) -> tuple[str, ...] | None:
    """What the AI read found on these words, or None if they haven't been read. A failed read keeps nothing, so it's tried again."""
    kept = (draft.inputs or {}).get(TONE_READ)
    return tuple(kept.get("flags") or ()) if isinstance(kept, dict) and kept.get("words") == tone_read.words_key(shown) else None


def keep_tone(draft: OutreachDraftRecord, shown: str | None, flags: tuple[str, ...]) -> None:
    draft.inputs = {**(draft.inputs or {}), TONE_READ: {"words": tone_read.words_key(shown), "flags": list(flags)}}


def writing_flags(draft: OutreachDraftRecord) -> tuple[str, ...]:
    """Which writing rules the agent's words broke. Only the agent's own words are held to them: once a rep has changed it, it's theirs."""
    kept = (draft.inputs or {}).get(WRITING_FLAGS)
    return () if draft.edited or not isinstance(kept, list) else tuple(item for item in kept if isinstance(item, str))


def read_out(checked: Checked, body: str | None, *, edited: bool, tone: tuple[str, ...] | None = None, writing: tuple[str, ...] = ()) -> MessageCheck:
    """A rep's own words: what stops them as typed, and a fix to take. A draft: it's already tidied, and only what that couldn't fix is left."""
    flags, was_read = [*checked.flags, *writing, *(tone or ())], tone is not None
    if edited:
        changed = checked.text.strip() != (body or "").strip()
        return MessageCheck(stops=list(checked.stops), flags=flags, fixes=list(checked.fixes), fixed_text=checked.text if changed else None, tone_read=was_read)
    return MessageCheck(stops=list(checked.stops_after_fix), flags=flags, fixes=list(checked.fixes), fixed_text=None, tone_read=was_read)


async def for_draft(session: AsyncSession, draft: OutreachDraftRecord, now: datetime, *, words: str | None = None, enrollment: EnrollmentRecord | None = None, contact: Any = None) -> Checked | None:
    """With what's really true of this draft: who it's to, who signs it, and whether the inbox it's going from adds a signature. None if there's nothing written to check."""
    text = words if words is not None else draft.body
    if draft.channel not in WRITTEN_CHANNELS or not (text or "").strip():
        return None
    enrollment = enrollment or await session.get(EnrollmentRecord, draft.enrollment_id)
    contact = contact or await session.get(ProspectRecord, draft.contact_id)
    sender = await session.get(UserRecord, enrollment.sender_id) if enrollment is not None and enrollment.sender_id else None
    routes = await own_mailbox.routes_for(session, [(draft, enrollment)], now) if enrollment is not None else {}
    route = routes.get(draft.id)
    return check_words(text, draft.channel, contact.first_name if contact else None, sender.name if sender else None, signed=bool(route and route.signature))
