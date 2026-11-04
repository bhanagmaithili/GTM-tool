"""Account research: who they are, why now, how Beacon helps, how to approach them, what we've tried and heard, and
whether they fit, every point with the sources behind it.

Claude researches the web (their site, news, job posts, reviews, partners) and gets our own CRM history (emails,
calls, meetings, notes) and Beacon's knowledge as numbered records. The brief comes back through a tool; its claims
cite web pages by URL and records by key, and ``sources.Registry`` keeps only the citations the run actually saw.

The account's own fields (thesis, why now, Beacon angle, about, outbound summary, rep feedback) take the brief's
version only while they're empty or were last written by research: what a person typed is never replaced.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import String, Text, column, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.service import mark_provenance, provenance_of
from gtm.modules.engagement import store as engagement_store
from gtm.modules.engagement.service import LABELS
from gtm.modules.engagement.text import snippet
from gtm.modules.mailboxes import privacy
from gtm.modules.research import agent, beacon, runs
from gtm.modules.research.sources import Registry, Source
from gtm.platform import ai
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.db import SessionFactory
from gtm.platform.types import utc_now_naive
from gtm.platform import workspace

log = logging.getLogger(__name__)

FEATURE = "zippy.research.account"  # counts toward the monthly AI allowance
SOURCE = "research"  # the provenance mark on fields research wrote
NOTES = 14  # CRM records of what reps heard
TOUCHES = 20  # CRM records of what's been tried
EXCERPT = 600

_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("first_name", String), column("last_name", String),
                  column("title", String), column("persona", String), column("seniority", String))  # fmt: skip
_deals = workspace.table("deals", column("id", UUID), column("company_id", UUID), column("name", String), column("stage", String), column("deleted_at"))
_activities = table("activities", column("id", UUID), column("type", String), column("contact_id", UUID), column("deal_id", UUID),
                    column("created_at"), column("content", Text), column("ai_summary", Text), column("email_subject", String), column("metadata", JSONB),
                    column("medium", String), column("created_by_id", UUID), column("email_from", String), column("email_to", Text), column("email_cc", Text),
                    column("email_bcc", Text))  # fmt: skip
_meetings = table("meetings", column("id", UUID), column("company_id", UUID), column("deal_id", UUID), column("title", String),
                  column("scheduled_at"), column("status", String), column("ai_summary", Text), column("raw_notes", Text),
                  column("next_steps", Text), column("what_went_right", Text), column("what_went_wrong", Text), column("is_internal"),
                  column("owner_user_id", UUID), column("synced_by_user_id", UUID), column("attendees", JSONB))  # fmt: skip


# The brief as Claude hands it in. Claims cite: web pages by URL, records by their [key].
class Claim(BaseModel):
    text: str = Field(description="One point in a sentence or two, plain and specific.")
    sources: list[str] = Field(default_factory=list, description="The URLs (as the search results gave them) and record keys this rests on. Empty only for your own reasoning.")


class Signal(BaseModel):
    direction: Literal["for", "against"] = Field(description="For buying from Beacon now, or against.")
    kind: Literal["funding", "hiring", "leadership", "expansion", "launch", "partnership", "acquisition", "implementation", "reviews", "other"]
    # Haiku sometimes leaves the title off a signal against; the detail's first words stand in rather than redo the brief.
    title: str = Field("", description='A few words: "Hiring 6 implementation consultants".')
    detail: str = Field(description="What it is and why it matters for Beacon, one or two sentences.")
    when: str = Field("", description="When, as exactly as the source says (2026-09-14, 2026-09, Q3 2026), or empty.")
    sources: list[str] = Field(default_factory=list)


class Contact(BaseModel):
    role: str = Field(description="The role to reach: VP Professional Services.")
    why: str
    prospect: str = Field("", description="The [crm:prospect:…] key of the prospect we have in that role, or empty.")


class Approach(BaseModel):
    opener: str = Field(description="A first line for a cold email or call, specific to them; no flattery.")
    who_first: list[Contact] = Field(default_factory=list, description="Who to reach first and why, at most three.")
    channels: str = Field("", description="Which channels and sequence, one or two sentences.")
    next_steps: list[str] = Field(default_factory=list, description="Two to four concrete next steps a rep can do this week.")


class Verdict(BaseModel):
    fit: Literal["strong", "possible", "weak", "not_a_fit"]
    score: int = Field(description="ICP fit from 0 to 10.")
    why: list[Claim] = Field(default_factory=list)
    risks: list[Claim] = Field(default_factory=list, description="What could stop a deal: in-house build, a competitor, no budget, too small.")
    confidence: Literal["high", "medium", "low"] = Field(description="How much the evidence supports the read.")


class Brief(BaseModel):
    thesis: Claim = Field(description="Why this account fits Beacon (or doesn't), in one or two sentences.")
    about: list[Claim] = Field(default_factory=list, description="What they do: product, customers, size, funding, where they are. Two to five points.")
    why_now: list[Claim] = Field(default_factory=list, description="What makes now the time, newest first. Empty if you found no trigger.")
    signals: list[Signal] = Field(default_factory=list, description="Buying signals for and against, newest first, at most eight. Each needs a source.")
    beacon_angle: list[Claim] = Field(default_factory=list, description="How Beacon helps them specifically: tie each point to one of their facts and to Beacon's knowledge.")
    implementation: list[Claim] = Field(default_factory=list, description="How their customer implementations run: length, team, partners, what reviews say.")
    competitors: list[Claim] = Field(default_factory=list, description="Who they compete with, and any onboarding or implementation tools they use.")
    approach: Approach
    outbound_summary: list[Claim] = Field(default_factory=list, description="From the CRM records only: what we've tried with them and how they responded. Empty if none.")
    rep_feedback: list[Claim] = Field(default_factory=list, description="From the CRM records only: what reps heard on calls and in meetings. Empty if none.")
    verdict: Verdict


SYSTEM = """You research B2B software companies for Beacon's sales team, so an SDR or AE can act on what you find and check it.

How to research:
- Start from the company's own site and the domain you're given (several companies can share a name: confirm it's them).
- Search for what changes a buying decision, giving each of these its own search and using most of your searches before you write: \
their news from the last three months; new leaders (Customer Success, Professional Services, Implementation, Onboarding, the CEO); \
hiring for implementation, onboarding or professional services; funding, acquisitions, launches and expansion; partners and system \
integrators; and what customers say about implementing their product (G2, Capterra, Reddit, Gartner Peer Insights).
- Read the two to five most useful pages in full with web_fetch: careers pages and job posts, press releases, the about page, reviews.
- Prefer primary sources and reputable press, and recent ones; say when something happened.

How to write it up:
- Every fact cites the pages it comes from by URL, exactly as the search results gave them. A fact you can't source, leave out.
- Never guess. A section you found nothing for stays empty; an empty section is better than a filler one.
- The Beacon angle and the approach are your recommendations: tie each to one of their facts (cite it) and to Beacon's knowledge \
(cite its key) so a rep sees why.
- The outbound summary and rep feedback come only from the CRM records you're given, cited by their keys. Don't invent touches.
- Write like a sharp colleague: short, concrete sentences, no hype, no "In today's fast-paced world".
- When you're done, call hand_in_account_research once with the brief."""


def _who(first: str | None, last: str | None) -> str:
    return " ".join(part for part in (first, last) if part) or "Unnamed prospect"


async def _crm(session: AsyncSession, account: AccountRecord, registry: Registry, now: datetime) -> str:
    """The account as our CRM knows it: its people, deals, what's been tried and what reps heard, each record keyed for citing."""
    # Research is stored on the account, so it's built only from mail and meetings clearly mapped to it (gtm.modules.mailboxes.privacy).
    seen_by = await privacy.for_record(session, account.assigned_to_id, account.sdr_id)
    people = (await session.execute(select(_contacts).where(_contacts.c.company_id == account.id).limit(60))).all()
    names = {p.id: _who(p.first_name, p.last_name) for p in people}
    lines = ["Prospects we have there:"]
    for p in people:
        key = f"crm:prospect:{p.id}"
        registry.add(Source(key, "crm", f"{names[p.id]}{f', {p.title}' if p.title else ''}", ref={"type": "prospect", "id": str(p.id)}))
        lines.append(f"- [{key}] {names[p.id]} · {p.title or 'no title'}{f' · {p.persona}' if p.persona else ''}")
    if not people:
        lines.append("- none yet")
    deals = (await session.execute(select(_deals).where(_deals.c.company_id == account.id, _deals.c.deleted_at.is_(None)))).all()
    if deals:
        lines.append("Deals:")
        for d in deals:
            key = f"crm:deal:{d.id}"
            registry.add(Source(key, "crm", f"Deal: {d.name}", ref={"type": "deal", "id": str(d.id)}))
            lines.append(f"- [{key}] {d.name} · stage {d.stage}")

    found = await engagement_store.account(session, account.id, now)
    # One record can be two events (our dial and their pickup of the same call): list it once, with who took part.
    touches, sides = [], {}
    for e in found.events:
        record = e.activity_id or e.meeting_id
        if e.at > now or not record:
            continue
        if record not in sides:
            if len(touches) == TOUCHES:
                continue
            touches.append(e)
            sides[record] = set()
        sides[record].add(e.side)
    ids = [e.activity_id for e in touches if e.activity_id]
    a = _activities
    if ids:
        kept = privacy.emails_seen(a, seen_by)  # an email the owner isn't on counts as a touch, but nothing it says is read
        for row in (await session.execute(select(a.c.id, a.c.email_subject, a.c.ai_summary, a.c.content).where(a.c.id.in_(ids), kept))).all():
            found.said[row.id] = next((s for s in (snippet(row.ai_summary), snippet(row.email_subject), snippet(row.content)) if s), "")
    lines.append("What's been tried and how they responded (newest first):")
    for e in touches:
        record = e.activity_id or e.meeting_id
        kind = "meeting" if e.meeting_id and not e.activity_id else "activity"
        key = f"crm:{kind}:{record}"
        person = next((names[p] for p in e.persons if p in names), None)
        said = found.said.get(record) or ""
        title = f"{LABELS.get(e.kind, e.kind)}{f' · {person}' if person else ''} · {e.at:%d %b %Y}"
        ref = {"type": "meeting", "id": str(e.meeting_id)} if kind == "meeting" else (
            {"type": "prospect", "id": str(e.contact_id)} if e.contact_id else {"type": "account", "id": str(account.id)})  # fmt: skip
        registry.add(Source(key, "crm", title, ref=ref))
        side = "Both sides" if len(sides[record]) > 1 else "Us" if e.side == "rep" else "Them"
        lines.append(f"- [{key}] {side}: {title}{f' — {said}' if said else ''}")
    if not touches:
        lines.append("- nothing yet")

    live = select(_deals.c.id).where(_deals.c.company_id == account.id, _deals.c.deleted_at.is_(None))
    people_ids = select(_contacts.c.id).where(_contacts.c.company_id == account.id)
    notes = (await session.execute(
        select(a).where(a.c.type.in_(("call", "note", "transcript", "meeting")), or_(a.c.contact_id.in_(people_ids), a.c.deal_id.in_(live)),
                        or_(a.c.content.is_not(None), a.c.ai_summary.is_not(None)))
        .order_by(a.c.created_at.desc()).limit(NOTES)
    )).all()  # fmt: skip
    m = _meetings
    held = (await session.execute(
        select(m).where(or_(m.c.company_id == account.id, m.c.deal_id.in_(live)), m.c.is_internal.is_not(True), m.c.scheduled_at <= now, privacy.meetings_seen(m, seen_by),
                        or_(m.c.ai_summary.is_not(None), m.c.raw_notes.is_not(None), m.c.next_steps.is_not(None)))
        .order_by(m.c.scheduled_at.desc()).limit(6)
    )).all()  # fmt: skip
    lines.append("What reps heard (call notes, meeting notes and summaries):")
    for row in notes:
        key = f"crm:activity:{row.id}"
        title = f"{row.type.title()} note{f' · {names[row.contact_id]}' if row.contact_id in names else ''} · {row.created_at:%d %b %Y}"
        registry.add(Source(key, "crm", title, ref={"type": "prospect", "id": str(row.contact_id)} if row.contact_id else {"type": "account", "id": str(account.id)}))
        text = " ".join(str(row.ai_summary or row.content or "").split())[:EXCERPT]
        lines.append(f"- [{key}] {title}: {text}")
    for row in held:
        key = f"crm:meeting:{row.id}"
        title = f"Meeting: {row.title or 'Meeting'} · {row.scheduled_at:%d %b %Y}"
        registry.add(Source(key, "crm", title, ref={"type": "meeting", "id": str(row.id)}))
        parts = [row.ai_summary, row.raw_notes, f"Next steps: {row.next_steps}" if row.next_steps else None,
                 f"Went well: {row.what_went_right}" if row.what_went_right else None, f"Went badly: {row.what_went_wrong}" if row.what_went_wrong else None]  # fmt: skip
        lines.append(f"- [{key}] {title}: {' '.join(' '.join(str(p).split()) for p in parts if p)[:EXCERPT]}")
    if not notes and not held:
        lines.append("- nothing recorded yet")
    return "\n".join(lines)


def _facts(account: AccountRecord) -> str:
    fields = [("Name", account.name), ("Domain", account.domain), ("Other domains", ", ".join(account.additional_domains or []) or None),
              ("Industry", account.industry), ("Vertical", account.vertical), ("Employees", account.employee_count),
              ("Headquarters", account.headquarters), ("Funding stage", account.funding_stage), ("Tech stack", account.tech_stack)]  # fmt: skip
    return "\n".join(f"{label}: {value}" for label, value in fields if value not in (None, "", []))


def _cite(claims: list[Claim], registry: Registry) -> list[dict[str, Any]]:
    return [{"text": claim.text.strip(), "cites": registry.cite(claim.sources)} for claim in claims if claim.text.strip()]


def content(brief: Brief, registry: Registry) -> dict[str, Any]:
    """The brief as stored: claims with the numbers of their sources; signals no source backs are dropped."""
    signals = []
    for signal in brief.signals:
        cites = registry.cite(signal.sources)
        if cites:
            title = signal.title.strip() or " ".join(signal.detail.split(". ")[0].split()[:8]).rstrip(".")
            signals.append({**signal.model_dump(exclude={"sources"}), "title": title, "cites": cites})
    approach = brief.approach
    return {
        "thesis": _cite([brief.thesis], registry)[:1],
        "about": _cite(brief.about, registry),
        "why_now": _cite(brief.why_now, registry),
        "signals": signals,
        "beacon_angle": _cite(brief.beacon_angle, registry),
        "implementation": _cite(brief.implementation, registry),
        "competitors": _cite(brief.competitors, registry),
        "approach": {
            "opener": approach.opener.strip(), "channels": approach.channels.strip(),
            "next_steps": [step.strip() for step in approach.next_steps if step.strip()][:4],
            "who_first": [{"role": c.role, "why": c.why, "prospect": (registry.cite([c.prospect]) or [None])[0]} for c in approach.who_first[:3]],
        },  # fmt: skip
        "outbound_summary": _cite(brief.outbound_summary, registry),
        "rep_feedback": _cite(brief.rep_feedback, registry),
        "verdict": {
            "fit": brief.verdict.fit, "score": max(0, min(10, brief.verdict.score)), "confidence": brief.verdict.confidence,
            "why": _cite(brief.verdict.why, registry), "risks": _cite(brief.verdict.risks, registry),
        },  # fmt: skip
    }


def _prose(claims: list[dict[str, Any]], bullets: bool) -> str:
    texts = [claim["text"] for claim in claims]
    return "\n".join(f"• {text}" for text in texts) if bullets and len(texts) > 1 else " ".join(texts)


# Account field -> (brief section, as bullets).
FIELDS = {"account_thesis": ("thesis", False), "description": ("about", False), "why_now": ("why_now", True),
          "beacon_angle": ("beacon_angle", True), "outbound_summary": ("outbound_summary", True), "rep_feedback": ("rep_feedback", True)}  # fmt: skip


def field_values(stored: dict[str, Any]) -> dict[str, str]:
    """What the brief would put in each account field."""
    return {name: text for name, (section, bullets) in FIELDS.items() if (text := _prose(stored.get(section) or [], bullets))}


async def _mirror(session: AsyncSession, account: AccountRecord, stored: dict[str, Any], by: uuid.UUID | None) -> list[str]:
    """Fill the account's fields from the brief where they're empty or research wrote them last; returns what changed."""
    marks = provenance_of(account)
    changed = []
    for name, text in field_values(stored).items():
        current = (getattr(account, name) or "").strip()
        if current == text or (current and (marks.get(name) is None or marks[name].source != SOURCE)):
            continue
        setattr(account, name, text)
        changed.append(name)
    if changed:
        if by:
            await bind_actor(session, by)
        mark_provenance(account, changed, SOURCE, by)
        account.updated_at = utc_now_naive()
    return changed


def prompt(account: AccountRecord, crm: str, knowledge: str, now: datetime) -> str:
    return f"""Today is {now:%d %B %Y}. Research this account for Beacon.

The account, as our CRM has it:
{_facts(account)}

{crm}

{knowledge or "Beacon's knowledge library has nothing that matches this account."}

Research them on the web now, then hand in the brief. Cite web pages by URL and CRM or knowledge records by their key in brackets \
(without the brackets)."""


async def research(sessions: SessionFactory, brief_id: uuid.UUID, account_id: uuid.UUID, actor: Actor) -> None:
    """Run the research for a started brief, store it and fill the account's fields; a failure is kept on the brief."""
    async with sessions() as session:
        registry = Registry()
        try:
            client = ai.claude_client()
            account = await session.get(AccountRecord, account_id)
            if client is None or account is None:
                await runs.fail(session, brief_id, "AI isn't set up here." if client is None else "The account was deleted.")
                return
            now = utc_now_naive()
            crm = await _crm(session, account, registry, now)
            topics = [f"{account.industry or ''} implementation onboarding case study", f"{account.name} {account.vertical or account.industry or ''}",
                      "competitors in-house build objection", "pricing ROI time to value"]  # fmt: skip
            knowledge = await beacon.library(session, actor, topics, registry)
            system = [{"type": "text", "text": SYSTEM},
                      {"type": "text", "text": f"About Beacon (kept up to date by the team's admins)\n{await beacon.about(session)}", "cache_control": {"type": "ephemeral"}}]  # fmt: skip
            tool = agent.hand_in("hand_in_account_research", "Hand in the finished account research brief, once.", Brief)
            result = await agent.run(client, session, model=get_settings().research_model, system=system, prompt=prompt(account, crm, knowledge, now), tool=tool, schema=Brief,
                                     registry=registry, feature=FEATURE, user_id=actor.user_id)  # fmt: skip
            if result.brief is None:
                await session.commit()  # keep the logged calls
                await runs.fail(session, brief_id, result.error or "The research didn't finish.", model=result.model, searches=result.searches, cost=result.cost)
                return
            stored = content(result.brief, registry)  # type: ignore[arg-type]
            stored["fields_written"] = await _mirror(session, account, stored, actor.user_id)
            await runs.finish(session, brief_id, content=stored, sources=registry.cited(), model=result.model, searches=result.searches, cost=result.cost)
        except Exception:  # a background job: keep the reason on the brief rather than lose it
            log.exception("account research %s failed", brief_id)
            await session.rollback()
            await runs.fail(session, brief_id, "Something went wrong while researching; try again.")
