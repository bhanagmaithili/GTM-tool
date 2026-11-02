"""Zippy's tools for records and lists: the same queries the pages run, trimmed to what the model needs."""
from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.modules.accounts import service as accounts
from gtm.modules.accounts.repo import AccountFilters
from gtm.modules.assistant import lookup
from gtm.modules.assistant.toolkit import Tool, ToolContext, Verbatim
from gtm.modules.dealcycle import views as deal_cycle
from gtm.modules.dealcycle.vocabulary import OPEN
from gtm.modules.deals import board, files, record
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.filters import DealFilters
from gtm.modules.intent import alerts as intent_alerts
from gtm.modules.meetings import api as meetings
from gtm.modules.prospects import intel
from gtm.modules.prospects import service as prospects
from gtm.modules.prospects.repo import ProspectFilters
from gtm.modules.timeline import api as timeline
from gtm.platform.pagination import PageParams
from gtm.platform.types import utc_now_naive

Kind = Literal["account", "prospect", "deal", "meeting"]


def _name(person: Any) -> str | None:
    return getattr(person, "name", None) if person else None


def _clip(text: str | None, size: int) -> str | None:
    if not text:
        return None
    text = text.strip()
    return text if len(text) <= size else text[:size].rstrip() + "…"


async def _events(page_items: list[Any], ctx: ToolContext, size: int = 220) -> list[dict[str, Any]]:
    return [
        {"at": e.occurred_at, "kind": e.kind, "title": e.title, "by": _name(e.actor), "text": _clip(e.body, size),
         "deal": e.deal.name if e.deal else None, "prospect": e.prospect.name if e.prospect else None}
        for e in page_items
    ]  # fmt: skip


# ── Find ──────────────────────────────────────────────────────────────────────


class FindParams(BaseModel):
    query: str = Field(min_length=2, max_length=120, description="A company, person, deal or meeting name; a domain or an email.")
    types: list[Kind] = Field(default_factory=list, description="Limit to these record types; empty searches all.")


async def find_records(ctx: ToolContext, p: FindParams) -> dict[str, Any]:
    want = set(p.types) or {"account", "prospect", "deal", "meeting"}
    found: dict[str, Any] = {}
    if "account" in want:
        page = await accounts.list_accounts(ctx.session, AccountFilters(q=p.query), "recent", PageParams(limit=5, offset=0))
        found["accounts"] = [{"name": a.name, "url": ctx.ref("account", a.id, a.name), "domain": a.domain, "status": a.account_status,
                              "ae": _name(a.owner), "sdr": _name(a.sdr)} for a in page.items]  # fmt: skip
    if "prospect" in want:
        page = await prospects.list_prospects(ctx.session, ProspectFilters(q=p.query, origin="all"), "recent", PageParams(limit=5, offset=0))
        found["prospects"] = [{"name": x.name, "url": ctx.ref("prospect", x.id, x.name), "title": x.title,
                               "account": x.account.name if x.account else None, "status": x.status} for x in page.items]  # fmt: skip
    if "deal" in want:
        deals = await board.board(ctx.session, DealFilters(q=p.query), ctx.tz)
        found["deals"] = [_deal_row(ctx, d, await deal_stages.load(ctx.session)) for d in deals.items[:5]]
    if "meeting" in want:
        result = await meetings.list_meetings(ctx.session, ctx.actor, view="past", scope="team", rep=None, q=p.query, meeting_type=[], level=[],
                                              prep=None, source=[], internal="include", hidden="exclude", limit=5, offset=0)  # fmt: skip
        upcoming = await meetings.list_meetings(ctx.session, ctx.actor, view="upcoming", scope="team", rep=None, q=p.query, meeting_type=[], level=[],
                                                prep=None, source=[], internal="include", hidden="exclude", limit=3, offset=0)  # fmt: skip
        found["meetings"] = [_meeting_row(ctx, m) for m in [*upcoming.items, *result.items]]
    return found or {"note": "Nothing matched."}


# ── Deals ─────────────────────────────────────────────────────────────────────


def _deal_row(ctx: ToolContext, d: Any, settings: Any) -> dict[str, Any]:
    return {
        "name": d.name, "url": ctx.ref("deal", d.id, d.name), "account": d.account.name if d.account else None, "stage": settings.label(d.stage),
        "value": d.value, "currency": d.currency, "ae": _name(d.owner), "sdr": _name(d.sdr), "date_of_meeting": d.close_date_est, "close_date": d.close_date,
        "days_in_stage": d.days_in_stage, "over_stage_limit": d.stalled or None, "next_step": _clip(d.next_step, 160), "next_step_due": d.next_step_due_at,
        "last_touch": d.engagement.last_touch_at if d.engagement else None, "forecast": d.forecast_category, "meddpicc": d.meddpicc_score,
        "engagement": f"{d.engagement.label}: {d.engagement.reason}" if d.engagement else None,
    }  # fmt: skip


class DealListParams(BaseModel):
    owner: str = Field("me", description='"me", "anyone", or a teammate\'s name: deals where they are the AE or the SDR.')
    stages: list[str] = Field(default_factory=list, description="Stage names or ids; empty means every open stage.")
    include_closed: bool = Field(False, description="Include won, lost and other closed deals.")
    needs_attention: bool = Field(False, description="No next step, an overdue one, no contact, or no touch in 14 days.")
    over_stage_limit: bool = Field(False, description="Longer in its stage than the limit set for it.")
    closing: Literal["overdue", "this_week", "next_30", "missing"] | None = Field(None, description="Filter by date of meeting.")
    quiet_for: Literal["7d", "14d", "30d", "none"] | None = Field(None, description="No touch for 7+, 14+, 30+ days, or never touched.")
    query: str | None = Field(None, description="Deal or account name.")
    sort: Literal["value", "close", "stage_age", "quiet"] = "value"
    limit: int = Field(20, ge=1, le=50)


async def list_deals(ctx: ToolContext, p: DealListParams) -> dict[str, Any]:
    who = await lookup.person(ctx.session, ctx.actor.user_id, p.owner)
    settings = await deal_stages.load(ctx.session)
    wanted = await lookup.stages(ctx.session, p.stages)
    filters = DealFilters(q=p.query, stages=wanted, close=(p.closing,) if p.closing else (), activity=(p.quiet_for,) if p.quiet_for else (),
                          needs_attention=p.needs_attention, stalled=p.over_stage_limit)  # fmt: skip
    items = (await board.board(ctx.session, filters, ctx.tz)).items
    if who is not None:
        items = [d for d in items if (d.owner and d.owner.id == who) or (d.sdr and d.sdr.id == who)]
    if not p.include_closed and not wanted:
        items = [d for d in items if d.stage not in settings.closed_ids]
    keys = {
        "value": lambda d: -(d.value or 0),
        "close": lambda d: str(d.close_date or "9999"),
        "stage_age": lambda d: -(d.days_in_stage or 0),
        "quiet": lambda d: str((d.engagement.last_touch_at if d.engagement else None) or ""),
    }
    items = sorted(items, key=keys[p.sort])
    totals: dict[str, float] = {}
    for d in items:
        totals[d.currency or "USD"] = totals.get(d.currency or "USD", 0) + (d.value or 0)
    return {"count": len(items), "total_value": totals, "deals": [_deal_row(ctx, d, settings) for d in items[: p.limit]]}


class DealParams(BaseModel):
    deal_id: uuid.UUID


def _gaps(assessment: dict[str, Any]) -> list[str]:
    """The gaps the agent wrote, without its scores: the deal's own MEDDPICC levels stay the only ones Zippy sees."""
    scored = assessment.get("meddpicc")
    return [f"{key.replace('_', ' ')}: {item['gap']}" for key, item in scored.items() if isinstance(item, dict) and item.get("gap")] if isinstance(scored, dict) else []


async def _deal_assistant(ctx: ToolContext, deal_id: uuid.UUID) -> dict[str, Any]:
    """The Deal cycle tab's own read, so Zippy can't contradict it. Results drop empty values, so what's unwritten is named."""
    view = await deal_cycle.deal_view(ctx.session, ctx.actor, deal_id, utc_now_naive())
    assessment = view.assessment or {}
    learned, gaps = assessment.get("learned"), _gaps(assessment)
    return {
        "note": view.note, "note_at": view.note_at, "learned": learned, "gaps": gaps, "assessed_at": view.assessed_at, "highlights": view.highlights, "brief_at": view.brief_at,
        "open_commitments": [{"who": c.owner, "side": c.owner_side, "text": c.text, "due": c.due_at, "overdue": c.overdue or None} for c in view.commitments if c.status == OPEN] or "None on record.",
        "not_written_yet": [label for label, value in (("deal note", view.note), ("what was learned", learned), ("gaps", gaps), ("brief highlights", view.highlights)) if not value],
    }  # fmt: skip


async def _high_intent_alert(ctx: ToolContext, deal_id: uuid.UUID) -> dict[str, Any] | str:
    alert = await intent_alerts.newest_open(ctx.session, deal_id, utc_now_naive().date())
    if alert is None:
        return "None open."
    return {"title": alert.title, "kind": alert.kind, "why_now": alert.why_now, "next_step": alert.suggested_next_step, "raised": alert.created_at}


async def get_deal(ctx: ToolContext, p: DealParams) -> dict[str, Any]:
    d = await record.get_deal(ctx.session, p.deal_id)
    settings = await deal_stages.load(ctx.session)
    events = await timeline.get_deal_timeline(p.deal_id, ctx.session, ctx.actor, cursor=None, limit=12)
    threads = await files.email_threads(ctx.session, p.deal_id)
    docs = await files.documents(ctx.session, p.deal_id)
    out = d.model_dump(mode="json", exclude={"seller", "client", "journey", "external_source"})
    out.update(
        url=ctx.ref("deal", d.id, d.name), stage=settings.label(d.stage), stage_id=d.stage, owner=_name(d.owner), sdr=_name(d.sdr),
        account={"name": d.account.name, "url": ctx.ref("account", d.account.id, d.account.name)} if d.account else None,
        stakeholders=[{**s.model_dump(mode="json", include={"name", "title", "role", "email"}), "url": ctx.ref("prospect", s.id, s.name)}
                      for s in d.stakeholders],
        recent=await _events(events.items, ctx),
        email_threads=[{"subject": t.subject, "latest": t.latest_at, "messages": len(t.messages)} for t in threads[:6]],
        documents=[doc.filename for doc in docs[:10]],
    )  # fmt: skip
    # First, as a long result is cut from the end.
    return {"deal_assistant": await _deal_assistant(ctx, p.deal_id), "high_intent_alert": await _high_intent_alert(ctx, p.deal_id), **out}


# ── Accounts and prospects ────────────────────────────────────────────────────


class AccountParams(BaseModel):
    account_id: uuid.UUID


async def get_account(ctx: ToolContext, p: AccountParams) -> dict[str, Any]:
    # Read only: the page's read would create the account's Zippy ID and commit, ending this tool's savepoint.
    a = await accounts.get_account(ctx.session, p.account_id)
    people = await prospects.list_prospects(ctx.session, ProspectFilters(account_id=p.account_id, origin="all"), "touched", PageParams(limit=15, offset=0))
    deals = await board.board(ctx.session, DealFilters(account_id=p.account_id), ctx.tz)
    events = await timeline.get_account_timeline(p.account_id, ctx.session, ctx.actor, cursor=None, limit=10)
    settings = await deal_stages.load(ctx.session)
    out = a.model_dump(mode="json", exclude={"version", "provenance", "domain_unresolved", "additional_domains", "created_by_name"})
    out.update(
        url=ctx.ref("account", a.id, a.name), ae=_name(a.owner), sdr=_name(a.sdr), owner=None,
        prospects=[{"name": x.name, "url": ctx.ref("prospect", x.id, x.name), "title": x.title, "persona": x.persona, "status": x.status,
                    "last_touch": x.last_touch_at} for x in people.items],
        prospect_total=people.total, deals=[_deal_row(ctx, d, settings) for d in deals.items], recent=await _events(events.items, ctx),
    )  # fmt: skip
    return out


class ProspectParams(BaseModel):
    prospect_id: uuid.UUID


async def get_prospect(ctx: ToolContext, p: ProspectParams) -> dict[str, Any]:
    x = await prospects.get_prospect(ctx.session, p.prospect_id)
    events = await timeline.get_prospect_timeline(p.prospect_id, ctx.session, ctx.actor, cursor=None, limit=12)
    # persona is the old keyword guess, and lane, opens and verified come from before the agents. buying_role and email_sendable say it now.
    out = x.model_dump(mode="json", exclude={"version", "provenance", "domain_mismatch", "additional_phones", "first_name", "last_name", "persona", "outreach_lane", "email_opens", "email_verified", "instantly_status", "conversation_starter", "talking_points", "personalization_notes"})
    out.update(
        url=ctx.ref("prospect", x.id, x.name), ae=_name(x.owner), sdr=_name(x.sdr), owner=None,
        account={"name": x.account.name, "url": ctx.ref("account", x.account.id, x.account.name)} if x.account else None,
        recent=await _events(events.items, ctx),
        agents_on_the_account=(await intel.for_prospect(ctx.session, await prospects.load(ctx.session, x.id), utc_now_naive())).model_dump(mode="json"),
        older_research_may_be_out_of_date={"opener": x.conversation_starter, "talking_points": x.talking_points, "notes": x.personalization_notes},
    )  # fmt: skip
    return out


class AccountListParams(BaseModel):
    owner: str = Field("me", description='"me", "anyone", or a teammate\'s name (the account\'s AE or SDR).')
    statuses: list[str] = Field(default_factory=list, description="Account statuses (values from the Accounts page).")
    intent: list[Literal["hot", "warm", "cold"]] = Field(default_factory=list, description="Recotap intent level.")
    touched: Literal["never", "quiet", "recent"] | None = Field(None, description="Team touches: never, none lately, or recent.")
    query: str | None = None
    sort: Literal["recent", "icp_desc", "intent_desc", "touched_asc", "touched_desc"] = "recent"
    limit: int = Field(20, ge=1, le=50)


async def list_accounts(ctx: ToolContext, p: AccountListParams) -> dict[str, Any]:
    who = await lookup.person(ctx.session, ctx.actor.user_id, p.owner)
    filters = AccountFilters(q=p.query, mine_for=who, statuses=tuple(p.statuses), intent=tuple(p.intent), touched=p.touched)
    page = await accounts.list_accounts(ctx.session, filters, p.sort, PageParams(limit=p.limit, offset=0))
    return {"count": page.total, "accounts": [
        {"name": a.name, "url": ctx.ref("account", a.id, a.name), "status": a.account_status, "icp": a.icp_tier, "intent": a.intent,
         "journey": a.journey_stage, "prospects": a.prospect_count, "last_touch": a.last_touch_at, "ae": _name(a.owner), "sdr": _name(a.sdr),
         "industry": a.industry, "employees": a.employee_count}
        for a in page.items]}  # fmt: skip


class ProspectListParams(BaseModel):
    owner: str = Field("me", description='"me", "anyone", or a teammate\'s name (AE or SDR on the prospect).')
    statuses: list[str] = Field(default_factory=list, description="Prospect statuses.")
    followup: Literal["today", "overdue", "week"] | None = Field(None, description="Follow-ups due.")
    never_called: bool = False
    sequence_statuses: list[str] = Field(default_factory=list)
    account_id: uuid.UUID | None = None
    query: str | None = None
    origin: Literal["sales", "marketing", "all"] = "all"
    sort: Literal["recent", "touched", "followup", "company_asc"] = "recent"
    limit: int = Field(20, ge=1, le=50)


async def list_prospects(ctx: ToolContext, p: ProspectListParams) -> dict[str, Any]:
    who = await lookup.person(ctx.session, ctx.actor.user_id, p.owner)
    filters = ProspectFilters(q=p.query, owner_ids=(str(who),) if who else (), statuses=tuple(p.statuses), followup=p.followup,
                              calls="never" if p.never_called else None, sequence_statuses=tuple(p.sequence_statuses), account_id=p.account_id,
                              origin=None if p.origin == "sales" else p.origin, tz=ctx.tz)  # fmt: skip
    page = await prospects.list_prospects(ctx.session, filters, p.sort, PageParams(limit=p.limit, offset=0))
    return {"count": page.total, "prospects": [
        {"name": x.name, "url": ctx.ref("prospect", x.id, x.name), "title": x.title, "account": x.account.name if x.account else None,
         "status": x.status, "persona": x.persona, "sequence": x.sequence_status, "last_call": x.call_disposition, "calls": x.calls,
         "last_touch": x.last_touch_at, "followup": x.next_followup_at, "timezone": x.timezone, "has_phone": bool(x.phone)}
        for x in page.items]}  # fmt: skip


# ── Meetings ──────────────────────────────────────────────────────────────────


def _meeting_row(ctx: ToolContext, m: Any) -> dict[str, Any]:
    return {"title": m.title, "url": ctx.ref("meeting", m.id, m.title), "at": m.scheduled_at, "status": m.status, "level": m.call_level,
            "account": m.account.name if m.account else None, "deal": m.deal.name if m.deal else None, "rep": _name(m.rep),
            "their_side": [a.name for a in m.attendees_preview], "recording": m.has_recording or None}  # fmt: skip


class MeetingListParams(BaseModel):
    view: Literal["upcoming", "needs_outcome", "past"] = "upcoming"
    scope: Literal["mine", "team"] = "mine"
    query: str | None = Field(None, description="Title, account or attendee.")
    limit: int = Field(10, ge=1, le=40)


async def list_meetings(ctx: ToolContext, p: MeetingListParams) -> dict[str, Any]:
    result = await meetings.list_meetings(ctx.session, ctx.actor, view=p.view, scope=p.scope, rep=None, q=p.query, meeting_type=[], level=[],
                                          prep=None, source=[], internal="exclude", hidden="exclude", limit=p.limit, offset=0)  # fmt: skip
    return {"count": result.total, "meetings": [_meeting_row(ctx, m) for m in result.items]}


class MeetingParams(BaseModel):
    meeting_id: uuid.UUID
    include_transcript: bool = Field(False, description="Add the recording's transcript (long: only when the question needs exact words).")


async def get_meeting(ctx: ToolContext, p: MeetingParams) -> dict[str, Any]:
    m = await meetings.get_meeting(p.meeting_id, ctx.session, ctx.actor)
    recording = dict(m.recording or {})
    transcript = recording.pop("transcript", None)
    out = m.model_dump(mode="json", exclude={"recording", "account_research", "research", "join_url", "manually_linked", "attendees_preview"})
    out.update(
        url=ctx.ref("meeting", m.id, m.title), rep=_name(m.rep), sdr=_name(m.sdr),
        account={"name": m.account.name, "url": ctx.ref("account", m.account.id, m.account.name)} if m.account else None,
        deal={"name": m.deal.name, "url": ctx.ref("deal", m.deal.id, m.deal.name)} if m.deal else None,
        recording=recording or None, brief=_clip(m.brief, 2500), story=_clip(m.story, 1500),
        transcript=Verbatim(_clip(str(transcript), 12000)) if p.include_transcript and transcript else ("available" if transcript else None),
    )  # fmt: skip
    return out


TOOLS = [
    Tool("find_records", "Find accounts, prospects, deals and meetings by name, domain, email or title. Call this first whenever the "
         "user names a company, person, deal or meeting you don't have a link for.", FindParams, find_records, "Searching the CRM",
         lambda p: f"Searched for “{p.query}”"),
    Tool("list_deals", "List deals with the pipeline's own filters (owner, stage, over its stage limit, needing attention, closing window, quiet). Use for "
         "pipeline questions about many deals.", DealListParams, list_deals, "Looking at deals", lambda p: "Looked at deals"),
    Tool("get_deal", "Everything about one deal: what the agents wrote (deal note, what was learned, gaps, open commitments, brief highlights, "
         "the open High intent alert), stage, value, close date, next step, MEDDPICC with evidence, stakeholders, recent activity, email threads "
         "and documents. Use before advising on, summarising or changing a deal.", DealParams, get_deal,
         "Reading a deal", lambda p: "Read the deal"),
    Tool("get_account", "Everything about one account: firmographics, status, owners, intent and journey, research, its prospects, "
         "deals and recent activity.", AccountParams, get_account, "Reading an account", lambda p: "Read the account"),
    Tool("get_prospect", "Everything about one prospect: title, status, buying role, why prospecting picked them, whether campaigns can email them, calls and dispositions, "
         "follow-up, what the agents say about the account, older research and recent touches.", ProspectParams, get_prospect, "Reading a prospect", lambda p: "Read the prospect"),
    Tool("list_accounts", "List accounts by owner, status, intent or how recently the team touched them.", AccountListParams, list_accounts,
         "Looking at accounts", lambda p: "Looked at accounts"),
    Tool("list_prospects", "List prospects by owner, status, follow-up due, never called, sequence status or account.", ProspectListParams,
         list_prospects, "Looking at prospects", lambda p: "Looked at prospects"),
    Tool("list_meetings", "List meetings: upcoming, past, or past ones still missing an outcome; mine or the team's.", MeetingListParams,
         list_meetings, "Looking at meetings", lambda p: "Looked at meetings"),
    Tool("get_meeting", "One meeting: attendees, level, the prep brief, the outcome and notes, and what tl;dv captured (highlights, "
         "action items, risks, follow-up draft). Ask for the transcript only when exact words matter.", MeetingParams, get_meeting,
         "Reading a meeting", lambda p: "Read the meeting"),
]
