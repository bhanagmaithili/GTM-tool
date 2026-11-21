"""Publish rows: wrap what exists. Nothing here posts, sends or schedules; Mark as posted delegates to the existing endpoint's own function."""
from __future__ import annotations

import re
import uuid
from urllib.parse import urlparse

from sqlalchemy import select

from gtm.modules.content import linkedin_profiles, publish, queues, tool_publish_flow
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_publish import access
from gtm.modules.content_sequences import agent_gate
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.marketing_plan import channel_types
from gtm.modules.content_publish.schemas import Destination, PieceListRow, ProfileChoice, PublishRow
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord

PROFILE_TAG = "LinkedIn profile: "  # the choice is a line in the piece's story (an existing event kind), so no column and no migration
HAND_KINDS = {"post", "founder_post"}
NOTES = {
    "framer": "Staged as a draft in Framer. A person publishes it there; the CRM marks it posted when the hourly live-page check sees the page.",
    "brevo": "A draft only. Sending needs Rakesh's word; nothing is sent from here.",
    "linkedin": "By hand: Copy text, Open LinkedIn, post it, then Mark as posted with the post address.",
}


def destination_of(piece: Piece) -> Destination | None:
    if publish.eligible(piece) and piece.publish_target:
        return "framer"
    if piece.kind == "newsletter":
        return "brevo"
    entry = channel_types.entry_of(piece.channel)  # the registry's name for the channel, so a loosely typed channel still lands
    if piece.kind in HAND_KINDS and "linkedin" in (entry.name if entry else piece.channel or "").lower():
        return "linkedin"
    return None


async def profile_choices(session: DbSession) -> list[ProfileChoice]:
    saved = await linkedin_profiles._view(session)
    out = [ProfileChoice(key=str(p.user_id), label=f"{p.name or 'Teammate'}'s profile", url=p.url) for p in saved.people]
    return out + [ProfileChoice(key="company", label="Company page", url=saved.company)]


async def _chosen(session: DbSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = (await session.execute(select(Event.piece_id, Event.body).where(Event.piece_id.in_(ids), Event.kind == "publish_details", Event.body.like(f"{PROFILE_TAG}%")).order_by(Event.created_at, Event.id))).all()
    return {pid: (body or "")[len(PROFILE_TAG):] for pid, body in rows}  # the last choice wins


async def rows(session: DbSession, on: set[str], destination: Destination | None) -> list[PublishRow]:
    wanted = (await session.scalars(select(Piece).where(Piece.status.in_(("approved", "posted")), queues.not_test()).order_by(Piece.updated_at.desc(), Piece.id).limit(500))).all()
    pieces = [(p, d) for p in wanted if access.channel_on(on, p.channel) and (d := destination_of(p)) and (destination in (None, d))]
    choices = await profile_choices(session)
    chosen = await _chosen(session, [p.id for p, _ in pieces])
    marked = {pid: by for pid, by in (await session.execute(select(Event.piece_id, Event.by_id).where(Event.piece_id.in_([p.id for p, _ in pieces if p.status == "posted"]), Event.kind == "posted").order_by(Event.created_at, Event.id))).all()}
    names = {u.id: u.name for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(set(marked.values()) - {None})))).all()} if marked else {}
    out = []
    for p, d in pieces:
        state = "posted" if p.status == "posted" else ("staged" if d != "linkedin" and p.publish_state in ("staged", "edited") else "ready")
        hand = d == "linkedin" and p.status == "approved" and not await tool_publish_flow.by_tool_only(session, p)
        out.append(PublishRow(piece_id=p.id, title=p.title, channel=p.channel, destination=d, state=state, publish_date=p.approved_at, text=p.body, profile=chosen.get(p.id), profiles=choices if d == "linkedin" else [],
                              post_address=p.posted_url, posted_at=p.posted_at, posted_by=names.get(marked.get(p.id)), can_mark_posted=hand, note=NOTES[d]))
    return out


def linkedin_address(url: str) -> str:
    parts = urlparse((url or "").strip())
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not (host == "linkedin.com" or host.endswith(".linkedin.com")) or not parts.path.strip("/"):
        raise Unprocessable("The post address must be a LinkedIn address starting with https://www.linkedin.com/.")
    return url.strip()


async def settings_view(session: DbSession) -> dict:
    cfg = await access.stored(session)
    return {"people": [uuid.UUID(i) for i in cfg.get("people") or []]}


async def save_settings(session: DbSession, people: list[uuid.UUID]) -> None:
    row = await load_settings(session)
    stored = dict(row.event_sweeps or {})
    stored[access.KEY] = {"people": access.parse_people(people)}
    row.event_sweeps = stored


async def piece_rows(session: DbSession, on: set[str], status: str | None, channel: str | None):
    """Every piece of the channels on the new flow by where it is, newest change first. Read only; test pieces left out. The channel filter is in the query, before the limit, so a busy channel never pushes another out of the 500."""
    typed = [c for c in (await session.scalars(select(Piece.channel).where(Piece.channel.is_not(None)).distinct())).all() if access.channel_on(on, c)]
    channels = sorted({e.name for c in typed if (e := channel_types.entry_of(c))})
    wanted = [c for c in typed if not channel or ((e := channel_types.entry_of(c)) and e.name == channel)]
    query = select(Piece).where(queues.not_test(), Piece.channel.in_(wanted)).order_by(Piece.updated_at.desc(), Piece.id).limit(500)
    if status:
        query = query.where(Piece.status == status)
    pieces = list((await session.scalars(query)).all())
    ids = {i for p in pieces for i in (p.owner_id, p.author_id) if i}
    names = {u.id: u.name for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    rows = [PieceListRow(piece_id=p.id, title=p.title, kind=p.kind, channel=p.channel, status=p.status, waiting_on=names.get(p.owner_id), waiting_on_id=p.owner_id, author=names.get(p.author_id), updated_at=p.updated_at) for p in pieces]
    return rows, channels


async def attention_of(session: DbSession, piece_id: uuid.UUID) -> str | None:
    """Studio's reason when the run that made this piece is in the Needs attention state (S0b), without the state's own label; None otherwise."""
    run = await session.scalar(select(Run).where(Run.piece_id == piece_id, Run.agent_state == agent_gate.STATE).order_by(Run.period_start.desc()).limit(1))
    if run is None:
        return None
    said = re.sub(r"[;,]?\s*Draft now tries again\.?", "", (run.agent_message or "").removeprefix("Needs attention:")).strip()  # the new flow has no Draft now and nothing retries: only Studio's reason and what was done
    return (said if not said or said.endswith(".") else said + ".") or "The agent's answer could not be used."
