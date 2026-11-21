"""The shapes of the Activity pass (``reach.load``): an event behind a count, a rep's work, a person, and the whole Reach with each person's tone on every channel."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Event:
    """One call or email behind a count, kept for the person ``load(keep=...)`` names, so a count and the list behind it are one pass."""

    at: datetime
    channel: str  # "call", "email", "email_reply", "email_bounced", "linkedin_connect" or "linkedin_message"
    contact_id: uuid.UUID | None
    deal_id: uuid.UUID | None
    person: str | None = None
    subject: str | None = None
    outcome: str | None = None
    connected: bool = False
    # A LinkedIn connection request the person accepted (the rep's link with them says so).
    accepted: bool = False
    # The activity behind the line, so the list can show its text (what was written): fetched for the lines a list shows, not carried here.
    ref: uuid.UUID | None = None
    # Why it is this rep's, and who owns the account now (the current-owner rule): shown on every activity list.
    why: str = ""
    account_owner: str = ""
    # The tone of this answer itself (a call's disposition, a reply's read): "positive", "negative" or "other"; empty on lines that are not answers.
    tone: str = ""


@dataclass
class Work:
    calls: int = 0
    connected: int = 0
    # Calls whose outcome is "Left a voicemail": still calls, counted in ``calls`` too.
    voicemails: int = 0
    emails: int = 0
    linkedin: int = 0
    # The same LinkedIn touches split: connection requests sent, and every other LinkedIn message. linkedin == connects + messages.
    connects: int = 0
    messages: int = 0
    # Connection requests the person accepted, by the rep's Watchtower link: part of ``connects``.
    accepted: int = 0
    # Emails of theirs that bounced in the period (a sent draft whose ``bounced_at`` fell in it).
    bounced: int = 0
    reached: set[uuid.UUID] = field(default_factory=set)
    # Accounts with any outbound touch of theirs (email sent, call dial, LinkedIn connect or message): not the same as ``reached`` (people, any touch).
    touched: set[uuid.UUID] = field(default_factory=set)
    responded: set[uuid.UUID] = field(default_factory=set)
    email_replied: set[uuid.UUID] = field(default_factory=set)
    # Who wrote back on LinkedIn, and whose call connected: the other two parts of ``responded`` (a person can be in more than one).
    linkedin_replied: set[uuid.UUID] = field(default_factory=set)
    called: set[uuid.UUID] = field(default_factory=set)
    # Connected calls by their own tone, as people (a person can be in more than one): part of ``called``.
    called_positive: set[uuid.UUID] = field(default_factory=set)
    called_negative: set[uuid.UUID] = field(default_factory=set)
    events: list[Event] = field(default_factory=list)


@dataclass(frozen=True)
class Person:
    account: uuid.UUID | None
    sdr: uuid.UUID | None
    ae: uuid.UUID | None
    outcome: str | None


# What a person's answer counts as on the tone tiles (S-1.2, S-1.4): the tone of the reply or the call itself, never the person's old label. "Other" stands in for an answer nobody has read.
NOT_AN_OUTREACH_RESPONSE = "none"  # the value of "not an outreach response" in history_outcome (Rakesh, 21 Nov); design only, nothing writes it from here
Tone = tuple[datetime, str]  # (when, "positive" | "negative" | "other"): the person's latest answer in the period on that channel


def call_tone(flags: dict[str, bool] | None) -> str:
    """A connected call's tone from its disposition's own flags (Settings, Fields and options): positive, negative, or other (callback, gatekeeper, referral, redirected)."""
    return "positive" if (flags or {}).get("positive") else "negative" if (flags or {}).get("negative") else "other"


@dataclass
class Reach:
    by_rep: dict[uuid.UUID | None, Work]
    people: dict[uuid.UUID, Person]
    email_tones: dict[uuid.UUID, Tone] = field(default_factory=dict)
    linkedin_tones: dict[uuid.UUID, Tone] = field(default_factory=dict)
    call_tones: dict[uuid.UUID, Tone] = field(default_factory=dict)

    def tone_of(self, contact: uuid.UUID, channel: str | None = None) -> str:
        """The tone of this person's latest answer, on one channel ("email", "linkedin", "call") or the latest of all."""
        maps = {"email": self.email_tones, "linkedin": self.linkedin_tones, "call": self.call_tones}
        found = [maps[channel][contact]] if channel and contact in maps[channel] else [m[contact] for m in maps.values() if contact in m] if channel is None else []
        return max(found, key=lambda item: item[0])[1] if found else "other"

    def tone_count(self, contact_ids, tone: str, channel: str | None = None) -> int:
        return sum(self.tone_of(contact, channel) == tone for contact in contact_ids)

    def accounts_of(self, contact_ids: set[uuid.UUID]) -> set[uuid.UUID]:
        return {account for contact in contact_ids if (account := self.people[contact].account)}

    def positive(self, contact_ids, channel: str | None = None) -> int:
        return self.tone_count(contact_ids, "positive", channel)

    def negative(self, contact_ids, channel: str | None = None) -> int:
        return self.tone_count(contact_ids, "negative", channel)

    def everyone(self, reps: list[uuid.UUID]) -> Work:
        """The work of these reps, or the whole team's. A person two reps reached counts once."""
        total = Work()
        for rep, work in self.by_rep.items():
            if reps and rep not in reps:
                continue
            total.calls, total.connected = total.calls + work.calls, total.connected + work.connected
            total.emails, total.linkedin, total.accepted = total.emails + work.emails, total.linkedin + work.linkedin, total.accepted + work.accepted
            total.connects, total.messages = total.connects + work.connects, total.messages + work.messages
            total.bounced += work.bounced
            total.email_replied |= work.email_replied
            total.linkedin_replied |= work.linkedin_replied
            total.called |= work.called
            total.called_positive |= work.called_positive
            total.called_negative |= work.called_negative
            total.reached |= work.reached
            total.touched |= work.touched
            total.responded |= work.responded
        return total
