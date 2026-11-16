"""Share kit: who may do what, each person's tracked link, the click tallies by team, and the post to the named Chat space. Nothing here sends on its own."""
from __future__ import annotations

import uuid
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import google_chat
from gtm.modules.marketing_assets import links
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import ChatSpaceRecord
from gtm.modules.share_kit.models import ShareClickRecord as Click
from gtm.modules.share_kit.models import ShareKitItemRecord as Item
from gtm.modules.share_kit.schemas import ItemTally, ShareKitItem, ShareKitSummary, TeamCount
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

SPACE_KEY = "share_kit_chat_space"  # in the workspace settings: the NAME of a Chat space from Settings > Notifications (never an id or address)
TEAM_LABELS = {"ae": "Account executives", "sdr": "SDRs", "marketing": "Marketing", "leadership": "Leadership", "other": "Other"}
LEADERSHIP = ("ceo", "superadmin", "admin", "sales_head")


def team_of(role: str) -> str:
    """The team a click is counted under, from the person's role at the time."""
    return "marketing" if role in ("marketing", "marketing_head") else "leadership" if role in LEADERSHIP else role if role in ("ae", "sdr") else "other"


def team_label(team: str) -> str:
    return TEAM_LABELS.get(team, "Other")


def may_edit(actor: Actor) -> bool:
    return actor.can("marketing_workspace")


def need_editor(actor: Actor) -> None:
    if not may_edit(actor):
        raise Forbidden("Only the Marketing team changes the share kit.")


def tidy(value: str | None) -> str | None:
    return (value or "").strip() or None


def web_link(value: str | None) -> str | None:
    url = tidy(value)
    if url is None:
        return None
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise Unprocessable("The link must be a web link starting with http:// or https://.")
    return url


def person_link(item: Item, name: str) -> str | None:
    """The item's address with this person's own tracking: the share kit's source and medium, the campaign, and a content value ending -by-<their name>."""
    if not item.link:
        return None
    source, medium = links.DEFAULTS["share_kit"]
    title = links.slug(item.title)[:60] or "kit"
    values = {"utm_source": source, "utm_medium": medium, "utm_campaign": links.slug(item.campaign) or title, "utm_content": f"{title}{links.AUTHOR_SEP}{links.slug(name) or 'staff'}"}
    return links.add_params(item.link, values)


async def get(session: AsyncSession, item_id: uuid.UUID) -> Item:
    item = await session.get(Item, item_id)
    if item is None:
        raise NotFound("That share kit item doesn't exist.")
    return item


async def view(session: AsyncSession, actor: Actor, rows: list[Item]) -> list[ShareKitItem]:
    mine = {i for i in (await session.scalars(select(Click.item_id).where(Click.user_id == actor.user_id, Click.kind == "shared", Click.item_id.in_([r.id for r in rows])))).all()} if rows else set()
    return [
        ShareKitItem(id=r.id, title=r.title, text=r.text, link=r.link, my_link=person_link(r, actor.name), campaign=r.campaign, status=r.status, piece_id=r.piece_id, i_shared=r.id in mine,
                     chat_posted_at=r.chat_posted_at, chat_space_name=r.chat_space_name, created_at=r.created_at, can_change=may_edit(actor))  # fmt: skip
        for r in rows
    ]


async def record_click(session: AsyncSession, actor: Actor, item: Item, kind: str) -> bool:
    """Log a click. 'shared' counts once per person per item; True when a new row was written."""
    if item.status != "live":
        raise Conflict("That item is archived.")
    if kind == "shared" and await session.scalar(select(Click.id).where(Click.item_id == item.id, Click.user_id == actor.user_id, Click.kind == "shared").limit(1)) is not None:
        return False
    user = await session.get(UserRecord, actor.user_id)
    session.add(Click(id=uuid.uuid4(), item_id=item.id, user_id=actor.user_id, team=team_of(user.role if user else actor.role), kind=kind, created_at=utc_now_naive()))
    return True


async def summary(session: AsyncSession) -> ShareKitSummary:
    """Copies and distinct people who said I shared it, per item and per team."""
    rows = (await session.execute(select(Click.item_id, Click.team, Click.kind, func.count(), func.count(func.distinct(Click.user_id))).group_by(Click.item_id, Click.team, Click.kind))).all()
    cells: dict[tuple[uuid.UUID, str], list[int]] = {}
    for item_id, team, kind, clicks, people in rows:
        cell = cells.setdefault((item_id, team), [0, 0])
        cell[0 if kind == "copy" else 1] += clicks if kind == "copy" else people
    titles = {i.id: i.title for i in (await session.scalars(select(Item).order_by(Item.created_at.desc()).limit(200))).all()}
    tallies, totals = [], {}
    for item_id, title in titles.items():
        teams = [TeamCount(team=t, label=team_label(t), copies=c[0], shared_people=c[1]) for (i, t), c in sorted(cells.items(), key=lambda kv: kv[0][1]) if i == item_id]
        tallies.append(ItemTally(item_id=item_id, title=title, copies=sum(t.copies for t in teams), shared_people=sum(t.shared_people for t in teams), teams=teams))
        for t in teams:
            sums = totals.setdefault(t.team, [0, 0])
            sums[0], sums[1] = sums[0] + t.copies, sums[1] + t.shared_people
    return ShareKitSummary(items=tallies, teams=[TeamCount(team=t, label=team_label(t), copies=c[0], shared_people=c[1]) for t, c in sorted(totals.items())])


async def configured_space(session: AsyncSession) -> str | None:
    return tidy(((await load_settings(session)).event_sweeps or {}).get(SPACE_KEY))


async def find_space(session: AsyncSession, name: str) -> ChatSpaceRecord | None:
    lowered = name.strip().lower()
    spaces = (await session.scalars(select(ChatSpaceRecord))).all()
    return next((s for s in spaces if s.name.strip().lower() == lowered), None) or next((s for s in spaces if (s.key or "").lower() == lowered), None)


def kit_message(item: Item) -> str:
    body = (item.text or "").strip()
    page = f"{get_settings().frontend_url.rstrip('/')}/share-kit"
    return f"New in the share kit: {item.title}\n\n{body[:700]}{'...' if len(body) > 700 else ''}\n\nCopy your own tracked link and share it: {page}"


async def post_to_chat(session: AsyncSession, actor: Actor, item: Item, again: bool) -> str:
    """Post the kit to the named space. Returns the space's name. Refuses, with the reason, when there is no usable space; outside production only allowlisted spaces hear anything."""
    if item.status != "live":
        raise Conflict("Only a live item is posted.")
    if item.chat_posted_at is not None and not again:
        raise Conflict("This kit was already posted to Chat. Post again only if you mean to.")
    name = await configured_space(session)
    if not name:
        raise Conflict("Name the Chat space for the share kit first (Share kit > Chat space).")
    space = await find_space(session, name)
    if space is None:
        raise Conflict(f"There is no Chat space called {name} in Settings > Notifications.")
    problem = notification_settings.can_post(space)
    if problem:
        raise Conflict(problem)
    url = notification_settings.webhook_of(space)
    if not google_chat.allowed_here(url):
        raise Conflict("Not posted: outside production, only allowlisted chat spaces hear anything.")
    try:
        await google_chat.post(url, kit_message(item))
    except google_chat.ChatError as error:
        raise Conflict(str(error)) from None
    item.chat_posted_at, item.chat_posted_by_id, item.chat_space_name, item.updated_at = utc_now_naive(), actor.user_id, space.name, utc_now_naive()
    return space.name
