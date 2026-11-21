"""The meetings behind a number in the two meeting columns: the same filter of the same pass (``outreach_meetings.in_kind``), newest meeting first."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import drill, outreach_meetings
from gtm.modules.analytics.drill_links import allowed
from gtm.modules.analytics.facts import deal_facts
from gtm.modules.analytics.journey_tables import accounts, users
from gtm.modules.analytics.meeting_schemas import OutreachMeeting, OutreachMeetings
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.analytics.window import Window
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden


async def rows(session: AsyncSession, actor: Actor, user_id: uuid.UUID | None, window: Window, kind: str, whole_team: bool = False) -> OutreachMeetings:
    """Own-only roles get their own meetings only (``allowed``); Partnerships has no such list (it keeps its own meeting rule)."""
    if whole_team and not actor.can("view_team_scorecards"):
        raise Forbidden("Only admins and the Head of Sales see the whole team's scorecard.")
    who = actor.user_id if whole_team else allowed(actor, user_id)
    if workspace.current() != workspace.SALES:
        return OutreachMeetings(total=0, meetings=[])
    stages = await load_stages(session)
    facts = await deal_facts(session, stages, reps=[], geographies=set())
    loaded = await outreach_meetings.load(session, window, facts, stages)
    if whole_team:
        found = outreach_meetings.team(loaded, window, kind)
    else:
        person = await drill.who(session, who)
        found = [f for f in outreach_meetings.mine(loaded, window, who, person.role) if outreach_meetings.in_kind(f, window, kind)]
    names = dict((await session.execute(select(users.c.id, users.c.name))).all())
    companies = dict((await session.execute(select(accounts.c.id, accounts.c.name).where(accounts.c.id.in_({f.company_id for f in found})))).all()) if found else {}
    deal_name = {fact.id: fact.name for fact in facts}
    found.sort(key=lambda f: f.at, reverse=True)
    return OutreachMeetings(total=len(found), meetings=[
        OutreachMeeting(
            id=f.meeting_id, title=f.title, account=companies.get(f.company_id), account_id=f.company_id, meeting_at=f.at, booked_at=f.booked_at, type=f.type, status=f.status, deal_id=f.deal_id, deal=deal_name.get(f.deal_id),
            touch=f"{outreach_meetings.OUTBOUND.get(f.touch, f.touch)} on {f.touch_at:%d %b %Y}" + (f" by {names.get(f.touch_by)}" if f.touch_by and names.get(f.touch_by) else ""), ae=names.get(f.ae), sdr=names.get(f.sdr),
        )
        for f in found
    ])  # fmt: skip
