"""The fallback meeting prep, for a meeting the Deal Assistant has written no brief for.

It builds on what the agents know (the Sourcing Qualifier's research, intent signals, events, the deal's note and
assessment, rep notes, Beacon's approved facts and proof points), the account's research, the deal (its stage and
MEDDPICC), every earlier meeting, call and email with the people on the invite, Beacon's knowledge and battlecards, and
researches each attendee on the web. It leads with a
summary (why they took the meeting, the goal, the one thing to learn, the biggest risk), then who's in the room, their
situation, the pains to test, an agenda, discovery mapped to MEDDPICC, the talk track and demo, objections, the
competition, proof and what success looks like. Facts cite their sources; pains are labelled as hypotheses to test.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import JSON, Boolean, String, Text, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import meddpicc
from gtm.modules.deals.models import DealRecord
from gtm.modules.mailboxes import privacy
from gtm.modules.meetings import recordings
from gtm.modules.meetings import repo as meetings_repo
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.research import agent, agent_context, beacon, history, notes, runs
from gtm.modules.research.account import Claim
from gtm.modules.research.call import BattleCard, Objection, account_claims
from gtm.modules.research.models import ResearchBrief
from gtm.modules.research.sources import Registry, Source
from gtm.platform import account_check, ai
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.db import SessionFactory
from gtm.platform.domains import is_ours
from gtm.platform.types import utc_now_naive

log = logging.getLogger(__name__)

FEATURE = "zippy.prep.meeting"
ATTENDEES = 6
_meetings = table("meetings", column("id", UUID), column("title", String), column("company_id", UUID), column("deal_id", UUID), column("scheduled_at"),
                  column("status", String), column("meeting_type", String), column("attendees", JSON), column("call_level", String),
                  column("ai_summary", Text), column("raw_notes", Text), column("next_steps", Text), column("is_internal"),
                  column("external_source", String), column("manually_linked", Boolean), column("owner_user_id", UUID), column("synced_by_user_id", UUID))  # fmt: skip
MEDDPICC = Literal["metrics", "economic_buyer", "decision_criteria", "decision_process", "paper_process", "identify_pain", "champion", "competition"]


class Attendee(BaseModel):
    name: str
    role: str = Field(description="Their title and what they own.")
    background: list[Claim] = Field(default_factory=list, description="Tenure, past companies (flag Beacon or a competitor), on-topic posts. Sourced.")
    told_us: list[Claim] = Field(default_factory=list, description="What they've told us before, from the CRM records.")
    focus: str = Field("", description="What they'll care about in this meeting and how to engage them.")
    prospect: str = Field("", description="Their [crm:prospect:…] key, if we have them.")


class Hypothesis(BaseModel):
    evidence: Claim = Field(description="What we saw, sourced.")
    pain: str = Field(description="The pain we suspect it points to: a hypothesis, not a fact.")
    test: str = Field(description="The question that tests it.")


class AgendaItem(BaseModel):
    minutes: int
    item: str


class Discovery(BaseModel):
    question: str
    meddpicc: MEDDPICC


class Gap(BaseModel):
    dimension: MEDDPICC
    known: str = Field("", description="What we know, or empty.")
    sources: list[str] = Field(default_factory=list)
    ask: str = Field("", description="What to ask today to close the gap.")


class DemoStop(BaseModel):
    show: str = Field(description="What to show.")
    pain: str = Field(description="The pain it answers.")
    question: str = Field(description="The question to end the stop on.")


class Proof(BaseModel):
    customer: str
    result: str = Field(description="The metric, exactly as Beacon's knowledge states it.")
    sources: list[str] = Field(default_factory=list)


class Prep(BaseModel):
    why_they_came: Claim = Field(description="Why they took the meeting, from the SDR's calls or emails if there's a record.")
    goal: str = Field(description="One sentence: what this meeting has to achieve.")
    learn: str = Field(description="The one thing we have to learn.")
    risk: str = Field(description="The biggest risk to the deal right now.")
    attendees: list[Attendee] = Field(default_factory=list)
    missing_roles: list[str] = Field(default_factory=list, description="Roles the deal needs that aren't in the room, a few words each: \"Economic buyer (owns the services P&L)\".")
    situation: list[Claim] = Field(default_factory=list, description="Three to five dated, sourced triggers.")
    hypotheses: list[Hypothesis] = Field(default_factory=list, description="Two or three pains to test.")
    agenda: list[AgendaItem] = Field(default_factory=list)
    agenda_to_send: str = Field("", description="A short agenda the rep can send them: purpose, plan, outcome.")
    discovery: list[Discovery] = Field(default_factory=list, description="About ten questions across three or four problems.")
    gaps: list[Gap] = Field(default_factory=list, description="MEDDPICC: what's known and what to ask today.")
    talk_track: str = Field("", description="A 60-second recap of their situation in their words, then the outcome Beacon delivers.")
    demo: list[DemoStop] = Field(default_factory=list, description="Up to three stops, the most valuable outcome first.")
    objections: list[Objection] = Field(default_factory=list, description="The three most likely, with proof.")
    competition: list[BattleCard] = Field(default_factory=list, description="At most two.")
    proof: list[Proof] = Field(default_factory=list, description="Two customer stories from Beacon's knowledge that match them; never made up.")
    success: list[str] = Field(default_factory=list, description="What has to be true when the meeting ends.")


SYSTEM = """You prepare Beacon's AEs and SDRs for meetings with prospects. They read your prep the evening before and again just \
before the meeting, and they should walk in confident: every line is something they can use, and nothing is filler.

- Every fact cites its sources: URLs from your searches, CRM record keys, Beacon knowledge keys. No source, no claim. Never invent a \
title, a tenure, a headcount, a funding round or a customer.
- Separate what we know from what we suspect: pains are hypotheses, each with the evidence behind it and the question that tests it.
- What we don't know becomes a question to ask, never a guess.
- Research each attendee on the web: their role, how long they've been there, where they worked before (flag a past Beacon customer \
or a competitor), and what they've said publicly about onboarding, implementation or services in the last few months.
- Start from what the agents already found: the Sourcing Qualifier's research, intent signals, events, the deal's note and assessment, \
and what reps wrote. Don't contradict it without a source, and don't repeat a search it already answers.
- State about Beacon's security, deployment, data handling and company only what's in the approved facts. Anything else about Beacon \
goes in as something for the rep to check.
- Proof comes only from Beacon's knowledge and its proof points: two customers that match them on segment, size or use case, with the metric as written.
- The agenda fits the meeting's length; give a version they can be sent.
- Discovery asks about ten questions across three or four problems, mapped to the MEDDPICC gaps; with executives, fewer.
- The demo shows the most valuable outcome for their top pain first, in at most three stops, each ending on a question.
- Competition: the likely alternative (building it in-house whenever that's plausible), the evidence for it, a quick dismiss, two \
landmine questions and proof. Short.
- Success: the pains and a metric confirmed, a champion named, and the next step booked with names and a date.
- Plain words. When you're done, call hand_in_meeting_prep once."""


def _deal_text(deal: DealRecord | None) -> str:
    if deal is None:
        return "No deal linked yet."
    levels, notes = meddpicc.levels(deal.qualification), meddpicc.details(deal.qualification)
    lines = [f"Deal: {deal.name} · stage {deal.stage}{f' · next step: {deal.next_step}' if deal.next_step else ''}", "MEDDPICC (0 not started … 3 confirmed):"]
    for key, label in meddpicc.LABELS.items():
        note = (notes.get(key) or {}).get("notes") or (notes.get(key) or {}).get("summary") or ""
        lines.append(f"- {label}: {levels.get(key, 0)}{f' · {note}' if note else ''}")
    return "\n".join(lines)


async def _facts(session: AsyncSession, meeting: Any, actor: Actor, registry: Registry) -> tuple[str, ResearchBrief | None]:
    """What we know going into the meeting: who's coming and everything we've had with each, the deal, earlier meetings, the
    account's research and Beacon's knowledge and battlecards, each record keyed for citing. Also the account's research."""
    account = await session.get(AccountRecord, meeting.company_id) if meeting.company_id else None
    deal = await session.get(DealRecord, meeting.deal_id) if meeting.deal_id else None
    research = await runs.latest(session, "account", ready=True, account_id=account.id) if account else None
    people: list[str] = []
    for attendee in (meeting.attendees if isinstance(meeting.attendees, list) else [])[: ATTENDEES * 2]:
        if not isinstance(attendee, dict) or is_ours(attendee.get("email")):
            continue
        prospect = None
        if attendee.get("contact_id"):
            try:
                prospect = await session.get(ProspectRecord, uuid.UUID(str(attendee["contact_id"])))
            except ValueError:
                prospect = None
        line = f"- {attendee.get('name') or attendee.get('email') or 'Unknown'} · {attendee.get('title') or (prospect.title if prospect else '') or 'title unknown'}"
        if prospect:
            key = f"crm:prospect:{prospect.id}"
            registry.add(Source(key, "crm", f"{prospect.name}{f', {prospect.title}' if prospect.title else ''}", ref={"type": "prospect", "id": str(prospect.id)}))
            past = await history.for_prospect(session, prospect.id, prospect.email, registry, limit=6)
            line += f" [{key}]\n  Everything we've had with them:\n" + "\n".join(f"  {entry}" for entry in past.listing().splitlines())
        people.append(line)
        if len(people) >= ATTENDEES:
            break
    earlier = []
    if meeting.company_id or meeting.deal_id:
        m = _meetings
        scope = (m.c.deal_id == meeting.deal_id) if meeting.deal_id else (m.c.company_id == meeting.company_id)
        # Earlier meetings clearly mapped to the account, or that the person preparing was in (gtm.modules.mailboxes.privacy).
        query = select(m).where(scope, m.c.id != meeting.id, m.c.scheduled_at < meeting.scheduled_at, m.c.is_internal.is_not(True),
                                privacy.meetings_seen(m, await privacy.viewer(session, actor.user_id))).order_by(m.c.scheduled_at.desc())
        # A call linked to the wrong record stays in the data and stays out of the brief (``gtm.platform.account_check``).
        belongs = (await account_check.load(session, [meeting.deal_id]))[meeting.deal_id] if meeting.deal_id else await account_check.load_company(session, meeting.company_id)
        found = await account_check.first_kept(session, query, 8, lambda r: belongs.meeting_belongs(r.attendees, r.manually_linked))
        # A call tl;dv recorded is two rows: list it once, as the calendar meeting with what the recording says.
        twins = recordings.pair([*found, meeting], await meetings_repo.internal_domains(session))
        by_id = {row.id: row for row in found}
        for row in [r for r in found if not (recordings.is_recording(r) and r.id in twins)][:4]:
            key = f"crm:meeting:{row.id}"
            registry.add(Source(key, "crm", f"Meeting: {row.title or 'Meeting'} · {row.scheduled_at:%d %b %Y}", ref={"type": "meeting", "id": str(row.id)}))
            told = row if (row.ai_summary or row.raw_notes) else by_id.get(twins.get(row.id), row)
            said = " · ".join(" ".join(str(p).split())[:700] for p in (told.ai_summary, told.raw_notes, told.next_steps) if p)
            earlier.append(f"- [{key}] {row.title or 'Meeting'} on {row.scheduled_at:%d %b %Y} ({row.status or 'scheduled'}): {said or 'no notes'}")
    mentions = [c.get("text", "") for c in (research.content or {}).get("competitors", [])] if research else []
    industry = account.industry if account else ""
    topics = [f"demo storyline {meeting.meeting_type or 'discovery'}", f"case study {industry} implementation results", "pricing packaging proof of concept",
              "objection handling build vs buy", "discovery questions MEDDPICC"]  # fmt: skip
    knowledge = "\n\n".join(part for part in (await beacon.library(session, actor, topics, registry, limit=10),
                                              await beacon.battlecards(session, registry, mentions)) if part)  # fmt: skip
    agents = await agent_context.block(session, account, deal, registry, utc_now_naive())
    when = f"{meeting.scheduled_at:%A %d %B %Y, %H:%M} UTC" if meeting.scheduled_at else "not scheduled"
    facts = f"""The meeting: {meeting.title or 'Meeting'} · {meeting.meeting_type or 'type not set'} · {when}{f' · call level {meeting.call_level}' if meeting.call_level else ''}
Account: {account.name if account else 'not linked'}{f' ({account.domain})' if account else ''}

Who's on the invite from their side:
{chr(10).join(people) or '- nobody matched yet'}

{_deal_text(deal)}

{agents}

Earlier meetings:
{chr(10).join(earlier) or '- none'}

{account_claims(research, registry)}

{knowledge or "Beacon's knowledge library has nothing that matches."}"""
    return facts, research


async def copy_context(session: AsyncSession, meeting_id: uuid.UUID, actor: Actor) -> str | None:
    """What our prep would read, as a prompt a rep can take to their own AI (None if the meeting is gone). No AI call, nothing spent."""
    meeting = (await session.execute(select(_meetings).where(_meetings.c.id == meeting_id))).first()
    if meeting is None:
        return None
    facts, _research = await _facts(session, meeting, actor, Registry())
    return notes.pasteable(f"""Today is {utc_now_naive():%A %d %B %Y}. I'm {actor.name}, a rep at Beacon (beacon.li). Help me prepare for this meeting.
Look up each attendee and their company on the web first. Then give me: why they took the meeting, the goal and the one thing \
to learn, who's in the room and who's missing, the pains to test (as questions, not facts), an agenda, discovery questions for \
what we don't know yet (MEDDPICC), a demo talk track, the objections they're likeliest to raise with answers, and what success \
looks like. Use only facts you can point to.

About Beacon:
{await beacon.about(session)}

{facts}""")


async def prepare(sessions: SessionFactory, brief_id: uuid.UUID, meeting_id: uuid.UUID, actor: Actor) -> None:
    """Write the meeting prep for a started brief; a failure is kept on the brief."""
    async with sessions() as session:
        registry = Registry()
        try:
            client = ai.claude_client()
            meeting = (await session.execute(select(_meetings).where(_meetings.c.id == meeting_id))).first()
            if client is None or meeting is None:
                await runs.fail(session, brief_id, "AI isn't set up here." if client is None else "The meeting was deleted.")
                return
            facts, research = await _facts(session, meeting, actor, registry)
            now = utc_now_naive()
            prompt = f"""Today is {now:%A %d %B %Y}. Prepare {actor.name} for this meeting.

{facts}

Research the attendees (and the company, if its research is missing) on the web, then hand in the prep."""
            system = [{"type": "text", "text": SYSTEM},
                      {"type": "text", "text": f"About Beacon (kept up to date by the team's admins)\n{await beacon.about(session)}", "cache_control": {"type": "ephemeral"}}]  # fmt: skip
            tool = agent.hand_in("hand_in_meeting_prep", "Hand in the finished meeting prep, once.", Prep)
            result = await agent.run(client, session, model=get_settings().meeting_prep_model, system=system, prompt=prompt, tool=tool, schema=Prep, registry=registry, feature=FEATURE,
                                     user_id=actor.user_id, searches=10 if research else 14, fetches=4 if research else 6)  # fmt: skip
            if result.brief is None:
                await session.commit()
                await runs.fail(session, brief_id, result.error or "The prep didn't finish.", model=result.model, searches=result.searches, cost=result.cost)
                return
            await runs.finish(session, brief_id, content=content(result.brief, registry), sources=registry.cited(), model=result.model,  # type: ignore[arg-type]
                              searches=result.searches, cost=result.cost)  # fmt: skip
        except Exception:
            log.exception("meeting prep %s failed", brief_id)
            await session.rollback()
            await runs.fail(session, brief_id, "Something went wrong while preparing the meeting; try again.")


def content(prep: Prep, registry: Registry) -> dict[str, Any]:
    def claims(items: list[Claim]) -> list[dict[str, Any]]:
        return [{"text": c.text.strip(), "cites": registry.cite(c.sources)} for c in items if c.text.strip()]

    return {
        "why_they_came": claims([prep.why_they_came]), "goal": prep.goal.strip(), "learn": prep.learn.strip(), "risk": prep.risk.strip(),
        "attendees": [{"name": a.name, "role": a.role, "background": claims(a.background), "told_us": claims(a.told_us), "focus": a.focus,
                       "prospect": (registry.cite([a.prospect]) or [None])[0]} for a in prep.attendees[:ATTENDEES]],
        "missing_roles": prep.missing_roles, "situation": claims(prep.situation),
        "hypotheses": [{"evidence": claims([h.evidence]), "pain": h.pain, "test": h.test} for h in prep.hypotheses[:3]],
        "agenda": [item.model_dump() for item in prep.agenda], "agenda_to_send": prep.agenda_to_send.strip(),
        "discovery": [d.model_dump() for d in prep.discovery[:14]],
        "gaps": [{"dimension": g.dimension, "known": g.known, "ask": g.ask, "cites": registry.cite(g.sources)} for g in prep.gaps],
        "talk_track": prep.talk_track.strip(), "demo": [stop.model_dump() for stop in prep.demo[:3]],
        "objections": [{"they_say": o.they_say, "respond": o.respond, "then_ask": o.then_ask, "cites": registry.cite(o.sources)} for o in prep.objections[:3]],
        "competition": [{"against": b.against, "evidence": b.evidence, "quick_dismiss": b.quick_dismiss, "landmines": b.landmines[:3], "proof": b.proof,
                         "cites": registry.cite(b.sources)} for b in prep.competition[:2]],
        "proof": [{"customer": p.customer, "result": p.result, "cites": registry.cite(p.sources)} for p in prep.proof[:2] if registry.cite(p.sources)],
        "success": prep.success,
    }  # fmt: skip
