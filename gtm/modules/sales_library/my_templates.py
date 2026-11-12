"""Sales Library > My templates (Rakesh, 12 Nov): Default and Personalized.

Every deal-cycle email, and a reply in a campaign, is written from the team's default: the prompt for that kind in Settings > Prompts.
Here each rep keeps their own wording for a kind and switches Personalized on. On, the writer is given their wording to follow for
the messages that rep sends, on top of the default (so the team's rules and Beacon facts still apply). Off, or empty: the default,
exactly as before. A change for one case is made on that draft's own card, as always.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle.vocabulary import UNLISTED_PROMPTS
from gtm.modules.prompts import service as prompts, versions
from gtm.modules.prompts.deal_catalog import DEAL_PROMPTS
from gtm.modules.prompts.vocabulary import EMAIL_REPLY
from gtm.modules.sales_library.models import RepTemplateRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, NotFound, Unprocessable

_t = RepTemplateRecord
MAX_TEXT = 4000
LEAD = "This rep has their own wording for this kind of message. Write it in their wording, order and length, filled in for this person and this deal. Everything above still applies."


# The stages of a deal, in the order a rep meets them. Each kind sits in one.
BEFORE, AFTER, DOCUMENTS, REPLIES, CAMPAIGN = "Booking and before the meeting", "After a meeting", "Documents you send after a meeting", "Replies on a deal", "Campaign replies"
GROUPS = (BEFORE, AFTER, DOCUMENTS, REPLIES, CAMPAIGN)
# Every kind of message a person sends that has a writer behind it, with the name a rep would look for. Internal notes (the brief, the deal
# note, next-meeting prep, the handoff), the ROI sheet and the Mandate Questionnaire aren't a rep's wording to set.
_SHOWN: dict[str, tuple[str, str]] = {
    "deal.intro_email": (BEFORE, "Intro email once the meeting is booked"),
    "deal.thanks_answers": (BEFORE, "Thanks for answering the pre-call questions"),
    "deal.followup_not_accepted": (BEFORE, "Day before: invite not accepted"),
    "deal.followup_accepted": (BEFORE, "Day before: invite accepted"),
    "deal.reschedule_confirm": (BEFORE, "Reschedule: confirming their time"),
    "deal.reschedule_options": (BEFORE, "Reschedule: offering other times"),
    "deal.cancelled": (BEFORE, "They cancelled"),
    "deal.no_show": (BEFORE, "No-show"),
    "deal.mom": (AFTER, "Follow-up and minutes of the meeting (MOM)"),
    "deal.reminder_prospect": (AFTER, "Reminder they asked for"),
    "deal.custom_onepager": (DOCUMENTS, "Tailored one-pager"),
    "deal.tech_answers": (DOCUMENTS, "Technical and security answers"),
    "deal.roi_prefill": (DOCUMENTS, "ROI: the numbers they gave"),
    "deal.before_after": (DOCUMENTS, "Before and after process"),
    "deal.pilot_proposal": (DOCUMENTS, "Pilot proposal"),
    "deal.reply": (REPLIES, "Reply to their email"),
    EMAIL_REPLY: (CAMPAIGN, "Reply in a campaign (email or LinkedIn)"),
}


def kinds() -> dict[str, tuple[str, str, str]]:
    """Kind → (title, what it's for, the stage it's listed under), in the order of a deal: the emails and documents a person sends on a deal,
    the reply to their email, and a reply in a campaign."""
    found = {}
    for kind, (group, title) in _SHOWN.items():
        purpose = DEAL_PROMPTS[kind].purpose if kind in DEAL_PROMPTS else UNLISTED_PROMPTS[kind][1] if kind in UNLISTED_PROMPTS else "Someone in your campaign wrote back, and this answers them."
        found[kind] = (title, purpose, group)
    return found


class TemplateView(BaseModel):
    kind: str
    group: str = Field(description="The stage of a deal it's listed under.")
    title: str
    purpose: str
    default_text: str = Field(description="The team's default for this kind, from Settings > Prompts. Read-only here.")
    text: str = Field(description="This rep's own wording. Empty until they write one.")
    personalized: bool = Field(description="On: the writer follows this rep's wording. Off: the default.")


class TemplatesPage(BaseModel):
    templates: list[TemplateView]


class TemplateChange(BaseModel):
    text: str = Field(max_length=MAX_TEXT)
    personalized: bool


async def page(session: AsyncSession, actor: Actor) -> TemplatesPage:
    listed = kinds()
    mine = {row.kind: row for row in (await session.scalars(select(_t).where(_t.user_id == actor.user_id))).all()}
    active = await versions.active_map(session, [key for key in listed if key != EMAIL_REPLY])
    campaign = (await prompts.load_all(session)).get(EMAIL_REPLY)
    out = []
    for kind, (title, purpose, group) in listed.items():
        default = campaign.instructions if kind == EMAIL_REPLY and campaign is not None else active[kind].text if kind in active else ""
        row = mine.get(kind)
        out.append(TemplateView(kind=kind, group=group, title=title, purpose=purpose, default_text=default, text=row.text if row else "", personalized=bool(row and row.personalized)))
    return TemplatesPage(templates=out)


async def save(session: AsyncSession, actor: Actor, kind: str, body: TemplateChange, now: datetime) -> TemplatesPage:
    """A rep's own, for themselves. Nobody writes another person's."""
    if actor.impersonated_by:
        raise Conflict("Not while viewing as someone else.")
    if kind not in kinds():
        raise NotFound("No such kind of message.")
    text = body.text.strip()
    if body.personalized and not text:
        raise Unprocessable("Write your own wording first, then switch Personalized on.")
    row = await session.scalar(select(_t).where(_t.user_id == actor.user_id, _t.kind == kind))
    if row is None:
        row = _t(id=uuid.uuid4(), user_id=actor.user_id, kind=kind)
        session.add(row)
    row.text, row.personalized, row.updated_at = text, body.personalized, now
    await session.commit()
    return await page(session, actor)


async def for_writers(session: AsyncSession, user_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, dict[str, str]]:
    """Rep → kind → their wording, for the kinds they switched Personalized on. What a run adds to the default for the messages that rep sends."""
    wanted = [user_id for user_id in dict.fromkeys(user_ids) if user_id]
    if not wanted:
        return {}
    found: dict[uuid.UUID, dict[str, str]] = {}
    for row in (await session.scalars(select(_t).where(_t.user_id.in_(wanted), _t.personalized.is_(True)))).all():
        if row.text.strip():
            found.setdefault(row.user_id, {})[row.kind] = row.text.strip()
    return found


def with_own(default: str, own: str | None) -> str:
    """The default, then the rep's wording for the writer to follow. The default alone when they have none."""
    return f"{default}\n\n{LEAD}\n{own}" if own else default
