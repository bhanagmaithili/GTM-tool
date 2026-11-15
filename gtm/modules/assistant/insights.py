"""Zippy's tools for the day, the timeline, the numbers and the team."""
from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.modules.analytics import api as analytics
from gtm.modules.assistant import lookup
from gtm.modules.assistant.toolkit import Tool, ToolContext
from gtm.modules.library import service as library
from gtm.modules.marketing import api as marketing
from gtm.modules.myday import api as myday
from gtm.modules.tasks import api as tasks
from gtm.modules.team import api as team
from gtm.modules.timeline import api as timeline
from gtm.platform import knowledge, workspace
from gtm.platform.errors import Forbidden


class DayParams(BaseModel):
    person: str = Field("me", description='"me", or (admins only) a teammate\'s name to see their day.')


async def my_day(ctx: ToolContext, p: DayParams) -> Any:
    who = await lookup.person(ctx.session, ctx.actor.user_id, p.person) or ctx.actor.user_id
    if who != ctx.actor.user_id and not ctx.actor.is_admin:
        raise Forbidden("Only admins can open someone else's day.")
    return await myday.get_my_day(ctx.session, ctx.actor, tz=ctx.tz, person=None if who == ctx.actor.user_id else who)


class TaskParams(BaseModel):
    scope: Literal["mine", "delegated", "team"] = Field("mine", description="Assigned to me, given by me to others, or everyone's.")
    person: str | None = Field(None, description="With scope team: one teammate's tasks, by name.")
    status: Literal["open", "done"] = "open"
    query: str | None = None


async def list_tasks(ctx: ToolContext, p: TaskParams) -> Any:
    who = await lookup.person(ctx.session, ctx.actor.user_id, p.person) if p.person else None
    return await tasks.get_task_queue(ctx.session, ctx.actor, scope=p.scope, status=p.status, kind=None, entity_type=None, assignee=who, q=p.query,
                                      tz=ctx.tz, limit=40, offset=0)  # fmt: skip


class TimelineParams(BaseModel):
    record_type: Literal["account", "prospect", "deal"]
    record_id: uuid.UUID
    limit: int = Field(20, ge=1, le=40)
    before: str | None = Field(None, description="The next_cursor from a previous page, to go further back.")


async def get_timeline(ctx: ToolContext, p: TimelineParams) -> dict[str, Any]:
    read = {"account": timeline.get_account_timeline, "prospect": timeline.get_prospect_timeline, "deal": timeline.get_deal_timeline}[p.record_type]
    page = await read(p.record_id, ctx.session, ctx.actor, cursor=p.before, limit=p.limit)
    return {
        "events": [{"at": e.occurred_at, "kind": e.kind, "title": e.title, "by": e.actor.name if e.actor else None, "text": e.body,
                    "deal": e.deal.name if e.deal else None, "prospect": e.prospect.name if e.prospect else None} for e in page.items],
        "next_cursor": page.next_cursor,
    }  # fmt: skip


class PipelineParams(BaseModel):
    report: Literal["forecast", "risks", "movement", "outcomes"] = Field(
        description="forecast: won + open deals closing in a period by category, AE and stage. risks: open deals stuck, overdue, "
        "undated, untouched or pushed, with reasons. movement: what changed in the window (new, advanced, won, lost, pushed, "
        "amounts). outcomes: new pipeline, wins, losses, win rate, cycle and won value vs the previous window, by source and AE."
    )
    window_days: int = Field(7, ge=1, le=730, description="movement and outcomes: the last N days.")
    period: Literal["week", "month", "quarter"] = Field("quarter", description="forecast: the calendar period.")
    offset: int = Field(0, ge=-4, le=4, description="forecast: 0 this period, 1 next, -1 last.")
    owners: list[str] = Field(default_factory=list, description="Limit to these AEs (names); empty means the whole team.")
    geography: list[Literal["America", "Rest of the World"]] = Field(default_factory=list)


async def pipeline_report(ctx: ToolContext, p: PipelineParams) -> Any:
    reps = [r for r in [await lookup.person(ctx.session, ctx.actor.user_id, name) for name in p.owners] if r]
    scope = await analytics.scope(ctx.session, ctx.actor, window_days=p.window_days, from_date=None, to_date=None, rep_id=reps, geography=list(p.geography))
    if p.report == "forecast":
        return await analytics.get_analytics_forecast(ctx.session, scope, period=p.period, offset=p.offset)
    return await {"risks": analytics.get_analytics_risks, "movement": analytics.get_analytics_movement, "outcomes": analytics.get_analytics_outcomes}[
        p.report
    ](ctx.session, scope)


class MarketingParams(BaseModel):
    days: int = Field(30, ge=0, le=730, description="Leads added in the last N days; 0 for all time.")


async def marketing_report(ctx: ToolContext, p: MarketingParams) -> Any:
    return await marketing.get_marketing_summary(ctx.session, ctx.actor, days=p.days)


class NoParams(BaseModel):
    pass


async def list_team(ctx: ToolContext, _p: NoParams) -> Any:
    return [{"id": m.id, "name": m.name, "role": m.role} for m in await team.list_team_members(ctx.session, ctx.actor)]


class KnowledgeParams(BaseModel):
    query: str = Field(min_length=3, max_length=300, description="What to look for, in plain words.")
    limit: int = Field(6, ge=1, le=10)


async def search_drive(ctx: ToolContext, p: KnowledgeParams) -> Any:
    hits = await knowledge.search(p.query, ctx.actor.user_id, p.limit)
    return {"results": [{"file": h.file, "url": h.url, "text": h.text, "score": h.score} for h in hits] or "Nothing relevant in the Drive folders."}


class LibraryParams(BaseModel):
    query: str | None = Field(None, max_length=200, description="Words to match in titles, descriptions and tags: a competitor, a topic, a persona.")
    stage: str | None = Field(None, max_length=60, description="A pipeline stage, by name or id: content meant for deals at that stage.")
    for_customer: bool = Field(False, description="True when the content goes to a customer: leaves internal items out.")
    limit: int = Field(8, ge=1, le=20)


async def search_library(ctx: ToolContext, p: LibraryParams) -> Any:
    if workspace.current(ctx.session) != workspace.SALES:
        here = workspace.LABELS.get(workspace.current(ctx.session), "This workspace")
        return {"items": [], "note": f"{here} has no library of its own yet, and the Data room is Sales collateral. Say so, and don't offer Sales material as {here}'s."}
    stage = (await lookup.stages(ctx.session, [p.stage]) or [None])[0] if p.stage else None
    items = await library.search(ctx.session, query=p.query, stage=stage, for_customer=p.for_customer, limit=p.limit)
    labels = {option.value: option.label for option in await library.categories(ctx.session)}
    return {"items": [{"title": i.title, "url": i.url, "kind": i.kind, "category": labels.get(i.category, i.category), "description": i.description,
                       "internal": i.internal, "tags": i.tags} for i in items] or "Nothing in the Data room matches."}  # fmt: skip


TOOLS = [
    Tool("my_day", "Someone's day: tasks due and overdue, today's meetings, follow-ups, replies, new leads and deals needing attention. "
         "Use for 'what should I do today' and planning.", DayParams, my_day, "Looking at the day", lambda p: "Looked at the day"),
    Tool("list_tasks", "Open or done tasks: mine, ones I gave others, or the team's (one person's).", TaskParams, list_tasks,
         "Looking at tasks", lambda p: "Looked at tasks"),
    Tool("get_timeline", "A record's activity, newest first: emails with their text, calls with dispositions, meetings, notes, stage moves. "
         "Use for what was said or done, and page back with next_cursor.", TimelineParams, get_timeline, "Reading the activity",
         lambda p: "Read the activity"),
    Tool("pipeline_report", "The team's pipeline numbers, the same as Sales Analytics: forecast, risks, movement or outcomes. Use for "
         "pipeline reviews, forecast and win-rate questions. Rep activity counts (calls, emails) live in Sales Analytics → Team.",
         PipelineParams, pipeline_report, "Checking the pipeline numbers", lambda p: f"Checked the {p.report}"),
    Tool("marketing_report", "Marketing's inbound numbers, the same as Marketing Inbound: leads added, pickup time, the funnel to won, "
         "channels and pipeline.", MarketingParams, marketing_report, "Checking inbound", lambda p: "Checked inbound"),
    Tool("list_team", "Who is on the team, with roles. Use to resolve a first name to a person.", NoParams, list_team, "Checking the team",
         lambda p: "Checked the team"),
    Tool("search_drive", "Search the team's Google Drive knowledge (the workspace folder and the person's own): decks, battlecards, "
         "security answers, case studies, pricing guides. Use for product, competitor and collateral questions; link the file you used.",
         KnowledgeParams, search_drive, "Searching Drive", lambda p: f"Searched Drive for “{p.query}”"),
    Tool("search_library", "The Data room's items as filed, by deal stage: its collections (Decks and Collaterals, Demo Videos, the Knowledge "
         "Pool, Post POC Documents, Client Impact Videos) and single files. What's inside them, each deck, doc and video with its link, is in "
         "search_knowledge: search that first. Items marked internal never go to a customer: set for_customer when drafting to one.", LibraryParams, search_library, "Searching the Data room",
         lambda p: f"Searched the Data room for “{p.query}”" if p.query else "Searched the Data room"),
]
