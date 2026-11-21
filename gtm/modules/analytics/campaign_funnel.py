"""The campaign funnel: sent, replies, positive, negative and meetings, the same for every campaign, step, and rep with channel.

Everything is worked out once as two lists of facts, the sends and the replies. A number on the page is the length of a filter of
one of them and the list a click opens is that same filter, so a count is always its list. No opens or clicks, and no winner.

Sent counts every kind of touch (Rakesh, 15 Nov 2026; the one rule is sequences.touch_kinds): emails, calls made, LinkedIn requests and messages (the ones a rep did by hand
too, once ticked done), WhatsApp, iMessage and video pitch. Each touch has one channel and one rep, so a row opens into lines that add up to it.
"""
from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass, field

from sqlalchemy import Integer, String, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import campaign_answers, campaign_channels as channels, campaign_extras
from gtm.modules.accounts import touch_owners
from gtm.modules.analytics.funnel_schemas import CampaignDetail, CampaignFunnel, CampaignFunnelRow, FunnelNote, FunnelPeople, FunnelPerson, FunnelRow, Measure
from gtm.modules.analytics.journey_tables import accounts, meetings, users
from gtm.modules.analytics.window import Window
from gtm.modules.sequences import touch_kinds
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.platform import workspace

SENT = ("sent", "done")
MESSAGES = ("email", "linkedin")
# A meeting counts for a reply when it was booked this many days after it (Rakesh, 14 Nov 2026).
MEETING_WITHIN_DAYS = 60
# An answer counts for a campaign only when it touched the person this many days before it (the same 60 days as the meeting credit).
ANSWER_WITHIN = dt.timedelta(days=MEETING_WITHIN_DAYS)
# Under this many in the column to its left, the page greys a rate rather than hiding it: 1 of 2 is not 50%.
MIN_FOR_A_RATE = 20
POSITIVE, NEGATIVE, OTHER = "positive", "negative", "other"
# Facts that are not tone: an opt-out or "not interested" is negative, a booked meeting is positive.
NEGATIVE_STOPS = frozenset({"unsubscribed", "do_not_contact", "not_interested"})

_sequences = table("sequences", column("id", UUID), column("name", String), column("workspace", String))
_enrollments = table(
    "enrollments",
    column("id", UUID), column("sequence_id", UUID), column("contact_id", UUID), column("sender_id", UUID), column("status", String),
    column("replied_at"), column("reply_tone", String), column("reply_outcome", String), column("stop_reason", String), column("workspace", String),
)  # fmt: skip
_runs = table(
    "sequence_step_runs",
    column("id", UUID), column("step_id", UUID), column("task_id", UUID), column("enrollment_id", UUID), column("step_number", Integer), column("kind", String), column("status", String), column("done_at"), column("variant", String),
    column("outcome", String), column("bounced_at"),
)  # fmt: skip
_contacts = table("contacts", column("id", UUID), column("first_name", String), column("last_name", String), column("email", String), column("company_id", UUID), column("title", String))


def reply_outcome(tone: str | None, stop_reason: str | None, read: str | None = None) -> str:
    """Positive, negative or other for a reply. A rep's own tag wins, then how the model read the words (when it was sure), then the facts
    that are not tone. The one place that decides."""
    if tone in (POSITIVE, NEGATIVE):
        return tone
    if read in (POSITIVE, NEGATIVE):
        return read
    if stop_reason == "meeting_booked":
        return POSITIVE
    return NEGATIVE if stop_reason in NEGATIVE_STOPS else OTHER


@dataclass
class Send:
    enrollment_id: uuid.UUID
    sequence_id: uuid.UUID
    rep_id: uuid.UUID | None
    kind: str
    step: int
    variant: str | None
    at: dt.datetime | None
    dial: bool = False
    connected: bool = False
    channel: str | None = None
    contact_id: uuid.UUID | None = None
    accepted: bool = False


@dataclass
class Reply:
    enrollment_id: uuid.UUID
    sequence_id: uuid.UUID
    contact_id: uuid.UUID
    rep_id: uuid.UUID | None
    at: dt.datetime
    outcome: str
    step: int | None = None
    kind: str | None = None
    variant: str | None = None
    channel: str | None = None
    meeting: bool = False
    at_account: bool = False
    source: str | None = None  # the channel of the last touch before the reply (R4.7): email, linkedin or call
    meeting_id: uuid.UUID | None = None  # the meeting this reply led to (derived, nothing stored): the first booked after it, by their own email, else at their account
    meeting_at: dt.datetime | None = None


@dataclass
class Facts:
    names: dict[uuid.UUID, str]
    active: dict[uuid.UUID, int]
    sends: list[Send] = field(default_factory=list)
    replies: list[Reply] = field(default_factory=list)
    bounces: list[Send] = field(default_factory=list)  # emails that bounced in the window: not sends, shown as a sub-label on the Email row


def step_label(step: int | None, kind: str | None, variant: str | None) -> str:
    return "Not matched to a step" if step is None else f"Step {step} · {(kind or '').title()}" + (f" · {variant}" if variant else "")


async def facts(session: AsyncSession, window: Window, reps: list[uuid.UUID], by_answers: bool | None = None) -> Facts:
    """The campaigns of the workspace the session works in, with what was sent and answered in the window.

    ``by_answers`` (Sales, the default): a reply is an answer by any channel to a person the campaign touched first. False (Partnerships keeps this): a reply is an enrolment's ``replied_at``.
    """
    by_answers = workspace.current() == workspace.SALES if by_answers is None else by_answers
    names = dict((await session.execute(select(_sequences.c.id, _sequences.c.name).where(workspace.mine(_sequences.c.workspace, session)))).all())
    people = (await session.execute(
        select(_enrollments).where(_enrollments.c.sequence_id.in_(list(names)), *([_enrollments.c.sender_id.in_(reps)] if reps else []))
    )).all() if names else []  # fmt: skip
    by_id = {row.id: row for row in people}
    found = Facts(names, {})
    for row in people:
        found.active[row.sequence_id] = found.active.get(row.sequence_id, 0) + (row.status in OPEN_ENROLLMENT)
    owners = await touch_owners.touch_owners(session)

    def owner_of(row) -> uuid.UUID | None:
        """The rep a send or reply counts for in the per-rep rows: the sender if they own the person's account now, else nobody (campaign totals are unchanged)."""
        return owners.credit(row.sender_id, row.contact_id, None).rep

    runs = (await session.execute(select(_runs).where(_runs.c.enrollment_id.in_(list(by_id))))).all() if by_id else []
    channel, by_hand = await channels.of_runs(session, runs), await channels.done_by_hand(session, runs)
    # Who answered, by any channel, and how it sounded (S-1.3): the replies below are these answers, and a call step is connected by the call record, not by the step's empty outcome.
    answers = await campaign_answers.load(session, window, {row.contact_id for row in people}) if by_answers else campaign_answers.Answers()
    before: dict[uuid.UUID, list] = {}
    calls_made: dict[uuid.UUID, list] = {}
    touched: dict[uuid.UUID, list] = {}  # every kind of touch, calls included: the source channel of a reply (the step a reply counts under still reads emails and LinkedIn only)
    for run in runs:
        row = by_id[run.enrollment_id]
        bounced_at = run.bounced_at or (run.done_at if run.status == "bounced" else None)
        if run.kind == "email" and bounced_at in window:
            found.bounces.append(Send(run.enrollment_id, row.sequence_id, owner_of(row), run.kind, run.step_number, run.variant, bounced_at, channel=channel[run.id], contact_id=row.contact_id))
        at = run.done_at if run.status in SENT else by_hand.get(run.id)  # a LinkedIn step done by hand went when its task was ticked
        if at is None or not touch_kinds.is_touch(run.kind):  # a to-do or a hand-off is not a touch (sequences.touch_kinds)
            continue
        touched.setdefault(run.enrollment_id, []).append((at, run.kind, run))
        if run.kind in MESSAGES:
            before.setdefault(run.enrollment_id, []).append((at, run))
        elif run.kind == "call":
            calls_made.setdefault(run.enrollment_id, []).append((at, run))
        if at in window:
            found.sends.append(Send(
                run.enrollment_id, row.sequence_id, owner_of(row), run.kind, run.step_number, run.variant, at, channel=channel[run.id], contact_id=row.contact_id,
                dial=run.kind == "call", connected=run.kind == "call" and ((run.outcome or "") in ("connected", "answered", "callback") or answers.call_connected_near(row.contact_id, at)),
            ))  # fmt: skip
    await channels.mark(session, found.sends)
    # One answer belongs to one campaign: the one whose latest step to that person came before it, within 60 days (a call's own dial may be logged a little after the call).
    by_contact: dict[uuid.UUID, list] = {}
    for row in people:
        by_contact.setdefault(row.contact_id, []).append(row)
    chosen: dict[uuid.UUID, tuple] = {}
    for contact, items in answers.by_contact.items():
        for answer in items:
            best = None
            for row in by_contact.get(contact, []):
                steps = [(at, run) for at, kind, run in touched.get(row.id, []) if answer.at - ANSWER_WITHIN <= at <= answer.at + (campaign_answers.CALL_MATCH if answer.channel == "call" and kind == "call" else dt.timedelta(0))]
                if steps:
                    last = max(steps, key=lambda one: one[0])
                    if best is None or (last[0], str(row.id)) > (best[0], str(best[1].id)):
                        best = (last[0], row, last[1])
            if best is not None and (best[1].id not in chosen or chosen[best[1].id][0].at < answer.at):
                chosen[best[1].id] = (answer, best[2])
    for row in people:
        answer, run = chosen.get(row.id, (None, None))
        if answer is not None and row.replied_at in window and row.replied_at > answer.at:
            answer, run = None, None  # the later of the two wins: the enrolment's own reply came after that answer, so it is the reply (on the last message step before it)
        if answer is None and row.replied_at not in window:
            continue
        when = answer.at if answer else row.replied_at
        read = answer.tone if answer and answer.tone in (POSITIVE, NEGATIVE) else row.reply_outcome
        reply = Reply(row.id, row.sequence_id, row.contact_id, owner_of(row), when, reply_outcome(row.reply_tone, row.stop_reason, read))
        if run is None:  # the enrolment's own replied_at: the last message sent before it
            made = [(at, one) for at, one in before.get(row.id, []) if at <= when]
            run = max(made, key=lambda one: one[0])[1] if made else None
        if run is not None:
            reply.step, reply.kind, reply.variant, reply.channel = run.step_number, run.kind, run.variant, channel[run.id]
        earlier = [(at, kind) for at, kind, _ in touched.get(row.id, []) if at <= when]
        reply.source = answer.channel if answer else (max(earlier, key=lambda one: one[0])[1] if earlier else None)
        found.replies.append(reply)
    await _meetings(session, found.replies)
    return found


async def _meetings(session: AsyncSession, replies: list[Reply]) -> None:
    """Marks each positive reply whose person has a meeting booked within the window after it: by their own email, else at their account."""
    positive = [reply for reply in replies if reply.outcome == POSITIVE]
    if not positive:
        return
    contacts = {row.id: row for row in (await session.execute(select(_contacts).where(_contacts.c.id.in_([reply.contact_id for reply in positive])))).all()}
    first = min(reply.at for reply in positive)
    booked = (await session.execute(
        select(meetings.c.id, meetings.c.company_id, meetings.c.created_at, meetings.c.scheduled_at, meetings.c.attendees).where(
            meetings.c.created_at >= first, meetings.c.is_internal.isnot(True), func.coalesce(meetings.c.status, "") != "cancelled"
        ).order_by(meetings.c.created_at, meetings.c.id)
    )).all()  # fmt: skip
    within = dt.timedelta(days=MEETING_WITHIN_DAYS)
    for reply in positive:
        person = contacts.get(reply.contact_id)
        email = (person.email or "").strip().lower() if person else ""
        for meeting in booked:
            if not reply.at <= meeting.created_at <= reply.at + within:
                continue
            attendees = {str(a.get("email") or "").strip().lower() for a in (meeting.attendees if isinstance(meeting.attendees, list) else []) if isinstance(a, dict)}
            if email and email in attendees:
                reply.meeting, reply.meeting_id, reply.meeting_at = True, meeting.id, meeting.scheduled_at
                break
            if person and person.company_id and meeting.company_id == person.company_id:
                reply.at_account = True
                if reply.meeting_id is None:
                    reply.meeting_id, reply.meeting_at = meeting.id, meeting.scheduled_at
        reply.at_account = reply.at_account and not reply.meeting
        if not reply.meeting and not reply.at_account:
            reply.meeting_id = reply.meeting_at = None


def _row(key: str, label: str, sends: list[Send], replies: list[Reply], detail: str | None = None, bounces: list[Send] | tuple = ()) -> FunnelRow:
    dials = [send for send in sends if send.dial]
    counts = {name: sum(reply.outcome == name for reply in replies) for name in (POSITIVE, NEGATIVE, OTHER)}
    return FunnelRow(
        key=key, label=label, detail=detail, sent=len(sends), replies=len(replies), positive=counts[POSITIVE], negative=counts[NEGATIVE], other=counts[OTHER],
        meetings=len({reply.meeting_id for reply in replies if reply.meeting}), meetings_at_account=len({reply.meeting_id for reply in replies if reply.at_account}), bounced=len(bounces), dials=len(dials),
        connected=sum(send.connected for send in dials), uses_calls=bool(dials), reached=len({send.contact_id for send in sends if send.contact_id} | {reply.contact_id for reply in replies}),
    )  # fmt: skip


def _note(found: Facts, replies: list[Reply]) -> FunnelNote:
    return FunnelNote(
        replies=len(replies), classified=sum(reply.outcome != OTHER for reply in replies), meeting_window_days=MEETING_WITHIN_DAYS, min_for_a_rate=MIN_FOR_A_RATE
    )  # fmt: skip


async def funnel(session: AsyncSession, window: Window, reps: list[uuid.UUID]) -> CampaignFunnel:
    """Every campaign with something in the window, side by side. The test campaign is left out of the rows and the total."""
    found = await facts(session, window, reps)
    shown = {sequence for sequence, name in found.names.items() if not campaign_extras.hidden(name)}
    sends, replies_all, bounces = ([x for x in items if x.sequence_id in shown] for items in (found.sends, found.replies, found.bounces))
    rows = []
    for sequence in shown:
        mine = ([x for x in items if x.sequence_id == sequence] for items in (sends, replies_all, bounces))
        mine_sends, mine_replies, mine_bounces = mine
        if not mine_sends and not mine_replies and not found.active.get(sequence):
            continue
        rows.append(CampaignFunnelRow(**_row(str(sequence), found.names[sequence], mine_sends, mine_replies, bounces=mine_bounces).model_dump(), id=sequence, active=found.active.get(sequence, 0)))
    rows.sort(key=lambda row: (-row.sent, row.label))
    tied = {reply.meeting_id for reply in replies_all if reply.meeting_id}
    return CampaignFunnel(
        campaigns=rows, total=_row("all", "All campaigns", sends, replies_all, bounces=bounces), note=_note(found, replies_all),
        no_campaign=None if reps else await campaign_extras.no_campaign(session, window, tied), strip=await campaign_extras.strip(session, reps),
    )  # fmt: skip


async def detail(session: AsyncSession, window: Window, reps: list[uuid.UUID], sequence_id: uuid.UUID) -> CampaignDetail | None:
    """One campaign by step and by rep with channel, in the same columns."""
    found = await facts(session, window, reps)
    if sequence_id not in found.names:
        return None
    sends = [send for send in found.sends if send.sequence_id == sequence_id]
    replies = [reply for reply in found.replies if reply.sequence_id == sequence_id]
    steps = sorted({(s.step, s.kind, s.variant) for s in sends} | {(r.step, r.kind, r.variant) for r in replies}, key=lambda s: (s[0] is None, s[0] or 0, s[1] or "", s[2] or ""))
    rep_names = await _rep_names(session, {x.rep_id for x in (*sends, *replies)})
    channels = sorted({(x.rep_id, x.kind) for x in (*sends, *replies) if x.kind}, key=lambda c: (rep_names.get(c[0], "~"), c[1]))
    return CampaignDetail(
        id=sequence_id, name=found.names[sequence_id], total=_row("all", found.names[sequence_id], sends, replies, bounces=[b for b in found.bounces if b.sequence_id == sequence_id]),
        steps=[
            _row(f"step:{s[0] or 0}:{s[1] or ''}:{s[2] or ''}", step_label(*s), [x for x in sends if (x.step, x.kind, x.variant) == s], [r for r in replies if (r.step, r.kind, r.variant) == s])
            for s in steps
        ],
        reps=[
            _row(f"rep:{rep or 'none'}:{kind}", rep_names.get(rep, "No rep"), [x for x in sends if x.rep_id == rep and x.kind == kind], [r for r in replies if r.rep_id == rep and r.kind == kind], kind.title(), [b for b in found.bounces if b.sequence_id == sequence_id and b.rep_id == rep and b.kind == kind])
            for rep, kind in channels
        ],
        note=_note(found, replies),
    )  # fmt: skip


async def _rep_names(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID | None, str]:
    wanted = [i for i in ids if i]
    return dict((await session.execute(select(users.c.id, users.c.name).where(users.c.id.in_(wanted)))).all()) if wanted else {}


def _matches(item: Reply | Send, key: str | None) -> bool:
    """Whether a send or a reply belongs to a row of the tables: the step, or the rep with a channel, and under it a channel line (``|ch:email``)
    and a rep line (``|by:<id>``). ``none`` is what has no channel or no rep recorded."""
    first, *lines = (key or "all").split("|")
    for line in lines:
        kind, _, value = line.partition(":")
        if kind == "ch" and (item.channel or "none") != value:
            return False
        if kind == "by" and (str(item.rep_id) if item.rep_id else "none") != value:
            return False
    return _in_row(item, first)


def _in_row(item: Reply | Send, key: str) -> bool:
    if not key or key == "all":
        return True
    kind, _, rest = key.partition(":")
    if kind == "step":
        step, channel, variant = rest.split(":")
        return (item.step or 0) == int(step) and (item.kind or "") == channel and (item.variant or "") == variant
    rep, _, channel = rest.partition(":")
    return (str(item.rep_id) if item.rep_id else "none") == rep and item.kind == channel


async def people(
    session: AsyncSession, window: Window, reps: list[uuid.UUID], sequence_id: uuid.UUID, measure: Measure, key: str | None = None, limit: int = 200,
) -> FunnelPeople:  # fmt: skip
    """The people behind a number on the funnel: the same filter of the same facts."""
    found = await facts(session, window, reps)
    replied: dict[uuid.UUID, Reply] = {}
    if measure in ("sent", "reached", "active"):
        if measure == "active":  # In it now: the campaign's open enrolments, whatever the period
            open_now = (await session.execute(select(_enrollments.c.id, _enrollments.c.sender_id).where(_enrollments.c.sequence_id == sequence_id, _enrollments.c.status.in_(OPEN_ENROLLMENT), *([_enrollments.c.sender_id.in_(reps)] if reps else [])))).all()
            rows = {eid: (None, None, None, None, sender, None) for eid, sender in open_now}
        else:
            wanted = [s for s in found.sends if s.sequence_id == sequence_id and _matches(s, key)]
            rows = {s.enrollment_id: (s.at, s.step, s.kind, s.variant, s.rep_id, None) for s in sorted(wanted, key=lambda s: s.at or dt.datetime.min)}
        contacts = await _contacts_of(session, list(rows))
        listing = [(eid, contacts.get(eid), *rows[eid]) for eid in rows]
        if measure == "reached":  # each person once, as the Reached count has them
            seen: set[uuid.UUID] = set()
            listing = [item for item in listing if item[1] and not (item[1][0] in seen or seen.add(item[1][0]))]
    else:
        chosen = [r for r in found.replies if r.sequence_id == sequence_id and _matches(r, key) and _in_measure(r, measure)]
        contacts = await _contacts_of(session, [r.enrollment_id for r in chosen])
        listing = [(r.enrollment_id, contacts.get(r.enrollment_id), r.at, r.step, r.kind, r.variant, r.rep_id, r.outcome) for r in chosen]
        replied = {r.enrollment_id: r for r in chosen}
    names = await _rep_names(session, {item[6] for item in listing})
    out = [
        FunnelPerson(
            enrollment_id=eid, contact_id=who[0], name=who[1], account_id=who[2], account=who[3], rep=names.get(rep), step=step_label(step, kind, variant) if step else None, at=at, outcome=outcome,
            designation=who[4], source=source_label(replied[eid].source) if eid in replied else None, reply_at=replied[eid].at if eid in replied else None,
            meeting_id=replied[eid].meeting_id if eid in replied else None, meeting_at=replied[eid].meeting_at if eid in replied else None,
        )
        for eid, who, at, step, kind, variant, rep, outcome in listing
        if who
    ]  # fmt: skip
    out.sort(key=lambda p: p.at or dt.datetime.min, reverse=True)
    return FunnelPeople(total=len(out), people=out[:limit])


def source_label(kind: str | None) -> str | None:
    """The channel a response came from, in the words of the card: Email, LinkedIn or Phone (a call); None when no touch of the campaign came before the reply."""
    return None if not kind else {"email": "Email", "linkedin": "LinkedIn", "call": "Phone"}.get(kind) or channels.label(kind)


def _in_measure(reply: Reply, measure: str) -> bool:
    return {
        "replies": True, "positive": reply.outcome == POSITIVE, "negative": reply.outcome == NEGATIVE, "other": reply.outcome == OTHER,
        "meetings": reply.meeting, "meetings_at_account": reply.at_account,
    }.get(measure, False)  # fmt: skip


async def _contacts_of(session: AsyncSession, enrollment_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[uuid.UUID, str, uuid.UUID | None, str | None, str | None]]:
    if not enrollment_ids:
        return {}
    rows = (await session.execute(
        select(_enrollments.c.id, _contacts.c.id, _contacts.c.first_name, _contacts.c.last_name, accounts.c.id, accounts.c.name, _contacts.c.title)
        .select_from(_enrollments.join(_contacts, _contacts.c.id == _enrollments.c.contact_id).outerjoin(accounts, accounts.c.id == _contacts.c.company_id))
        .where(_enrollments.c.id.in_(enrollment_ids))
    )).all()  # fmt: skip
    return {row[0]: (row[1], f"{row[2] or ''} {row[3] or ''}".strip() or "Unnamed", row[4], row[5], (row[6] or "").strip() or None) for row in rows}
