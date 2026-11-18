"""Publish to a tool (X-2), the rules: which tools there are, what a tool adapter is, the allowed moves between states, and who may do what.

The website has its own step (the Studio Publisher). This is the same idea for tools the CRM talks to itself: a social post (the owner's Post click is the go-live, the tool has no draft state),
an email campaign (a draft in the tool; a person sends it there), a mail draft (in the sender's own mailbox; they send it). A piece is `ready` (waiting for a person's click here) or `staged`
(a draft exists in the tool), then `live`. Live is set by a person's click or by the check, never by the CRM alone. Every slot is OFF until an admin turns it on.

A tool is one Adapter (in its own file, registered in tool_publish_registry) and one fake client in its test. This module calls no tool and holds no key.
"""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish_models import PublishSlotRecord as Slot
from gtm.modules.content.tool_publish_models import ToolPublishRecord as Row
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict

# none -> ready | staged -> live; a failure can be tried again. Nothing leaves live.
EDGES: dict[str, set[str]] = {
    "none": {"ready", "staged", "failed"},
    "ready": {"live", "failed"},
    "staged": {"live", "failed"},
    "failed": {"ready", "staged", "failed"},
    "live": set(),
}
OPEN_STATES = ("ready", "staged")  # the tool reports on these: no Mark as posted by hand while the slot is on
CHECKED_STATES = ("staged", "live")  # what the hourly check and Refresh status ask about (live: still up, replies)
NOT_CONNECTED = "This tool isn't connected yet."


class NotConnected(Conflict):
    """The slot is off, the tool has no saved connection, or the connection engine is not on this build."""

    def __init__(self, message: str = NOT_CONNECTED) -> None:
        super().__init__(message)


class ToolSaysNo(Exception):
    """The tool refused or could not be reached. The words are plain and safe to show; never a key."""


@dataclass
class Outcome:
    """What a tool call found. Only the fields given change the row."""

    state: str | None = None
    external_id: str | None = None
    url: str | None = None
    note: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    at: datetime | None = None  # when the tool says it went live


@dataclass
class Call:
    """What an adapter is handed: the session, the time, the slot's settings, and its client (None when the adapter needs none for that step)."""

    session: AsyncSession
    now: datetime
    settings: dict[str, Any]
    client: Any = None
    actor: Actor | None = None


Step = Callable[[Call, Piece, Row], Awaitable[Outcome | None]]


@dataclass(frozen=True)
class Action:
    """A button on the piece. `states`: when it shows. `who`: 'author' (its author or an admin) or 'author_only' (its author, not even an admin: it speaks as them)."""

    name: str
    label: str
    states: tuple[str, ...]
    run: Step
    who: str = "author"
    confirm: str = ""
    fails_row: bool = True  # False for a side button (Send test): the tool refusing it is a note, the piece stays where it is
    when_settings: Callable[[Row, dict[str, Any]], bool] | None = None  # the same, when the slot's settings matter too (Brevo: Create the draft again once the slot has a template the draft was made without)
    when: Callable[[Row], bool] | None = None  # a further condition on the row for the button to show (Framer: only while the item is still a draft there)


@dataclass(frozen=True)
class Adapter:
    slot: str
    label: str  # as people read it: "LinkedIn post"
    kinds: tuple[str, ...]
    first_state: str  # 'ready' (a person clicks here) or 'staged' (a draft is made in the tool on approval)
    connect: Callable[[AsyncSession, Piece, dict[str, Any], datetime], Awaitable[Any]]  # the tool's client for this piece; raises NotConnected
    check: Step  # read-only: is it live, still up, answered
    start: Step | None = None  # on approval, for a 'staged' tool: make the draft
    actions: tuple[Action, ...] = ()
    why_not: Callable[[AsyncSession, dict[str, Any]], Awaitable[str | None]] | None = None  # for the settings card: what is missing before the slot can work (None = connected)
    setting_names: tuple[str, ...] = ()  # the non-secret settings an admin may save on the slot
    detail_names: tuple[str, ...] = ()  # what the author fills in on the piece for this tool before it goes out (who the mail is to, a subject line)
    words: dict[str, str] = field(default_factory=dict)  # state -> what the piece shows ("Ready to post", "Sent")
    connected: Callable[[AsyncSession], Awaitable[bool]] | None = None  # whether the tool's connection is saved and on. While it is not, the piece is posted by hand as if the slot were off: no failed row, no red panel
    edit_when: tuple[str, ...] = ("none", "failed")  # the row states in which the author may still fill in the details (YouTube: also staged, where the link is pasted)
    delivery: Callable[[AsyncSession, Piece, dict[str, Any]], Awaitable[dict[str, Any]]] | None = None  # settings for THIS piece: what the slot has, with the piece's own newsletter's values over it
    channels: tuple[str, ...] = ()  # empty: every piece of these kinds. Else only a piece whose plan channel is one of these (matched loosely: "Pillar pages (5)" is "Pillar pages"); a kind shared by several channels needs it
    no_hand_posting: bool = False  # True: while the slot is on, a piece of this kind is never marked posted by hand (the tool's own check does it), even when its row failed or has not started
    before_live: Callable[[AsyncSession, Piece, str], Awaitable[None]] | None = None  # a website page: take the asset that already has its address, before the piece is marked posted
    after_live: Callable[[AsyncSession, Piece], Awaitable[Any]] | None = None  # a website page: its tracked link, once, after it is marked posted

    def accepts(self, piece: Piece) -> bool:
        """Whether this adapter is the one for this piece: its kind, and (when the adapter names channels) its plan channel."""
        if piece.kind not in self.kinds:
            return False
        if not self.channels:
            return True
        from gtm.modules.content_sequence_templates.plan_match import key_of  # the plan's loose channel key (lazy: this module stays free of the plan)

        return key_of(piece.channel) in {key_of(name) for name in self.channels}

    def action(self, name: str) -> Action | None:
        return next((a for a in self.actions if a.name == name), None)


def move(row: Row, to: str) -> None:
    """Change the state along an allowed edge only."""
    if to not in EDGES.get(row.state, set()):
        raise Conflict(f"That can't be done while the piece is {row.state} in the tool.")
    row.state = to


def new_key() -> str:
    return str(uuid.uuid4())


def may_act(actor: Actor, piece: Piece, row: Row, action: Action, settings: dict[str, Any] | None = None) -> bool:
    if row.state not in action.states or piece.status != "approved":
        return False
    if action.when is not None and not action.when(row):
        return False
    if action.when_settings is not None and not action.when_settings(row, settings or {}):
        return False
    if action.who == "author_only":
        return actor.user_id == piece.author_id
    return actor.is_admin or actor.user_id == piece.author_id


def may_refresh(actor: Actor, row: Row) -> bool:
    """Refresh status only reads, so any Marketing user may ask."""
    return row.state in CHECKED_STATES and actor.can("marketing_workspace")


def slot_on(slot: Slot | None) -> bool:
    return slot is not None and slot.enabled


def words_of(error: Exception) -> str:
    """An error's plain words, short enough to keep on the piece."""
    return str(getattr(error, "detail", None) or error)[:500]
