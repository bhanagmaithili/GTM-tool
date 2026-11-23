"""Publish rows: wrap what exists. Nothing here posts, sends or schedules; Mark as posted delegates to the existing endpoint's own function."""
from __future__ import annotations

import re
import uuid
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import false, or_, select

from gtm.modules.content import linkedin_profiles, piece_extras, publish, tool_publish_flow, waiting_on
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_plan import flag
from gtm.modules.content_plan.lane import of_piece as lane_of_piece
from gtm.modules.content_publish import access, brevo_draft, test_title
from gtm.modules.content_sequences import agent_gate, package_state, package_view
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.marketing_plan import channel_types
from gtm.modules.content_publish import framer_draft
from gtm.modules.content.tool_publish_models import ToolPublishRecord as ToolRow
from gtm.modules.content_publish.schemas import Destination, FlowStep, FramerView, PackageView, PieceListRow, ProfileChoice, PublishRow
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
    "chat": "By hand: Copy text, post it in the internal chat space, then Mark as posted with where you posted it. Nothing is posted from here.",
    "youtube": "By hand: upload the video on YouTube, then Mark as posted with the video address. Nothing is uploaded or posted from here.",
    "other": "By hand: Copy text, publish it where this channel publishes, then Mark as posted with the address. Nothing is posted from here.",
}
CHOSEN_DESTINATION = {"Framer": "framer", "Brevo": "brevo", "LinkedIn profile": "linkedin", "LinkedIn company page": "linkedin", "YouTube": "youtube", "Internal chat space": "chat"}  # the channel setup's Destination choices; anything else is Other (manual)


def destination_of(piece: Piece, chosen: str | None = None) -> Destination:
    """Where an approved piece goes. Every approved piece of a new-flow channel has one: detected from the piece (Framer page, newsletter, LinkedIn post), else the channel setup's Destination, else a share kit is the internal chat space, else Other (manual)."""
    if publish.eligible(piece) and piece.publish_target:
        return "framer"
    if piece.kind == "newsletter":
        return "brevo"
    entry = channel_types.entry_of(piece.channel)  # the registry's name for the channel, so a loosely typed channel still lands
    if piece.kind in HAND_KINDS and "linkedin" in (entry.name if entry else piece.channel or "").lower():
        return "linkedin"
    if piece.kind == "video" or "youtube" in (entry.name if entry else "").lower() or "video" in (entry.name if entry else "").lower():
        return "youtube"  # YouTube and Prebuilt demo videos: the video is uploaded by hand; the CRM only records where it is
    if chosen:
        return CHOSEN_DESTINATION.get(chosen, "other")
    return "chat" if piece.kind == "share_kit" or "share kit" in (entry.name if entry else "").lower() else "other"


async def flow_channels(session: DbSession) -> tuple[set[str], dict[str, str]]:
    """The channel keys of the channels whose new flow is on (what a slot run is keyed on), and the Destination each chose in its setup, by registry name."""
    keys: set[str] = set()
    chosen: dict[str, str] = {}
    for row in (await session.scalars(select(ChannelRecord).where(ChannelRecord.new_flow.is_(True)))).all():
        keys.add(flag.norm(row.name))
        if (entry := channel_types.entry_of(row.name)) is not None and (word := str((((row.setup or {}).get("sections") or {}).get("Destination and publishing") or {}).get("destination") or "")):
            chosen[entry.name] = word
    return keys, chosen


async def run_pieces(session: DbSession, keys: set[str]) -> set[uuid.UUID]:
    """Pieces made by the slot runs of new-flow channels (a run keyed on the channel), whatever the piece's own channel text says."""
    if not keys:
        return set()
    return {i for i in (await session.scalars(select(Run.piece_id).where(Run.channel_key.in_(keys), Run.piece_id.is_not(None)))).all()}


async def profile_choices(session: DbSession) -> list[ProfileChoice]:
    saved = await linkedin_profiles._view(session)
    out = [ProfileChoice(key=str(p.user_id), label=f"{p.name or 'Teammate'}'s profile", url=p.url) for p in saved.people]
    return out + [ProfileChoice(key="company", label="Company page", url=saved.company)]


async def _chosen(session: DbSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = (await session.execute(select(Event.piece_id, Event.body).where(Event.piece_id.in_(ids), Event.kind == "publish_details", Event.body.like(f"{PROFILE_TAG}%")).order_by(Event.created_at, Event.id))).all()
    return {pid: (body or "")[len(PROFILE_TAG):] for pid, body in rows}  # the last choice wins


async def packages(session: DbSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, PackageView]:
    """The packager's package per piece (the newest run's), for the pieces whose run holds one a person can read."""
    found: dict[uuid.UUID, PackageView] = {}
    for piece_id, package in (await session.execute(select(Run.piece_id, Run.package).where(Run.piece_id.in_(ids), Run.package.is_not(None)).order_by(Run.period_start, Run.created_at))).all():
        shown = package_view.view(package)
        if shown is None and isinstance(package, dict) and package.get("target") == "framer" and isinstance(package.get("payload"), dict):
            found[piece_id] = PackageView(rows=framer_draft.rows_of(package))  # the Framer package has no message or captions: its rows
        elif shown is not None:
            found[piece_id] = PackageView(**shown)
        else:
            found.pop(piece_id, None)  # a later run's package that shows nothing replaces an earlier one
    return found


async def rows(session: DbSession, on: set[str], destination: Destination | None, actor: Any = None) -> list[PublishRow]:
    wanted = (await session.scalars(select(Piece).where(Piece.status.in_(("approved", "posted"))).order_by(Piece.updated_at.desc(), Piece.id).limit(500))).all()
    keys, chosen_dest = await flow_channels(session)
    linked = await run_pieces(session, keys)
    pieces = []
    for p in wanted:
        if access.channel_on(on, p.channel) or p.id in linked:
            entry = channel_types.entry_of(p.channel)
            d = destination_of(p, chosen_dest.get(entry.name) if entry else None)
            if destination in (None, d):
                pieces.append((p, d))
    choices = await profile_choices(session)
    chosen = await _chosen(session, [p.id for p, _ in pieces])
    made = await packages(session, [p.id for p, _ in pieces])
    drafts = await brevo_draft.drafts_of(session, [p.id for p, d in pieces if d == "brevo"])
    marked = {pid: by for pid, by in (await session.execute(select(Event.piece_id, Event.by_id).where(Event.piece_id.in_([p.id for p, _ in pieces if p.status == "posted"]), Event.kind == "posted").order_by(Event.created_at, Event.id))).all()}
    names = {u.id: u.name for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(set(marked.values()) - {None})))).all()} if marked else {}
    tool_rows = {r.piece_id: r for r in (await session.scalars(select(ToolRow).where(ToolRow.piece_id.in_([p.id for p, d in pieces if d == "framer"])))).all()} if any(d == "framer" for _, d in pieces) else {}
    out = []
    for p, d in pieces:
        state = "posted" if p.status == "posted" else ("staged" if (d != "linkedin" and p.publish_state in ("staged", "edited")) or (d == "framer" and getattr(tool_rows.get(p.id), "state", None) == "staged") else "ready")
        hand = p.status == "approved" and (d == "youtube" or not await tool_publish_flow.by_tool_only(session, p))  # a YouTube video is by hand even while its old tool is on
        out.append(PublishRow(piece_id=p.id, title=p.title, channel=p.channel, destination=d, state=state, publish_date=p.approved_at, text=p.body, profile=chosen.get(p.id), profiles=choices if d == "linkedin" else [],
                              post_address=p.posted_url, posted_at=p.posted_at, posted_by=names.get(marked.get(p.id)), can_mark_posted=hand, is_test=test_title.looks_like_test(p.title), note=NOTES[d], package=made.get(p.id),
                              framer=FramerView(**framer_draft.view_of(tool_rows.get(p.id), await framer_draft.package_of(session, p.id), p, bool(actor and (actor.is_admin or actor.user_id == p.author_id)))) if d == "framer" else None, brevo=brevo_draft.view_of(p, await brevo_draft.package_of(session, p.id), drafts.get(p.id)) if d == "brevo" else None))
    return out


def any_address(url: str) -> str:
    parts = urlparse((url or "").strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Unprocessable("Add the address where it was posted, starting with https://. A test address is fine.")
    return url.strip()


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
    """Every piece of the channels on the new flow by where it is, newest change first. Read only. A test piece (a TEST title) of a new-flow channel is shown, tagged Test: we test on production on purpose; the old screens still hide them. The channel filter is in the query, before the limit, so a busy channel never pushes another out of the 500."""
    keys, _ = await flow_channels(session)
    linked = await run_pieces(session, keys)
    typed = [c for c in (await session.scalars(select(Piece.channel).where(Piece.channel.is_not(None)).distinct())).all() if access.channel_on(on, c)]
    channels = sorted({e.name for c in typed if (e := channel_types.entry_of(c))})
    wanted = [c for c in typed if not channel or ((e := channel_types.entry_of(c)) and e.name == channel)]
    query = select(Piece).where(or_(Piece.channel.in_(wanted), Piece.id.in_(linked) if not channel else false())).order_by(Piece.updated_at.desc(), Piece.id).limit(500)
    if status:
        query = query.where(Piece.status == status)
    pieces = list((await session.scalars(query)).all())
    waits = await waiting_on.of(session, pieces)  # the ONE answer (content/waiting_on.py), the same the piece page shows
    ids = {i for p in pieces for i in (waits[p.id], p.author_id) if i}
    names = {u.id: u.name for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    rows = [PieceListRow(piece_id=p.id, title=p.title, kind=p.kind, channel=p.channel, status=p.status, waiting_on=names.get(waits[p.id]), waiting_on_id=waits[p.id], author=names.get(p.author_id), updated_at=p.updated_at, is_test=test_title.looks_like_test(p.title)) for p in pieces]
    return rows, channels


async def agent_note_of(session: DbSession, piece_id: uuid.UUID) -> str | None:
    """What the run that made this piece says about itself in plain words, when it matters to the person looking at the piece: waiting (with the agent's reason), drafting or packaging now, a failed draft, or an approved piece that was not packaged. Needs attention has its own line (attention_of); None otherwise."""
    drafted = await session.scalar(select(ToolRow).where(ToolRow.piece_id == piece_id, ToolRow.state == "staged", ToolRow.external_id.is_not(None)))
    if drafted is not None and (drafted.details or {}).get("source") == "package":
        return f"{framer_draft.DRAFT_WORDS} (item {drafted.external_id})"  # the piece page shows it where the package and publish state show
    run = await piece_extras.run_of(session, piece_id)  # the same run the Package again button is read from (it is also found through the pieces the agent made)
    if run is None or run.agent_state == agent_gate.STATE:
        return None
    if run.agent_state == "waiting":
        return run.agent_message or None
    lane, note = lane_of_piece(run)  # not the Plan slot's lane: a run the runner made, or one whose slot was put back, still has a reason to show
    if (note or "").startswith("Not packaged") and await package_state.posted_by_hand(session, (await session.get(Piece, piece_id)).channel, run):
        return None  # a posted-by-hand channel has no package stage: nothing to say
    return note if lane in ("needs_attention", "drafting", "packaging") else None


async def attention_of(session: DbSession, piece_id: uuid.UUID) -> str | None:
    """Studio's reason when the run that made this piece is in the Needs attention state (S0b), without the state's own label; None otherwise."""
    run = await session.scalar(select(Run).where(Run.piece_id == piece_id, Run.agent_state.in_((agent_gate.STATE, "failed"))).order_by(Run.period_start.desc()).limit(1))
    if run is None:
        return None
    said = re.sub(r"[;,]?\s*Draft now tries again\.?", "", (run.agent_message or "").removeprefix("Needs attention:")).strip()  # the new flow has no Draft now and nothing retries: only Studio's reason and what was done
    return (said if not said or said.endswith(".") else said + ".") or "The agent's answer could not be used."


LABELS = {"theme_request": "Brief", "agent": "Draft", "review": "Author review", "approve": "Approval", "publish": "Publish"}


async def flow_steps(session: DbSession, piece_id: uuid.UUID) -> list[FlowStep]:
    """The steps of the run that made the piece, from the run's own copy (stable: taken when the run was made), with who does each. Switched-off steps are already left out."""
    from gtm.modules.content_sequences import run_template

    run = await session.scalar(select(Run).where(Run.piece_id == piece_id).order_by(Run.period_start.desc()).limit(1))
    if run is None:
        return []
    steps = (await run_template.of_run(session, run)).steps
    ids = {i for s in steps for i in (s.approver_id if s.kind == "approve" and s.approver_id else s.user_id,) if i}
    names = {u.id: u.name for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    return [FlowStep(label=(s.label or LABELS.get(s.kind, s.kind)), kind=s.kind, person=names.get(s.approver_id if s.kind == "approve" and s.approver_id else s.user_id)) for s in steps]
