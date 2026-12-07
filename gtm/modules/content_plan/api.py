"""Content > Research API (M-2.8). Marketing only: Raghav and the CEO, or the named researcher. Reads stored Search Console rows; nothing is posted, sent or run."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query
from sqlalchemy import select

from pydantic import BaseModel, Field

from gtm.modules.content_plan import access, project, published, research, research_agent, slot_run_now, slots, questions, step_person, topic_sources, trending, trends, tsia, who_shows_up, write_myself
from gtm.modules.content_plan.questions import Questions
from gtm.modules.content_plan.schemas import WebSource
from gtm.modules.content_plan.topic_sources import WebSourcesFound
from gtm.modules.content_plan.trending import Trending
from gtm.modules.content_plan.schemas import ContentPlanAccess, ContentPlanMenu, ContentPlanPeople, ContentPlanPeopleIn, CreateAheadResult, ResearchAuto, ResearchItem, ResearchKeywordsIn, ResearchList, SlotStepDone, ResearchSuggestIn, ResearchTopicIn, SlotAddIn, SlotBrief, SlotItem, SlotList, SlotOptions, SlotPublishIn, SlotRunNowResult
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/content-plan", tags=["content-plan"])


async def _item(session: DbSession, run_id: uuid.UUID) -> ResearchItem:
    found, _ = await research.items(session)
    return next(i for i in found if i.run_id == run_id)


@router.get("/access", response_model=ContentPlanAccess)
async def my_access(session: DbSession, actor: CurrentActor) -> ContentPlanAccess:
    """What this person may open in Content. Anyone signed in may ask; everyone but the named people gets all False."""
    return ContentPlanAccess(**await access.my_access(session, actor))


@router.get("/menu", response_model=ContentPlanMenu)
async def my_menu(session: DbSession, actor: CurrentActor) -> ContentPlanMenu:
    """Which Marketing menu groups this person sees: read only. new_menu is False for everyone but Raghav, the named planner and the named researcher."""
    return ContentPlanMenu(**await access.my_menu(session, actor))


@router.get("/people", response_model=ContentPlanPeople)
async def get_people(session: DbSession, _: access.Admin) -> ContentPlanPeople:
    named = await access.people(session)
    ids = {i for v in named.values() for i in v}
    return ContentPlanPeople(researchers=named["researchers"], planners=named["planners"], names=await research.names_of(session, ids))


@router.put("/people", response_model=ContentPlanPeople)
async def put_people(body: ContentPlanPeopleIn, session: DbSession, _: access.Admin) -> ContentPlanPeople:
    """Name the researcher and the planner by user id. Only active users; nothing is seeded."""
    change = {k: v for k, v in (("researchers", body.researchers), ("planners", body.planners)) if v is not None}
    wanted = {i for v in change.values() for i in v}
    active = set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_(wanted), UserRecord.is_active.is_(True)))).all()) if wanted else set()
    if wanted - active:
        raise Unprocessable("Name only active teammates.")
    named = await access.save_people(session, change)
    ids = {i for v in named.values() for i in v}
    return ContentPlanPeople(researchers=named["researchers"], planners=named["planners"], names=await research.names_of(session, ids))


@router.get("/research", response_model=ResearchList)
async def list_research(session: DbSession, _: access.ResearchReader, channel: str | None = Query(None, max_length=120), state: str | None = Query(None, pattern="^(none|suggested|approved|rejected)$")) -> ResearchList:
    found, channels = await research.items(session, channel=channel, state=state)
    return ResearchList(items=found, channels=channels)


@router.post("/research/{run_id}/suggest", response_model=ResearchItem)
async def suggest_research(run_id: uuid.UUID, body: ResearchSuggestIn, session: DbSession, actor: access.PlanReader) -> ResearchItem:
    """Suggest a keyword set from the stored Search Console queries (impressions and clicks only). Reads rows already synced; no tool is called."""
    await step_person.require_research_run(session, actor, run_id)
    run, _ = await research.slot(session, run_id)
    await research.suggest(session, run, actor.user_id, utc_now_naive(), min_impressions=body.min_impressions, count=body.suggestions, topic=body.topic)
    await session.commit()
    return await _item(session, run_id)


@router.put("/research/{run_id}/keywords", response_model=ResearchItem)
async def edit_research(run_id: uuid.UUID, body: ResearchKeywordsIn, session: DbSession, actor: access.PlanReader) -> ResearchItem:
    await step_person.require_research_run(session, actor, run_id)
    run, _seq = await research.slot(session, run_id)
    await research.edit(session, run, body.keywords, utc_now_naive())
    await session.commit()
    return await _item(session, run_id)


@router.put("/research/{run_id}/topic", response_model=ResearchItem)
async def set_research_topic(run_id: uuid.UUID, body: ResearchTopicIn, session: DbSession, actor: access.PlanReader) -> ResearchItem:
    """Research step 1: the researcher picks a suggested topic or types their own, and keeps the questions to answer. Saved on the slot's brief; nothing is run, paid for or sent."""
    await step_person.require_research_run(session, actor, run_id)
    run, _seq = await research.slot(session, run_id)
    await research.set_topic(session, run, body.topic, body.questions)
    await session.commit()
    return await _item(session, run_id)


@router.post("/research/{run_id}/approve", response_model=ResearchItem)
async def approve_research(run_id: uuid.UUID, session: DbSession, actor: access.PlanReader) -> ResearchItem:
    await step_person.require_research_run(session, actor, run_id)
    run, _seq = await research.slot(session, run_id)
    await research.decide(session, run, actor.user_id, utc_now_naive(), approve=True)
    await slots.after_research(session, run_id)  # a slot whose brief was otherwise complete starts now
    await session.commit()
    return await _item(session, run_id)


@router.post("/research/{run_id}/reject", response_model=ResearchItem)
async def reject_research(run_id: uuid.UUID, session: DbSession, actor: access.PlanReader) -> ResearchItem:
    await step_person.require_research_run(session, actor, run_id)
    run, _seq = await research.slot(session, run_id)
    await research.decide(session, run, actor.user_id, utc_now_naive(), approve=False)
    await session.commit()
    return await _item(session, run_id)


# ---- Content > Plan (M-2.9) ----


@router.post("/slots/create-ahead", response_model=CreateAheadResult)
async def create_slots_ahead(session: DbSession, _: access.Admin) -> CreateAheadResult:
    """Make the empty slots now (the daily runner does it too). Makes run rows only: no piece, no task, no agent run."""
    now = utc_now_naive()
    lines = await slots.create_ahead(session, now.date(), now, first=True)  # a person asked: the first slots of a newly approved channel are made past the start-date / ahead limits (the sweep keeps them)
    await session.commit()
    return CreateAheadResult(created=sum(line["created"] for line in lines), channels=lines)


@router.post("/slots/{run_id}/run-now", response_model=SlotRunNowResult)
async def run_slot_now(run_id: uuid.UUID, session: DbSession, actor: access.PlanReader) -> SlotRunNowResult:
    """Admin only (a test): trigger one new-flow slot at once, whatever its dates, and start its draft the way saving a complete brief does. Every guard stays (agent named, the agent switch and the pay gate for a real agent)."""
    await step_person.require_plan_run(session, actor, run_id)
    slot, message = await slot_run_now.run_now(session, run_id, utc_now_naive().date())
    await session.commit()
    return SlotRunNowResult(slot=slot, message=message)


@router.get("/slots/options", response_model=SlotOptions)
async def slot_options(_: access.PlanReader) -> SlotOptions:
    return slots.options()


@router.get("/slots", response_model=SlotList)
async def list_slots(session: DbSession, actor: access.PlanReader, channel: str | None = Query(None, max_length=120)) -> SlotList:
    return await slots.listing(session, channel=channel, viewer_id=actor.user_id)


@router.post("/slots", response_model=SlotItem)
async def add_slot(body: SlotAddIn, session: DbSession, actor: access.PlanReader) -> SlotItem:
    """Add an unplanned piece: ONE slot by hand for a new-flow channel that is set up and approved, on a working day the person picks. Makes the run row and its step copies only; starts nothing."""
    await step_person.require_plan_channel(session, actor, body.channel)
    now = utc_now_naive()
    item = await slots.add_one(session, body.channel, body.publish_on, now.date(), now, body.topic)
    await session.commit()
    return item


@router.post("/slots/{run_id}/research/run", response_model=SlotItem)
async def run_research_now(run_id: uuid.UUID, session: DbSession, actor: access.PlanReader) -> SlotItem:
    """Run research now: ONE paid Studio run of the Research agent for this slot (the UI asks first). Works whatever 'Research runs by itself' says; every real-call gate still holds (new-flow channel, Live agent mode, the agent switch, a ready slot, the spend cap). Starts no draft."""
    await step_person.require_plan_or_research_run(session, actor, run_id)  # an admin, the person on the slot's plan step, or the one on its research step
    run, _seq = await slots.get(session, run_id)
    await research_agent.start(session, run, utc_now_naive(), person=True)
    await session.commit()
    return await slots.one(session, run_id)


class TrendingIn(BaseModel):
    topic: str | None = Field(None, max_length=200, description="A topic the author typed: search news about it. Empty: the default themes.")


@router.post("/trending", response_model=Trending)
async def find_trending(body: TrendingIn, session: DbSession, _: step_person.PlanningPerson) -> Trending:
    """Find trending topics now (a click, never automatic): a few web searches through Exa, within a daily cap of 50 for the team. Lists what was found; writes no topic and sends nothing."""
    found = await trending.find(session, body.topic, utc_now_naive())
    await session.commit()
    return found


class WebSourcesKeepIn(BaseModel):
    kept: list[str] = Field(default_factory=list, max_length=20, description="The addresses of the saved sources to keep; every other saved source is left out.")


@router.post("/slots/{run_id}/web-sources", response_model=WebSourcesFound)
async def find_web_sources(run_id: uuid.UUID, body: TrendingIn, session: DbSession, actor: access.PlanReader) -> WebSourcesFound:
    """Suggest new topics, step one (a click, never automatic): the top Google results for the slot's topic and a page from each of up to two competitors, kept on the slot for the Research agent. Shared daily cap; nothing is drafted or sent."""
    await step_person.require_plan_or_research_run(session, actor, run_id)  # an admin, the person on the slot's plan step, or the one on its research step
    run, _seq = await slots.get(session, run_id)
    found = await topic_sources.find(session, run, body.topic, utc_now_naive())
    await session.commit()
    return found


@router.put("/slots/{run_id}/web-sources", response_model=list[WebSource])
async def keep_web_sources(run_id: uuid.UUID, body: WebSourcesKeepIn, session: DbSession, actor: access.PlanReader) -> list[WebSource]:
    """Tick or untick the saved sources (manual filtering): the Research agent only gets the kept ones. Never adds a page."""
    await step_person.require_plan_or_research_run(session, actor, run_id)
    run, _seq = await slots.get(session, run_id)
    items = await topic_sources.keep(session, run, body.kept)
    await session.commit()
    return items


@router.get("/slots/{run_id}/tsia", response_model=tsia.TsiaView)
async def get_tsia(run_id: uuid.UUID, session: DbSession, actor: access.PlanReader) -> tsia.TsiaView:
    """The slot's TSIA research: not run, running, done (the findings and ideas, each finding with its kept flag) or failed (why, in plain words)."""
    await step_person.require_plan_or_research_run(session, actor, run_id)
    run, _seq = await slots.get(session, run_id)
    return await tsia.view(session, run, utc_now_naive())


@router.post("/slots/{run_id}/tsia", response_model=tsia.TsiaView)
async def run_tsia(run_id: uuid.UUID, body: TrendingIn, session: DbSession, actor: access.PlanReader) -> tsia.TsiaView:
    """Run TSIA research now (a click, never automatic): ONE paid Studio run of the TSIA agent for the slot's topic, on a small daily limit for the team. The answer arrives later on the slot; nothing is drafted or sent."""
    await step_person.require_plan_or_research_run(session, actor, run_id)
    run, _seq = await slots.get(session, run_id)
    found = await tsia.start(session, run, body.topic, utc_now_naive())
    await session.commit()  # the queued run, so the Studio dispatcher can pick it up
    return found


@router.put("/slots/{run_id}/tsia", response_model=tsia.TsiaView)
async def keep_tsia(run_id: uuid.UUID, body: WebSourcesKeepIn, session: DbSession, actor: access.PlanReader) -> tsia.TsiaView:
    """Tick or untick the TSIA findings (manual filtering): the writer only gets the kept ones. Never adds a page."""
    await step_person.require_plan_or_research_run(session, actor, run_id)
    run, _seq = await slots.get(session, run_id)
    found = await tsia.keep(session, run, body.kept, utc_now_naive())
    await session.commit()
    return found


@router.post("/questions", response_model=Questions)
async def find_questions(body: TrendingIn, session: DbSession, _: step_person.PlanningPerson) -> Questions:
    """Find the long-tail questions people ask about a topic now (a click, never automatic): a few web searches through Exa on the same daily cap as Trending topics. Lists what was found; writes nothing."""
    found = await questions.find(session, body.topic, utc_now_naive())
    await session.commit()
    return found


@router.post("/trends", response_model=trends.Trends)
async def find_trends(body: TrendingIn, session: DbSession, _: step_person.PlanningPerson) -> trends.Trends:
    """Google Trends for a topic now (a click, never automatic): two SerpApi searches on the CRM's own limit of 5 a day for the team. Says whether interest is rising or falling and lists related searches; writes nothing."""
    found = await trends.find(session, body.topic, utc_now_naive())
    await session.commit()
    return found


@router.post("/who-shows-up", response_model=who_shows_up.WhoShowsUp)
async def find_who_shows_up(body: TrendingIn, session: DbSession, _: step_person.PlanningPerson) -> who_shows_up.WhoShowsUp:
    """Who shows up for a topic now (a click, never automatic): a Google and an Exa search, each page marked Beacon, a tracked competitor or other, and the AI answers audit's open gaps that read like the topic. Shared daily cap; writes nothing."""
    found = await who_shows_up.find(session, body.topic, utc_now_naive())
    await session.commit()
    return found


@router.get("/published", response_model=published.Published)
async def published_this_fortnight(session: DbSession, _: access.PlanReader) -> published.Published:
    """What Beacon published in the last two weeks (to repurpose on a LinkedIn slot) and the people who have recorded topics. Read only: nothing is run, drafted, spent or sent."""
    return await published.find(session, utc_now_naive())


@router.get("/research-auto", response_model=ResearchAuto)
async def research_auto(session: DbSession, _: access.Admin) -> ResearchAuto:
    return ResearchAuto(on=await research_agent.auto_on(session))


@router.put("/research-auto", response_model=ResearchAuto)
async def save_research_auto(body: ResearchAuto, session: DbSession, actor: CurrentActor) -> ResearchAuto:
    """The CEO's setting 'Research runs by itself on new slots' (ships OFF): a real, paid run can start without a person pressing anything, so only the CEO turns it on. Turning it off is the CEO's too."""
    from gtm.modules.marketing_plan.access import require_ceo  # noqa: PLC0415

    require_ceo(actor, "Only the CEO decides whether research runs by itself.")
    on = await research_agent.set_auto(session, body.on)
    await session.commit()
    return ResearchAuto(on=on)


@router.post("/slots/{run_id}/write-myself", response_model=SlotItem)
async def write_it_myself(run_id: uuid.UUID, session: DbSession, actor: access.PlanReader) -> SlotItem:
    """Write it myself: start this slot with an empty draft piece for the person, and no agent (nothing is queued, drafted or paid for)."""
    await step_person.require_plan_run(session, actor, run_id)
    now = utc_now_naive()
    item = await write_myself.write(session, run_id, actor.user_id, now.date(), now)
    await session.commit()
    return item


@router.put("/slots/{run_id}/brief", response_model=SlotItem)
async def put_slot_brief(run_id: uuid.UUID, body: SlotBrief, session: DbSession, actor: access.PlanReader) -> SlotItem:
    """Save the brief. A complete one (with its keyword set approved) puts the slot In queue and starts it at once: it opens today with its steps due from the publish date; the paid draft still waits for the runner's switch, the agent switch and the pay gate. An incomplete one leaves it in To plan."""
    await step_person.require_plan_run(session, actor, run_id)
    item = await slots.save_brief(session, run_id, body)
    await session.commit()
    return item


@router.put("/slots/{run_id}/publish-on", response_model=SlotItem)
async def put_slot_publish_on(run_id: uuid.UUID, body: SlotPublishIn, session: DbSession, actor: access.PlanReader) -> SlotItem:
    await step_person.require_plan_run(session, actor, run_id)
    item = await slots.move_date(session, run_id, body.publish_on)
    await session.commit()
    return item


@router.post("/slots/{run_id}/steps/next/done", response_model=SlotItem)
async def post_project_step_done(run_id: uuid.UUID, body: SlotStepDone, session: DbSession, actor: access.PlanReader) -> SlotItem:
    """A PROJECT slot (people steps, no draft): mark its current step done. Only the person the step is on (the approver for an Approval) or a marketing admin; the Launch step needs a launch date. Starts nothing, spends nothing."""
    run, _seq = await slots.get(session, run_id)
    if not project.is_project(run):
        raise Unprocessable("This slot is not a project: it has an agent Draft step.")
    await project.complete(session, run, actor, body.launch_on)
    item = await slots.one(session, run_id)
    await session.commit()
    return item
