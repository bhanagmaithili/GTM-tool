"""Call prep: what a rep needs in the two minutes before dialing, for a first call or for one that picks up a conversation.

It builds on what we already know (the account's research, the person's record, every earlier call, email and meeting
with them, Beacon's knowledge and battlecards) and searches the web briefly for the person. A first call gets an
opener, the problem to lead with, talking points with proof, questions, the objections they'll likely raise with
answers, battle cards and the ask. A follow-up starts from what they said last time, what was promised and what's
still open. Every fact cites its source; a brief goes stale when there's a new touch, so the next call starts fresh.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.context import service as context_service
from gtm.modules.engagement import store as engagement_store
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.research import agent, beacon, history, notes, runs
from gtm.modules.research.account import Claim
from gtm.modules.research.models import ResearchBrief
from gtm.modules.research.sources import Registry, Source
from gtm.platform import ai
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.db import SessionFactory
from gtm.platform.types import utc_now_naive

log = logging.getLogger(__name__)

FEATURE = "zippy.prep.call"
FRESH_FOR = timedelta(days=14)
WORKBOOK = ("tenure_role", "tenure_company", "career_arc", "linkedin_activity", "primary_messaging_angle", "personalization_hook")


class Point(BaseModel):
    point: str = Field(description="What to say, in a sentence they could read aloud.")
    why_them: str = Field("", description="Why it lands for this person and company.")
    proof: str = Field("", description="A customer or number from Beacon's knowledge that backs it; never made up.")
    sources: list[str] = Field(default_factory=list)


class Question(BaseModel):
    ask: str = Field(description="The question, short and open.")
    kind: Literal["poke", "qualify", "discovery"] = Field(description="poke: makes them doubt how they do it today; qualify: fit or timing.")


class Objection(BaseModel):
    they_say: str = Field(description="The objection in their words.")
    respond: str = Field(description="One line: agree, then reframe.")
    then_ask: str = Field("", description="The question that keeps them talking.")
    sources: list[str] = Field(default_factory=list)


class BattleCard(BaseModel):
    against: str = Field(description="What we're up against: building it in-house, a competitor or a tool they use.")
    evidence: str = Field("", description="Why we think they'd raise it (cite it).")
    quick_dismiss: str = Field(description="One factual sentence that takes the air out of it.")
    landmines: list[str] = Field(default_factory=list, description="Two questions they should put to that alternative.")
    proof: str = Field("", description="A customer or number that backs us, from Beacon's knowledge.")
    sources: list[str] = Field(default_factory=list)


class Commitment(BaseModel):
    who: Literal["us", "them"]
    what: str
    status: Literal["done", "open", "overdue"]
    sources: list[str] = Field(default_factory=list)


class LastTime(BaseModel):
    when: str = Field(description='When and how we last spoke: "Call on 14 Oct with Ana".')
    their_words: list[Claim] = Field(default_factory=list, description="Up to three things they said, in their own words where the record has them.")
    commitments: list[Commitment] = Field(default_factory=list, description="What each side promised, and whether it's done or overdue.")
    open_loops: list[str] = Field(default_factory=list, description="Unanswered questions and unresolved objections, old ones included.")
    changed: list[Claim] = Field(default_factory=list, description="What's new since: replies, news, a job change, someone new on email. Empty if nothing.")


class Prep(BaseModel):
    call_type: Literal["first", "follow_up"]
    glance: Claim = Field(description="At most 15 words: name, title, time in the role, and one dated trigger. Sourced.")
    goal: str = Field(description="One sentence: what this call has to achieve; for a follow-up, the one gap to close.")
    opener: str = Field(description="At most 35 words, word for word.")
    problem: str = Field(description='At most 45 words: two or three pains their peers have, one sentence on the outcome, then "Do any of those land?"')
    questions: list[Question] = Field(default_factory=list, description="Two for a first call (one poke, one qualify); up to four for a follow-up.")
    objections: list[Objection] = Field(default_factory=list, description="The three most likely on this call.")
    ask: str = Field(description="The next step to ask for, with a reason that's about them; book it on the call.")
    guardrails: list[Claim] = Field(default_factory=list, description="Only when true: already a customer, an open deal, opted out, said no before.")
    last_time: LastTime | None = Field(None, description="Only for a follow-up call.")
    talking_points: list[Point] = Field(default_factory=list, description="Up to three, for when they want more.")
    battle_cards: list[BattleCard] = Field(default_factory=list, description="At most two.")
    voicemail: str = Field("", description="About 20 seconds, if they don't pick up.")


SYSTEM = """You prepare Beacon's reps for phone calls. A rep skims your prep before a calling session and glances at it when \
the call connects, so the core has to work in 120 words; the rest sits behind "more".

Facts and suggestions:
- Every fact about the person or company cites its source: URLs from your searches, CRM record keys, Beacon knowledge keys. No source, \
no claim. Never invent a headcount, a funding round, a tenure or anything else about the person.
- What you don't know becomes a question for the rep to ask, never a guess.
- Pains, proof and competitor claims come from Beacon's knowledge; adapt them to this person, never invent a customer or a number.
- If a line could appear in another account's prep, cut it.

The core:
- Glance: at most 15 words. Name, title, time in role, one dated trigger.
- Opener: at most 35 words. With real peer context (a customer in their segment, someone they know), "Have you heard the name Beacon \
tossed around?"; otherwise permission-based and honest that it's a cold call, then the reason for the call. A follow-up opens with a \
one-line recap of last time and "is that still accurate?".
- Problem: at most 45 words. Two or three pains their peers have, in their words; one sentence on the outcome; "Do any of those land?"
- Questions: a first call gets two, one that makes them doubt how they do it today and one that qualifies. A follow-up gets up to four, \
aimed at the gap to close.
- Objections: the three most likely on this call. Most are dismissive ("not interested", "send me something"), then situational \
(budget, timing), then "we already have something". One line each: agree, reframe, ask.
- Ask: a specific next step with a reason that's about them; for a first call, a 30-minute meeting with an AE in the next one or two \
weeks, booked while they're on the phone.
- Guardrails: only what's true and matters (already a customer, an open deal, opted out, said no before).

A follow-up call starts from last time: when and with whom, up to three things they said in their own words (cite the call, email or \
meeting), each side's commitments marked done or overdue, open loops, and what's changed since. "Nothing new" is a fine answer.

More, for when they want it: up to three talking points with proof, at most two battle cards (building it in-house whenever that's \
plausible, and any competitor or tool they use: a quick dismiss, two landmine questions, proof), and a 20-second voicemail.

Plain words a rep can read aloud. When you're done, call hand_in_call_prep once."""


def account_claims(brief: ResearchBrief | None, registry: Registry) -> str:
    """The account's latest research as text the prep can cite, its sources carried over by key."""
    if brief is None or not brief.content:
        return "No research on the account yet: search briefly for the company too."
    numbers = {}
    for source in brief.sources or []:
        registry.add(Source(source["key"], source["kind"], source["title"], source.get("url"), source.get("published"), source.get("ref") or {}))
        numbers[source["n"]] = source["key"]

    def lines(section: str) -> list[str]:
        return [f"- {c['text']} {' '.join(f'[{numbers[n]}]' for n in c.get('cites', []) if n in numbers)}" for c in brief.content.get(section) or []]

    parts = [("Why they fit", "thesis"), ("Why now", "why_now"), ("Beacon angle", "beacon_angle"), ("Competitors and tools", "competitors"),
             ("Their implementations", "implementation"), ("What we've tried", "outbound_summary"), ("What reps heard", "rep_feedback")]  # fmt: skip
    text = [f"The account's research ({brief.finished_at:%d %b %Y}; cite these sources by the keys in brackets):"]
    for label, section in parts:
        found = lines(section)
        if found:
            text += [f"{label}:", *found]
    signals = [f"- {s['title']} ({s.get('when') or 'undated'}) {' '.join(f'[{numbers[n]}]' for n in s.get('cites', []) if n in numbers)}"
               for s in brief.content.get("signals") or []]  # fmt: skip
    if signals:
        text += ["Signals:", *signals]
    verdict = brief.content.get("verdict") or {}
    if verdict:
        text.append(f"Fit: {verdict.get('fit')} ({verdict.get('score')}/10)")
    return "\n".join(text)


def _person(prospect: ProspectRecord, account: AccountRecord | None) -> str:
    data = prospect.enrichment_data if isinstance(prospect.enrichment_data, dict) else {}
    workbook = data.get("workbook") if isinstance(data.get("workbook"), dict) else {}
    facts = [("Name", prospect.name), ("Title", prospect.title), ("Seniority", prospect.seniority), ("Buying role", prospect.buying_role),
             ("Why prospecting picked them", prospect.why_this_person), ("Evidence of their role", prospect.evidence_url),
             ("Company", account.name if account else None), ("Domain", account.domain if account else None), ("LinkedIn", prospect.linkedin_url),
             ("Time zone", prospect.timezone), ("Do not contact", prospect.do_not_contact_reason or "Yes" if prospect.do_not_contact else None),
             ("What their campaign history came to", prospect.history_outcome), ("In email cool-down until", prospect.cooldown_until),
             ("Older conversation starter, possibly out of date", prospect.conversation_starter),
             ("Older personalization notes, possibly out of date", prospect.personalization_notes)]  # fmt: skip
    facts += [(key.replace("_", " ").capitalize(), workbook.get(key)) for key in WORKBOOK]
    return "\n".join(f"{label}: {value}" for label, value in facts if value)


def agents_context(context: dict[str, Any] | None, registry: Registry) -> str:
    """What the agents have found since (spec 27): the Sourcing Qualifier's research, the last 90 days of signals, events,
    what reps said at stage changes and why campaigns were paused, each keyed for citing."""
    if context is None:
        return ""

    def keyed(kind: str, index: Any, title: str, url: str | None = None) -> str:
        source = Source(f"crm:{kind}:{index}", "crm", title, url)
        registry.add(source)
        return f"[{source.key}]"

    parts: list[str] = []
    account = context["account"] or {}
    research = account.get("research_summary") or {}
    if research:
        key = keyed("sourcing", account["company_id"], f"Sourcing research on {account['name']}")
        parts += [f"Sourcing research on the account {key}:", *(f"- {name.replace('_', ' ')}: {value}" for name, value in research.items())]
    if context["signals"]:
        parts += ["Signals in the last 90 days:", *(f"- {row['type'] or row['source']}: {row['detail']} ({row['date'] or row['seen_at']}) {keyed('signal', index, row['detail'] or row['source'], row['source_url'])}" for index, row in enumerate(context["signals"][:10]))]
    if context["events"]:
        parts += ["Events they're at:", *(f"- {row['name']} {row['edition_year'] or ''} {row['role'] or ''} {keyed('event', index, row['name'], row['source_url'])}" for index, row in enumerate(context["events"][:5]))]
    if context["stage_notes"]:
        parts += [f"What reps said at stage changes {keyed('stage_notes', account['company_id'], 'Stage notes')}:", *(f"- {note}" for note in context["stage_notes"][:5])]
    if context["pauses"]:
        parts += [f"Why campaigns were paused {keyed('pauses', context['contact']['contact_id'], 'Campaign pauses')}:", *(f"- {pause}" for pause in context["pauses"][:5])]
    return "\n".join(parts)


def content(prep: Prep, registry: Registry) -> dict[str, Any]:
    def claims(items: list[Claim]) -> list[dict[str, Any]]:
        return [{"text": c.text.strip(), "cites": registry.cite(c.sources)} for c in items if c.text.strip()]

    last = prep.last_time if prep.call_type == "follow_up" else None
    return {
        "call_type": prep.call_type, "glance": claims([prep.glance]), "goal": prep.goal.strip(), "opener": prep.opener.strip(),
        "problem": prep.problem.strip(), "questions": [q.model_dump() for q in prep.questions if q.ask.strip()][:4],
        "objections": [{"they_say": o.they_say, "respond": o.respond, "then_ask": o.then_ask, "cites": registry.cite(o.sources)} for o in prep.objections[:3]],
        "ask": prep.ask.strip(), "guardrails": claims(prep.guardrails),
        "last_time": {
            "when": last.when, "their_words": claims(last.their_words[:3]), "open_loops": [q.strip() for q in last.open_loops if q.strip()],
            "commitments": [{"who": c.who, "what": c.what, "status": c.status, "cites": registry.cite(c.sources)} for c in last.commitments],
            "changed": claims(last.changed),
        } if last else None,
        "talking_points": [{"point": p.point, "why_them": p.why_them, "proof": p.proof, "cites": registry.cite(p.sources)} for p in prep.talking_points[:3]],
        "battle_cards": [{"against": b.against, "evidence": b.evidence, "quick_dismiss": b.quick_dismiss, "landmines": b.landmines[:3], "proof": b.proof,
                          "cites": registry.cite(b.sources)} for b in prep.battle_cards[:2]],
        "voicemail": prep.voicemail.strip(),
    }  # fmt: skip


async def last_heard(session: AsyncSession, prospect_id: uuid.UUID, now: datetime) -> datetime | None:
    """When they last did something (replied, picked up, called, met us): what a prep has to be rewritten for.
    Our own dials and emails since don't change what to say, so a day of power dialling doesn't rewrite it each time."""
    found = await engagement_store.prospect(session, prospect_id, now)
    return max((event.at for event in found.events if event.side == "client" and event.counts and event.at <= now), default=None)


def fresh(brief: ResearchBrief | None, heard: datetime | None) -> bool:
    """A prep holds until they do something new, or for two weeks."""
    if brief is None or brief.status != "ready" or brief.created_at is None:
        return False
    made = brief.created_at.astimezone(timezone.utc).replace(tzinfo=None)
    return utc_now_naive() - made < FRESH_FOR and (heard is None or heard <= made)


async def _facts(session: AsyncSession, prospect: ProspectRecord, actor: Actor, registry: Registry) -> tuple[str, ResearchBrief | None, Any]:
    """What we know going into the call: the person, the account's research, everything we've had with them, and Beacon's
    knowledge and battlecards, each record keyed for citing. Also the account's research and the history, for the prompt."""
    account = await session.get(AccountRecord, prospect.company_id) if prospect.company_id else None
    research = await runs.latest(session, "account", ready=True, account_id=account.id) if account else None
    past = await history.for_prospect(session, prospect.id, prospect.email, registry)
    mentions = [c.get("text", "") for c in (research.content or {}).get("competitors", [])] if research else []
    topics = [f"cold call {prospect.buying_role or prospect.title or ''}", "objection handling not interested bad timing", "build vs buy in-house",
              f"case study {account.industry if account else ''} implementation", "discovery questions professional services"]  # fmt: skip
    knowledge = "\n\n".join(part for part in (await beacon.library(session, actor, topics, registry),
                                              await beacon.battlecards(session, registry, mentions)) if part)  # fmt: skip
    fresh = agents_context(await context_service.for_contact(session, prospect.id, utc_now_naive()), registry)
    facts = f"""The person, as our CRM has them:
{_person(prospect, account)}

{fresh or "The agents have nothing new on this account yet."}

{account_claims(research, registry)}

Everything we've had with them, newest first (cite by the keys in brackets):
{past.listing()}

{knowledge or "Beacon's knowledge library has nothing that matches."}"""
    return facts, research, past


async def copy_context(session: AsyncSession, prospect_id: uuid.UUID, actor: Actor) -> str | None:
    """What our prep would read, as a prompt a rep can take to their own AI (None if the prospect is gone). No AI call, nothing spent."""
    prospect = await session.get(ProspectRecord, prospect_id)
    if prospect is None:
        return None
    facts, _research, past = await _facts(session, prospect, actor, Registry())
    follow_up = " Start from where our last conversation left off: what they said and what we promised." if past.spoken else ""
    return notes.pasteable(f"""Today is {utc_now_naive():%A %d %B %Y}. I'm {actor.name}, a rep at Beacon (beacon.li). Help me prepare for call number {past.calls + 1} with \
{prospect.name or 'this person'}{f', {prospect.title}' if prospect.title else ''}.{follow_up}
Look them and their company up on the web first. Then give me, short enough to read before I dial: who they are in one line, \
an opener, the problem to lead with, two discovery questions, the three objections they're likeliest to raise with an answer to \
each, and the ask to close on. Use only facts you can point to.

About Beacon:
{await beacon.about(session)}

{facts}""")


async def prepare(sessions: SessionFactory, brief_id: uuid.UUID, prospect_id: uuid.UUID, actor: Actor) -> None:
    """Write the call prep for a started brief; a failure is kept on the brief."""
    async with sessions() as session:
        registry = Registry()
        try:
            client = ai.claude_client()
            prospect = await session.get(ProspectRecord, prospect_id)
            if client is None or prospect is None:
                await runs.fail(session, brief_id, "AI isn't set up here." if client is None else "The prospect was deleted.")
                return
            facts, research, past = await _facts(session, prospect, actor, registry)
            now = utc_now_naive()
            kind = "follow_up" if past.spoken else "first"
            local = f"Their local time zone: {prospect.timezone}." if prospect.timezone else ""
            prompt = f"""Today is {now:%A %d %B %Y}. Prepare {actor.name} for call number {past.calls + 1} with this person \
({past.conversations} picked up so far; treat it as a {kind.replace('_', '-')} call). {local}

{facts}

Search the web briefly for this person (role, how long they've been there, background, recent posts or talks), then hand in the prep."""
            system = [{"type": "text", "text": SYSTEM},
                      {"type": "text", "text": f"About Beacon (kept up to date by the team's admins)\n{await beacon.about(session)}", "cache_control": {"type": "ephemeral"}}]  # fmt: skip
            tool = agent.hand_in("hand_in_call_prep", "Hand in the finished call prep, once.", Prep)
            result = await agent.run(client, session, model=get_settings().call_prep_model, system=system, prompt=prompt, tool=tool, schema=Prep, registry=registry, feature=FEATURE,
                                     user_id=actor.user_id, searches=4 if research else 8, fetches=2 if research else 4, effort="medium")  # fmt: skip
            if result.brief is None:
                await session.commit()
                await runs.fail(session, brief_id, result.error or "The prep didn't finish.", model=result.model, searches=result.searches, cost=result.cost)
                return
            stored = content(result.brief, registry)  # type: ignore[arg-type]
            stored["call_number"], stored["conversations"] = past.calls + 1, past.conversations + past.replies + past.meetings
            await runs.finish(session, brief_id, content=stored, sources=registry.cited(), model=result.model, searches=result.searches, cost=result.cost)
        except Exception:
            log.exception("call prep %s failed", brief_id)
            await session.rollback()
            await runs.fail(session, brief_id, "Something went wrong while preparing the call; try again.")
