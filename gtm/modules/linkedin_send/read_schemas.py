"""What Watchtower 0.3.9 sends from the rep's own screen (Rakesh, 5 Nov): the contract Claude wrote in the handoff doc, field for field.

Every field is optional and extras are ignored, so one odd entry never costs the rest of a call. Message text is read only to see whether
there is any (new_sent) and is never stored or logged.
"""
from __future__ import annotations

from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator


class _Lenient(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ObservedEvent(_Lenient):
    kind: str | None = Field(None, description="connect_pending: the Pending flip on the rep's profile tab. Anything else is counted and ignored.")
    linkedin_url: str | None = None
    public_url: str | None = Field(None, max_length=2000, description="The public /in/ address of the same person, when linkedin_url is a Sales Navigator lead. Used to learn the lead address for this rep. Never stored on the prospect.")
    person_name: str | None = Field(None, validation_alias=AliasChoices("person_name", "name"), description="Used only to match a prospect with no usable /in/ address, with their company in the headline. Never stored. Sent as name or person_name.")
    headline: str | None = Field(None, description="Never stored.")
    observed_at: str | None = None
    source: str | None = None


class ObservedBody(_Lenient):
    events: list[ObservedEvent] = Field(default_factory=list, max_length=100)


class WaitingNow(BaseModel):
    """The rep's own LinkedIn steps still waiting on Watchtower (marked sent or opened and not seen, or approved and not sent), after this post."""

    connect: int = 0
    message: int = 0


class ObservedResult(BaseModel):
    received: int
    confirmed: int = Field(0, description="Open connect steps cleared.")
    ignored: int = Field(0, description="Another kind, or nobody in the CRM: dropped, only counted.")
    waiting_now: WaitingNow | None = Field(None, description="The rep's open LinkedIn steps still waiting on Watchtower after this post, by kind. New 12 Nov; older clients ignore it.")


class SweepInvite(_Lenient):
    linkedin_url: str | None = None
    person_name: str | None = Field(None, validation_alias=AliasChoices("person_name", "name"), description="Matching only, never stored. Sent as name or person_name.")
    headline: str | None = Field(None, description="Matching only, never stored.")
    sent_days_ago: int | None = None
    connected_label: str | None = Field(None, description="On a Connections read (list 'connections'): LinkedIn's own 'Connected 2 weeks ago' label, to date the connection.")


class SweepBody(_Lenient):
    read_at: str | None = None
    total: int | None = Field(None, ge=0)
    read_count: int | None = Field(None, ge=0)
    invites: list[SweepInvite] = Field(default_factory=list, max_length=1000)
    which: str | None = Field(None, validation_alias=AliasChoices("list"), description="'sent' (the invitations) or 'connections' (the Connections read, handled as /sweep-connections is).")
    source: Literal["rep_page", "fallback"] | str | None = None


class SweepResult(BaseModel):
    received: int
    confirmed: int = 0
    ignored: int = Field(0, description="Nobody in the CRM, or no open connect step: dropped, only counted.")
    matched: int = Field(0, description="Rows that were a prospect, by address or by name and company.")
    dropped: int = Field(0, description="Rows that were nobody in the CRM: dropped before anything was written.")
    waiting_now: WaitingNow | None = Field(None, description="The rep's open LinkedIn steps still waiting on Watchtower after this post, by kind. New 12 Nov; older clients ignore it.")


class ConnectionRow(_Lenient):
    linkedin_url: str | None = None
    person_name: str | None = Field(None, validation_alias=AliasChoices("person_name", "name"), description="Matching only, never stored. Sent as name or person_name.")
    headline: str | None = Field(None, description="Matching only, never stored.")
    connected_label: str | None = Field(None, description="'connected 3 days ago' and the like: gives the day, approximately.")


class ConnectionsBody(_Lenient):
    read_at: str | None = None
    total: int | None = Field(None, ge=0)
    read_count: int | None = Field(None, ge=0)
    connections: list[ConnectionRow] = Field(default_factory=list, max_length=2000)
    source: str | None = None


class ConnectionsResult(BaseModel):
    received: int
    matched: int = Field(0, description="Connections that are prospects: each is marked connected.")
    confirmed: int = Field(0, description="Open connect steps cleared by it: a connection is proof the request was sent.")
    dropped: int = Field(0, description="Everyone else: dropped before anything was written.")
    waiting_now: WaitingNow | None = Field(None, description="The rep's open LinkedIn steps still waiting on Watchtower after this post, by kind. New 12 Nov; older clients ignore it.")


class MonitorMessage(_Lenient):
    direction: str | None = None
    sent_label: str | None = None
    text: str | None = Field(None, description="Never logged. Stored as a reply's text only for a received message in a conversation matched by exact address (replies_in.py); held for the rep's answer for a name match.")


class NewReceived(_Lenient):
    """A message the other person wrote that was not in the previous read of the thread (Watchtower 0.4.15). Kept as a reply only for an exact address match (replies_in.py)."""

    text: str | None = Field(None, max_length=4000, description="Kept only for an exact address match, as the reply's text; never logged. Longer text is cut, not refused.")
    sent_label: str | None = Field(None, max_length=60, description="LinkedIn's day label for it (Today / Nov 12): the day the reply is dated.")

    @model_validator(mode="before")
    @classmethod
    def _plain_text_is_ok(cls, value: object) -> object:
        return {"text": value} if isinstance(value, str) else value

    @field_validator("text", "sent_label", mode="before")
    @classmethod
    def _cut(cls, value: object, info: ValidationInfo) -> object:
        return value[: 4000 if info.field_name == "text" else 60] if isinstance(value, str) else value


class MonitorConversation(_Lenient):
    thread_url: str | None = None
    person_name: str | None = Field(None, validation_alias=AliasChoices("person_name", "name"), description="Kept only on an open \"Is this them?\" suggestion, cleared when the rep answers. Sent as name or person_name.")
    headline: str | None = Field(None, description="Kept only on an open \"Is this them?\" suggestion, cleared when the rep answers.")
    person_url: str | None = Field(None, description="A conversation is matched on this when it is a public /in/ address; otherwise on name and company.")
    person_url_kind: str | None = Field(None, description="public or member_id. A member id (and any /in/ACo... address) is never a public address: it is not matched by, and never saved.")
    person_member_url: str | None = Field(None, description="The member-id address, when person_url is public too. Never used or stored.")
    messages: list[MonitorMessage] = Field(default_factory=list, max_length=30)
    new_sent: list[str] = Field(default_factory=list, max_length=30, description="Messages that appeared since the rep opened it: the 'message sent' signal. Only whether there is any is used.")
    new_received: list[NewReceived] = Field(default_factory=list, max_length=30, description="Messages from the other person that were not in the previous read of the thread (0.4.15). Optional: an older Watchtower sends none and the CRM then recognises a reply by its hash. Text is kept only for an exact address match.")
    observed_at: str | None = None
    source: str | None = None
    day_label: str | None = Field(None, max_length=40, description="A list row's day label (Today / Nov 12), from 0.4.13. Metadata only: kept in the intake log, not used for matching.")


class MonitorBody(_Lenient):
    conversations: list[MonitorConversation] = Field(default_factory=list, max_length=10)


class MonitorResult(BaseModel):
    received: int
    matched: int = Field(0, description="Conversations with someone in the CRM: their thread address is kept.")
    dropped: int = Field(0, description="Everyone else: dropped before anything is written, only counted.")
    cleared: int = Field(0, description="Open message steps cleared by a message the rep sent.")
    waiting_now: WaitingNow | None = Field(None, description="The rep's open LinkedIn steps still waiting on Watchtower after this post, by kind. New 12 Nov; older clients ignore it.")


class ProfilePair(_Lenient):
    public_url: str | None = Field(None, max_length=2000, description="The public https://www.linkedin.com/in/<slug> address of the profile the rep opened.")
    member_id: str | None = Field(None, max_length=100, description="The same person's member id (ACo...) that LinkedIn uses in message threads.")


class ProfilePairsBody(_Lenient):
    pairs: list[ProfilePair] = Field(default_factory=list, max_length=20)


class ProfilePairsResult(BaseModel):
    received: int
    learned: int = Field(0, description="Pairs saved for this rep: later Messaging rows with this member id match the prospect by address.")
    already_known: int = 0
    skipped: int = Field(0, description="Malformed, no such prospect, two prospects, not the rep's own, a different person already learned, or an error: nothing written.")
