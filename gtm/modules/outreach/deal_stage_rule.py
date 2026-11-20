"""What a deal's stage does to the campaigns at its account (R1.2, Rakesh 20 Nov 2026). OFF until he turns it on (``pause_on_demo`` in the outreach settings).

1. A deal at Demo scheduled pauses the running campaigns of the people ON that deal (its meeting contacts, never the people the account linker only
   auto-linked), each with a timeline note. Their colleagues at the account keep their campaigns.
2. A deal at Qualified lead or later ends every campaign still open at the account, as the end of early outreach, each with a timeline note.
3. A demo that is cancelled, or a deal that falls back, resumes nothing by itself: the rep whose campaign it is gets a "Resume campaign?" task (the same
   task and the same Resume as a pause they made themselves).
4. Pausing, resuming and taking out by hand are untouched. A campaign someone resumed, or started after the deal reached the stage, is their decision: the
   rule never pauses or ends it again for the same deal and stage.

It is a rule over what is true now, run every minute beside the sending (app/tasks/sequence_runner), not a hook on each way a stage can change: the legacy
board, the deal page, imports and merges all move stages. ``would_affect`` runs the same reads without changing anything, whether the rule is on or off.

While it is ON, the two older account-wide stops give way to it (rules.stop_now): a meeting or a new deal at the account no longer ends everyone's campaign
there at their next step. The person's own record (a meeting booked with them, a reply, an opt-out) still ends theirs as before.

Partnerships has the same rule over its own pipeline, behind its own switch (``pause_on_partner_stage``, off until he turns it on; 21 Nov 2026): Meeting
scheduled pauses, Partner fit confirmed ends, and both touch Partnerships campaigns only. See ``RULES``.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import String, and_, column, exists, func, or_, select, table, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import pauses, system_tasks
from gtm.modules.outreach.pause_models import CampaignPauseRecord
from gtm.modules.outreach.schemas import PauseBody
from gtm.modules.outreach.vocabulary import RESUME_ACTION
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT, outreach_settings
from gtm.platform import workspace
from gtm.platform.auth import Actor

SETTING = "pause_on_demo"
SCOPE = "demo_rule"  # campaign_pause.scope for a pause this rule made (10 characters at most)
END_REASON = "qualified_lead"
MOST = 500  # in one pass; the next minute takes the rest


PARTNER_SETTING = "pause_on_partner_stage"
PARTNER_SCOPE = "meet_rule"
PARTNER_END_REASON = "partner_fit_confirmed"


@dataclass(frozen=True)
class Rule:
    setting: str  # its own switch in the outreach settings: each pipeline is turned on by itself
    pause_at: tuple[str, ...]  # a deal here pauses the campaigns of the people on it
    held_at: tuple[str, ...]  # still paused here: the demo happened, nothing has fallen back
    end_at: tuple[str, ...]  # a deal here ends every campaign still open at its account
    end_reason: str  # the enrollment's stop reason
    end_words: str  # the stage, as the timeline note names it
    scope: str = SCOPE  # campaign_pause.scope of a pause this pipeline's rule made (10 characters at most): whose pause it is, even after its deal is gone
    meeting: str = "demo"  # what was scheduled with them, in the pause's note and the resume task
    campaigns: tuple[str, ...] | None = None  # which workspaces' campaigns it touches; None is all of them


RULES: dict[str, Rule] = {
    workspace.SALES: Rule(
        setting=SETTING, pause_at=("demo_scheduled",), held_at=("demo_scheduled", "demo_done"),
        end_at=("qualified_lead", "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "workshop", "msa_review"), end_reason=END_REASON, end_words="Qualified lead",
    ),  # fmt: skip
    # Partnerships (Rakesh, 21 Nov 2026): Meeting scheduled is its Demo scheduled and pauses the campaigns of the people on that deal; Partner fit confirmed is
    # its Qualified lead and ends what is left. Both act on PARTNERSHIPS campaigns only: a Sales campaign with the same people is Sales' own and is left alone.
    # Signed, Enabled and Active are past early outreach altogether, as Closed won is in Sales, and aren't listed. Behind its own switch, off until he turns it on.
    workspace.PARTNER: Rule(
        setting=PARTNER_SETTING, pause_at=("p_first_meeting_scheduled",), held_at=("p_first_meeting_scheduled", "p_first_meeting_done"),
        end_at=("p_fit_confirmed", "p_pilot_scoping", "p_pilot_live", "p_agreement"), end_reason=PARTNER_END_REASON, end_words="Partner fit confirmed",
        campaigns=(workspace.PARTNER,), scope=PARTNER_SCOPE, meeting="first meeting",
    ),  # fmt: skip
}
_SCOPES = {rule.scope: rule for rule in RULES.values()}
_STILL = {(side, stage) for side, rule in RULES.items() for stage in (*rule.held_at, *rule.end_at)}

_e, _p = EnrollmentRecord, CampaignPauseRecord
_deals = workspace.both_table("deals", column("id", UUID), column("company_id", UUID), column("name", String), column("stage", String), column("workspace", String), column("stage_entered_at"), column("created_at"), column("deleted_at"))
_deal_contacts = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID), column("role", String))  # carries no workspace of its own
# The account linker puts everyone at the account on its deal as "auto_linked" (app/services/deal_linker.py). They are not who the demo is with: only the
# people a meeting, a thread or a person put on the deal count (calendar and call attendees, the meeting-booked contact, someone added by hand).
AUTO_LINKED = "auto_linked"
_SYSTEM = Actor(user_id=None, email="", name="the CRM", role="system")  # type: ignore[arg-type]
_NOTE = text("INSERT INTO activities (id, type, source, contact_id, deal_id, content, metadata, created_at) VALUES (:id, 'note', 'campaign', :contact, :deal, :content, CAST(:metadata AS jsonb), :at)")


def is_on(conf: dict, side: str = workspace.SALES) -> bool:
    return bool(outreach_settings(conf).get(RULES[side].setting))


def sides_on(conf: dict) -> tuple[str, ...]:
    """The pipelines whose rule is running."""
    return tuple(side for side in RULES if is_on(conf, side))


def _in(pairs: set[tuple[str, str]]):
    return or_(*(and_(_deals.c.workspace == side, _deals.c.stage == stage) for side, stage in sorted(pairs))) if pairs else text("false")


def _entered():
    """When the deal got to where it is. A campaign started after that was started knowing it, so the rule leaves it alone."""
    return func.coalesce(_deals.c.stage_entered_at, _deals.c.created_at)


def _touches(side: str):
    """The campaigns a pipeline's rule may touch."""
    wanted = RULES[side].campaigns
    return _e.workspace.in_(wanted) if wanted is not None else text("true")


def _to_pause(sides: tuple[str, ...]):
    """(enrollment, deal id, deal name): a running campaign of someone on a deal at Demo scheduled, not yet paused by this rule for that deal."""
    dc = _deal_contacts
    at = or_(*(and_(_in({(side, stage) for stage in RULES[side].pause_at}), _touches(side)) for side in sides if RULES[side].pause_at), text("false"))
    already = exists().where(_p.enrollment_id == _e.id, _p.deal_id == _deals.c.id, _p.scope.in_(list(_SCOPES)))
    return (
        select(_e, _deals.c.id, _deals.c.name, _deals.c.workspace).select_from(_e).join(dc, dc.c.contact_id == _e.contact_id).join(_deals, _deals.c.id == dc.c.deal_id)
        .where(_e.status == "active", _deals.c.deleted_at.is_(None), at, dc.c.role.is_distinct_from(AUTO_LINKED), _e.enrolled_at < _entered(), ~already)
        .order_by(_e.enrolled_at, _e.id).limit(MOST)
    )  # fmt: skip


def _to_end(sides: tuple[str, ...]):
    """(enrollment, deal id, deal name, the deal's pipeline): a campaign still open at an account whose deal is at Qualified lead (in Partnerships, Partner fit
    confirmed) or later, started before it got there."""
    at = or_(*(and_(_in({(side, stage) for stage in RULES[side].end_at}), _touches(side)) for side in sides), text("false"))
    return (
        select(_e, _deals.c.id, _deals.c.name, _deals.c.workspace).select_from(_e).join(ProspectRecord, ProspectRecord.id == _e.contact_id).join(_deals, _deals.c.company_id == ProspectRecord.company_id)
        .where(_e.status.in_(OPEN_ENROLLMENT), _deals.c.deleted_at.is_(None), at, _e.enrolled_at < _entered())
        .order_by(_e.enrolled_at, _e.id).limit(MOST)
    )  # fmt: skip


def _fell_back(sides: tuple[str, ...]):
    """(pause, enrollment): paused by one of these pipelines' rules and still paused, and the deal is gone, or back before the meeting, or closed without one."""
    still = exists().where(_deals.c.id == _p.deal_id, _deals.c.deleted_at.is_(None), _in(_STILL))
    return select(_p, _e).join(_e, _e.id == _p.enrollment_id).where(_p.scope.in_([RULES[side].scope for side in sides if RULES[side].pause_at]), _p.resumed_at.is_(None), _e.status == "paused", ~still).order_by(_p.created_at).limit(MOST)


class WouldAffect(BaseModel):
    """What the rule would do if it ran now. Read only: counting changes nothing, whether the rule is on or off."""

    on: bool = Field(description="Whether the rule is running. Off until Rakesh turns it on.")
    would_pause: int = Field(description="Running campaigns of people on a deal at Demo scheduled, that it would pause.")
    would_end: int = Field(description="Campaigns still open at accounts with a deal at Qualified lead or later, that it would end.")
    would_ask: int = Field(description="Campaigns it paused whose demo was cancelled or whose deal fell back: a Resume task for the rep, nothing resumed.")
    accounts: int = Field(description="How many accounts those are at.")
    capped: bool = Field(description=f"True when any of the three counts stopped at {MOST}, the most one pass takes.")
    partner: WouldAffect | None = Field(None, description="The same for Partnerships' own rule (Meeting scheduled pauses the person's Partnerships campaigns, Partner fit confirmed ends what is left of them at the account), which has its own switch. The counts above are Sales'.")


async def would_affect(session: AsyncSession, side: str = workspace.SALES) -> WouldAffect:
    """One pipeline's rule, counted by itself: Sales', with Partnerships' beside it."""
    sides = (side,)
    pause = (await session.execute(_to_pause(sides))).all()
    end = (await session.execute(_to_end(sides))).all()
    ask = [found for found in (await session.execute(_fell_back(sides))).all() if not await _asked_before(session, found[0].id)]
    ending = {row[0].id for row in end}
    pausing = {row[0].id for row in pause} - ending  # one about to end isn't paused first
    contacts = {row[0].contact_id for row in (*pause, *end)} | {row[1].contact_id for row in ask}
    accounts = set((await session.scalars(select(ProspectRecord.company_id).where(ProspectRecord.id.in_(contacts), ProspectRecord.company_id.is_not(None)))).all()) if contacts else set()
    partner = await would_affect(session, workspace.PARTNER) if side == workspace.SALES else None
    return WouldAffect(partner=partner, on=is_on(await engine.settings(session), side), would_pause=len(pausing), would_end=len(ending), would_ask=len(ask), accounts=len(accounts), capped=MOST in (len(pause), len(end), len(ask)))


async def _note(session: AsyncSession, contact_id: uuid.UUID, deal_id: uuid.UUID | None, content: str, event: str, now: datetime) -> None:
    await session.execute(_NOTE, {"id": uuid.uuid4(), "contact": contact_id, "deal": deal_id, "content": content, "metadata": json.dumps({"event": event, "rule": SETTING}), "at": now})


async def run(session: AsyncSession, now: datetime) -> dict[str, int]:
    """One pass, when the rule is on. Safe to repeat: each campaign is paused once per deal, ended once, and asked about once."""
    done = {"paused": 0, "ended": 0, "asked": 0}
    sides = sides_on(await engine.settings(session))
    if not sides:
        return done
    ended: set[uuid.UUID] = set()
    for enrollment, deal_id, deal_name, side in (await session.execute(_to_end(sides))).all():
        if enrollment.id in ended:
            continue
        ended.add(enrollment.id)
        stage = RULES[side].end_words
        await engine.end(session, enrollment, RULES[side].end_reason, now=now)
        # A pause of its own that was still open is over with it, so nobody is asked to resume a campaign that has ended.
        for row in (await session.scalars(select(_p).where(_p.enrollment_id == enrollment.id, _p.resumed_at.is_(None)))).all():
            row.resumed_at, row.resume_comment = now, f"Ended: the account's deal reached {stage}."
            await system_tasks.close(session, now=now, status="dismissed", system_key=f"campaign_resume:{row.id}")
        await _note(session, enrollment.contact_id, deal_id, f"Campaign ended by the CRM: the deal “{deal_name}” reached {stage}, which ends early outreach at this account.", f"campaign_ended_{RULES[side].end_reason}", now)
        done["ended"] += 1
    paused: set[uuid.UUID] = set()
    for enrollment, deal_id, deal_name, side in (await session.execute(_to_pause(sides))).all():
        if enrollment.id in ended or enrollment.id in paused or enrollment.status != "active":
            continue
        paused.add(enrollment.id)
        body = PauseBody(reason="meeting_booked", comment=f"A {RULES[side].meeting} is scheduled with them on the deal “{deal_name}”. Their colleagues' campaigns carry on.")
        row = await pauses.pause_enrollment(session, _SYSTEM, enrollment, body, now, scope=RULES[side].scope)
        row.deal_id = deal_id  # the deal that paused it, not just the account's latest: what "already paused for this deal" and "fell back" read
        done["paused"] += 1
    # Each pipeline asks about its own pauses, and only while its own rule is on.
    for row, enrollment in (await session.execute(_fell_back(sides))).all():
        contact = await session.get(ProspectRecord, row.contact_id)
        if await _asked_before(session, row.id):
            continue  # asked once: a rep who chose to leave it paused isn't asked again every minute
        await system_tasks.add(
            session, action=RESUME_ACTION, title=f"Resume campaign for {contact.name if contact else 'them'}?", entity_type="contact", entity_id=row.contact_id, assigned_to=enrollment.sender_id or enrollment.enrolled_by,
            description=f"It was paused when a {_SCOPES[row.scope].meeting} was scheduled with them. The {_SCOPES[row.scope].meeting} was cancelled or the deal moved back, so it is yours to resume or leave paused.",
            payload={"pause_id": str(row.id)}, system_key=f"campaign_resume:{row.id}", now=now, enrollment_id=enrollment.id,
        )  # fmt: skip
        await _note(session, row.contact_id, row.deal_id, f"The {_SCOPES[row.scope].meeting} was cancelled or the deal moved back. Their campaign stays paused: a task asks its rep whether to resume it.", f"campaign_resume_asked:{row.id}", now)
        done["asked"] += 1
    await session.flush()
    return done


async def _asked_before(session: AsyncSession, pause_id: uuid.UUID) -> bool:
    return bool(await session.scalar(text("SELECT 1 FROM activities WHERE source = 'campaign' AND metadata->>'event' = :event LIMIT 1"), {"event": f"campaign_resume_asked:{pause_id}"}))
