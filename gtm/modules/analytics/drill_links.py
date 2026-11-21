"""The accounts, people, deals, calls and emails behind a figure on My numbers, for the list pages to show.

A link carries the measure, whose it is and the period; this works out the ids with ``drill.ids_for``, the rule the page's own count
uses, so the page a click opens lists exactly what the number counts. Someone else's figures are for those who may see every scorecard.
"""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import drill
from gtm.modules.analytics.partner_mine import partner_account_ids
from gtm.modules.analytics import reach as reach_rules
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.analytics.window import Window, analytics_settings, resolve, zone_for
from gtm.modules.plan.activity_rows import CAP, QuotaActivityRows, page, raws_of
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable


# Per workspace, the accounts its figures are limited to (Sales: none, the workspace filter does it). One entry to add for another workspace.
WITHIN: dict[str, Callable[[AsyncSession], Awaitable[set[uuid.UUID]]]] = {workspace.PARTNER: partner_account_ids}


def allowed(actor: Actor, user_id: uuid.UUID | None) -> uuid.UUID:
    """Your own figures; anyone else's need the right to see every scorecard."""
    if user_id is not None and user_id != actor.user_id and not actor.can("view_team_scorecards"):
        raise Forbidden("Only admins and the Head of Sales see other people's scorecards.")
    return user_id or actor.user_id


async def window_of(session: AsyncSession, days: int, from_date: date | None, to_date: date | None, tz: str | None = None) -> Window:
    return resolve(days, from_date, to_date, zone_for(await analytics_settings(session), tz))


async def drilled_ids(session: AsyncSession, actor: Actor, key: str, kind: drill.Kind, user_id: uuid.UUID | None, days: int, from_date: date | None, to_date: date | None, tz: str | None = None) -> frozenset[uuid.UUID]:
    """The ids of one measure of My numbers for a person, for the page of this kind (accounts, people or deals)."""
    if drill.KINDS.get(key) != kind:
        raise Unprocessable(f"{key} is not a list of {kind}.")
    if key.startswith("team_"):
        if not actor.can("view_team_scorecards"):
            raise Forbidden("Only admins and the Head of Sales see the whole team's scorecard.")
        return frozenset(await drill.ids_for(session, key, await window_of(session, days, from_date, to_date, tz), await load_stages(session), me=actor.user_id, role=""))
    who = allowed(actor, user_id)
    person = await drill.who(session, who)
    window = await window_of(session, days, from_date, to_date, tz)
    return frozenset(await drill.ids_for(session, key, window, await load_stages(session), me=who, role=person.role))


async def activity_rows(session: AsyncSession, actor: Actor, kind: drill.ActivityKind, user_id: uuid.UUID | None, window: Window, *, connected: bool = False, tone: drill.Tone | None = None, q: str | None = None,
                        channel: str | None = None, offset: int = 0, limit: int = CAP) -> QuotaActivityRows:  # fmt: skip
    who = allowed(actor, user_id)
    # Partnerships counts the work at its own partner accounts only (My numbers: ``partner_mine``): its lists read the same set, so a figure is its list there too.
    visible = WITHIN.get(workspace.current(session))
    found = await drill.events(session, kind, window, await load_stages(session), me=who, connected=connected, tone=tone, within=await visible(session) if visible else None)
    raws = await raws_of(session, found)
    return await page(session, raws, q=q, channel=channel, offset=offset, limit=limit)


async def team_activity_rows(session: AsyncSession, actor: Actor, kind: drill.ActivityKind, window: Window, *, connected: bool = False, tone: drill.Tone | None = None, q: str | None = None,
                             channel: str | None = None, offset: int = 0, limit: int = CAP) -> QuotaActivityRows:  # fmt: skip
    """The team line's lists (R4.8): the same lines as every rep's list put together, plus the touches nobody's number holds. The line's number is ``all_total``."""
    if not actor.can("view_team_scorecards"):
        raise Forbidden("Only admins and the Head of Sales see the whole team's scorecard.")
    found = await drill.events(session, kind, window, await load_stages(session), me=None, connected=connected, tone=tone)
    return await page(session, await raws_of(session, found), q=q, channel=channel, offset=offset, limit=limit)


# The lines a rep's own touches are: replies and bounces are what came back, so they are no part of the Unassigned touches figure.
_TOUCHES = frozenset({"call", "email", "linkedin_connect", "linkedin_message"})


async def unassigned_rows(session: AsyncSession, actor: Actor, window: Window, geographies: set[str], *, q: str | None = None, channel: str | None = None, offset: int = 0, limit: int = CAP) -> QuotaActivityRows:
    """The calls, emails and LinkedIn touches nobody's number holds, newest first: the Activity tab's Unassigned figure is this list's length."""
    if not actor.can("view_team_scorecards"):
        raise Forbidden("Only admins and the Head of Sales see the touches nobody owns.")
    work = (await drill_reach(session, window, geographies)).by_rep.get(None)
    found = sorted((event for event in (work.events if work else []) if event.channel in _TOUCHES), key=lambda event: event.at, reverse=True)
    raws = await raws_of(session, found)
    return await page(session, raws, q=q, channel=channel, offset=offset, limit=limit)


async def drill_reach(session: AsyncSession, window: Window, geographies: set[str]):
    return await reach_rules.load(session, window.start, window.end, await load_stages(session), geographies, keep_unassigned=True)


async def optional_ids(session: AsyncSession, actor: Actor, kind: drill.Kind, key: str | None, user_id: uuid.UUID | None, days: int, from_date: date | None, to_date: date | None, tz: str | None = None) -> frozenset[uuid.UUID] | None:
    """For a list page's filters: None without a ``drill`` link, else the ids it names (an empty set lists nothing)."""
    return await drilled_ids(session, actor, key, kind, user_id, days, from_date, to_date, tz) if key else None
