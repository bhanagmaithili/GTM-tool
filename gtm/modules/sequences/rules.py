"""Who may be enrolled, and when someone must leave a sequence. One set of rules, checked on enrolling and again
right before every send and every task, so nobody gets an email after they replied, booked or opted out.
"""
from __future__ import annotations

import uuid
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Boolean, String, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.accounts import gone
from gtm.modules.accounts.customers import customers_among
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES
from gtm.modules.deals import stages
from gtm.modules.migration.titles import director_or_above
from gtm.modules.prospect_runs import email_doubts
from gtm.modules.prospects.ceo import NOT_BY_ITSELF, is_ceo
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.persona import is_finance_title
from gtm.modules.sequences import touch_kinds
from gtm.modules.sequences import holds as account_holds, stops, touches
from gtm.modules.sequences.owners import NOBODY, OWN_MAILBOX, OWN_MAILBOX_OWNED, Owners, may_enroll, may_override, owners_here, owners_of, partner_owners, sender_for  # noqa: F401  (they lived here)
from gtm.modules.sequences import deal_people
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT, outreach_settings
from gtm.platform.access_log import AccessEventRecord
from gtm.platform.domains import is_personal_mail
from gtm.platform.identity import UserRecord
from gtm.platform import workspace

# Suppression is global (46.4): a deal in either workspace stops or holds outreach to its people in both.
_deals = workspace.both_table("deals", column("id", UUID), column("name", String), column("company_id", UUID), column("stage", String), column("workspace", String),
               column("assigned_to_id", UUID), column("created_at"), column("deleted_at"))  # fmt: skip
_partner_rows = table("company_workspace", column("company_id", UUID), column("workspace", String), column("status", String))
_deal_contacts = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID))
_meetings = table("meetings", column("id", UUID), column("company_id", UUID), column("created_at"), column("status", String),
                  column("is_internal", Boolean), column("workspace", String))  # fmt: skip
_activities = table("activities", column("contact_id", UUID), column("created_by_id", UUID), column("created_at"), column("type", String))

MEETING_DISPOSITIONS = {"demo_scheduled_booked", "meeting_confirmed"}
STOP_DISPOSITIONS = {"do_not_contact_dnc", "contact_poor_fit", "connected_not_interested"}
MEETING_FUNNEL = {"meeting_booked", "meeting_completed", "closed"}
MEETING_STATUSES = {"meeting_booked", "meeting_done", "in_pipeline"}
TOUCHES = touch_kinds.kinds()  # every kind of touch, from the one place that says what a touch is
# An AE or admin chose to add someone past a blocker: the word on their timeline and in the access log.
OVERRIDE = stops.OVERRIDE
# What doesn't hold someone who is only being moved from one sequence to another by the rep already working them: a cool-down and a teammate's
# recent touch (Rakesh's yes, 14 Nov 2026, relayed by CRM Agent). Everything else that holds a new enrolment holds a move. Empty turns it off.
MOVE_PASSES_PROPOSED = frozenset({"cooldown", "teammate"})
MOVE_PASSES: frozenset[str] = MOVE_PASSES_PROPOSED
SET_ASIDE = "set_aside"
COOLDOWN = "cooldown"
# A whole account that shouldn't be contacted. Set aside like not a fit, but nobody can override it, as with a person marked do not contact.
ACCOUNT_DND = "dnd"
# Beacon doesn't target finance (Rakesh, 5 Nov 2026): nobody can add them, automatically or past an override.
FINANCE = "Finance titles aren't targeted."
GONE = "Their account was deleted."


async def _partner_statuses(session: AsyncSession, account_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Each company's status in Partnerships (``company_workspace.status``), lowercased."""
    if not account_ids:
        return {}
    rows = await session.execute(select(_partner_rows.c.company_id, _partner_rows.c.status).where(_partner_rows.c.company_id.in_(list(account_ids)), _partner_rows.c.workspace == workspace.PARTNER))
    return {company_id: (status or "").lower() for company_id, status in rows}


def never(contact: Any, account: Any) -> str | None:
    """Why nobody can ever add this person to a campaign, past any override: a finance title, or an account that's gone."""
    return FINANCE if is_finance_title(contact.title) else GONE if gone.is_gone(account) else None


def contact_stop(row: Any) -> str | None:
    """Why this prospect must get no more outreach (a STOP_REASONS key), from their own record."""
    if getattr(row, "do_not_contact", False):
        return "do_not_contact"
    disposition, status = (row.call_disposition or "").lower(), (row.account_status or "").lower()
    funnel, email, linkedin = (row.sequence_status or "").lower(), (row.instantly_status or "").lower(), (row.linkedin_status or "").lower()
    if disposition == "do_not_contact_dnc" or status == "dnd":
        return "do_not_contact"
    if "unsubscribed" in (funnel, email):
        return "unsubscribed"
    if "bounced" in (funnel, email):
        return "bounced"
    if disposition in MEETING_DISPOSITIONS or funnel in MEETING_FUNNEL or status in MEETING_STATUSES or linkedin == "meeting_booked":
        return "meeting_booked"
    if disposition in STOP_DISPOSITIONS or "not_interested" in (funnel, status, email) or linkedin == "meeting_rejected":
        return "not_interested"
    if funnel == "replied":
        return "replied"
    return None


def stopped_for_good(p: Any = ProspectRecord) -> ColumnElement[bool]:
    """contact_stop in SQL, for counting across many. A bounce isn't here: a reviewed campaign carries on through one, with its calls and LinkedIn."""
    def lowered(field: Any) -> Any:
        return func.lower(func.coalesce(field, ""))
    disposition, status = lowered(p.call_disposition), lowered(p.account_status)
    funnel, email, linkedin = lowered(p.sequence_status), lowered(p.instantly_status), lowered(p.linkedin_status)
    return or_(
        p.do_not_contact.is_(True), disposition == "do_not_contact_dnc", status == "dnd", "unsubscribed" == funnel, "unsubscribed" == email,
        disposition.in_(MEETING_DISPOSITIONS), funnel.in_(MEETING_FUNNEL), status.in_(MEETING_STATUSES), linkedin == "meeting_booked",
        disposition.in_(STOP_DISPOSITIONS), funnel == "not_interested", status == "not_interested", email == "not_interested", linkedin == "meeting_rejected", funnel == "replied",
    )  # fmt: skip


async def let_past(session: AsyncSession, enrollment_ids: list[uuid.UUID], blocker: str) -> set[uuid.UUID]:
    """Which of these enrollments someone chose to start past this blocker. The access log can't be edited, so it's what says so."""
    if not enrollment_ids:
        return set()
    found = await session.scalars(select(AccessEventRecord.target_id).where(
        AccessEventRecord.action == OVERRIDE, AccessEventRecord.target_id.in_([str(enrollment_id) for enrollment_id in enrollment_ids]), AccessEventRecord.detail["blockers"].contains([blocker]),
    ))  # fmt: skip
    return {uuid.UUID(target) for target in found.all()}


async def stop_now(session: AsyncSession, enrollment: EnrollmentRecord, settings: dict) -> str | None:
    """Why ``enrollment`` must end now, or None. Checked before every send and every new task."""
    contact = await session.get(ProspectRecord, enrollment.contact_id)
    if contact is None:
        return "removed"
    if enrollment.replied_at:
        return "replied"
    sequence = await session.get(SequenceRecord, enrollment.sequence_id)
    # A bad address only costs a reviewed campaign its email steps. LinkedIn and calls can still reach them, and prospecting looks for a new one.
    reason = contact_stop(contact)
    if reason and not (reason == "bounced" and sequence is not None and sequence.reviewed):
        # Started past it by the account's AE or SDR, with a reason on record: it carries on, but a bounce never does.
        if reason not in stops.LET_PAST or reason not in (await stops.let_past(session, [enrollment.id])).get(enrollment.id, ()):
            return reason
    if contact.company_id is None:
        return None
    account = await session.get(AccountRecord, contact.company_id)
    if account is None or account.deleted_at is not None:
        return "account_disabled"
    # Not a fit never ends a campaign by itself (Rakesh, 4 Nov): each step is held with a note when it comes due (outreach/fit_hold.py),
    # and ending it is the rep's call. An account that mustn't be contacted at all still ends it.
    if (account.account_status or "").lower() == ACCOUNT_DND and stops.ACCOUNT_DND not in (await stops.let_past(session, [enrollment.id])).get(enrollment.id, ()):
        return "account_disabled"
    since = enrollment.enrolled_at
    ends = {**settings, **((sequence.settings or {}) if sequence else {})}
    # R1.2: only what a pipeline's own stage rule covers gives way to it (stops.beyond_own_rule): a Sales campaign and a Sales deal or meeting, while Sales' rule is on.
    if ends.get("stop_on_meeting", True):
        booked = await session.scalar(select(func.count()).where(
            _meetings.c.company_id == contact.company_id, _meetings.c.created_at > since, _meetings.c.is_internal.is_not(True),
            func.coalesce(_meetings.c.status, "scheduled") != "cancelled", *stops.beyond_own_rule(settings, enrollment.workspace, _meetings.c.workspace),
        ))  # fmt: skip
        if booked:
            return "meeting_booked"
    if ends.get("stop_on_deal", True):
        opened = await session.scalar(select(func.count()).where(
            _deals.c.company_id == contact.company_id, _deals.c.created_at > since, _deals.c.deleted_at.is_(None), *stops.beyond_own_rule(settings, enrollment.workspace, _deals.c.workspace)))  # fmt: skip
        if opened:
            return "deal_opened"
    return None


@dataclass
class Check:
    prospect_id: uuid.UUID
    name: str
    ok: bool
    reason: str | None = None
    # Something to know that doesn't stop them joining.
    note: str | None = None
    # Their account has already bought: a rep can pick them, but nothing starts on its own or comes ticked.
    customer: bool = False
    # Every judgement call holding them back, and whether this actor may let them past all of them.
    blockers: list[str] = field(default_factory=list)
    can_override: bool = False
    # The reasons after the first, which an override lets them past too.
    also: list[str] = field(default_factory=list)
    # What they were let past, when it was overridden.
    overridden: str | None = None


SENDABLE_GRADES = frozenset({"A", "B"})
# Prospecting found their address at another company. Studio says other_company, which doesn't fit the 12-character column.
EMAIL_ELSEWHERE = "elsewhere"
# Calls and LinkedIn can still reach these people.
UNSENDABLE_EMAIL_STATUSES = frozenset({"bounced", EMAIL_ELSEWHERE})


def can_be_emailed(contact: Any, past_optout: bool = False) -> bool:
    """A campaign only emails a work address graded A or B that hasn't bounced (spec 20.5). An email from before grades has none, and counts as B.
    A check that confirmed this address, or a rep choosing to send to it anyway, settles the rest (spec 38). Nothing settles a bounce. Nor do not
    contact, unless their account's AE or SDR started the campaign past it (``past_optout``, from stops.past_optout)."""
    if not (contact.email or "").strip() or (contact.do_not_contact and not past_optout) or contact.email_status == "bounced":
        return False
    good = contact.email_grade is None or contact.email_grade in SENDABLE_GRADES
    return email_doubts.settled(contact) or (not is_personal_mail(contact.email) and good and contact.email_status not in UNSENDABLE_EMAIL_STATUSES)


def senior_enough(contact: Any) -> bool:
    """What a campaign starts on by itself: Director and above, or someone tagged a champion. A rep can add anyone."""
    return contact.buying_role == "champion" or director_or_above(contact.title)


BELOW_DIRECTOR = "Below Director and not a champion, so a campaign doesn't start on them by itself."


def recent_touches(people: list[uuid.UUID], since: datetime) -> Any:
    """Who among these has had an email, call or LinkedIn touch since then, from anyone."""
    return select(_activities.c.contact_id).where(_activities.c.contact_id.in_(people), _activities.c.created_at > since, _activities.c.type.in_(TOUCHES)).distinct()


def history_holds(contact: Any, now: datetime) -> list[tuple[str, str]]:
    """What their campaign history says about starting something new (spec 31.6): emailed lately, or a good reply a person should answer."""
    holds = []
    if contact.cooldown_until and contact.cooldown_until > now.date():
        holds.append((COOLDOWN, f"In cool-down until {contact.cooldown_until:%d %b}: they were emailed recently."))
    touched = contact.last_touched_at
    if contact.history_outcome == "replied_positive" and touched and now - touched < timedelta(days=90):
        holds.append(("replied_well", "They replied well recently, so follow up personally."))
    return holds


def history_hold(contact: Any, now: datetime) -> str | None:
    holds = history_holds(contact, now)
    return holds[0][1] if holds else None


async def checks(session: AsyncSession, *, actor_id: uuid.UUID, is_admin: bool, prospect_ids: list[uuid.UUID], emails: bool, settings: dict, send_as: str | None = None,
                 reviewed: bool = False, everyone: bool = False, automatic: bool = False, role: str | None = None, overriding: Collection[uuid.UUID] = (),
                 leaving: Collection[uuid.UUID] = (), as_sender: uuid.UUID | None = None) -> list[Check]:  # fmt: skip
    """Whether each person can join a sequence now, and if not, why, in plain words. A teammate's recent touch blocks
    them; the touches of whoever would send (the actor, or the SDR or AE an admin sends as) don't. Adding everyone at
    an account leaves out people on its open deals, and nothing automatic takes a customer's people. Those judgement
    calls can be overridden, for the people in ``overriding``, by whoever may_override says. The rest are the person's
    own wishes, a dead address, or something that can't work, and nobody can.

    ``leaving``: the enrollments these people are being moved out of (sequences.bulk). Those don't count as a campaign they're in, the rep who
    sent there (``as_sender``) sends here, and whatever is in MOVE_PASSES doesn't hold them."""
    contacts = {c.id: c for c in (await session.scalars(select(ProspectRecord).where(ProspectRecord.id.in_(prospect_ids)))).all()}
    account_ids = {c.company_id for c in contacts.values() if c.company_id}
    accounts = {a.id: a for a in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(account_ids)))).all()} if account_ids else {}
    # Everyone's open campaigns with them: only the sender's own holds them back, so an AE and an SDR can each run their own (Rakesh, 6 Nov 2026).
    busy: dict[uuid.UUID, list[Any]] = {}
    for row in (await session.execute(
        select(EnrollmentRecord.contact_id, EnrollmentRecord.workspace, EnrollmentRecord.sender_id, SequenceRecord.name, UserRecord.name.label("sender"))
        .join(SequenceRecord, SequenceRecord.id == EnrollmentRecord.sequence_id).outerjoin(UserRecord, UserRecord.id == EnrollmentRecord.sender_id)
        .where(EnrollmentRecord.contact_id.in_(prospect_ids), EnrollmentRecord.status.in_(OPEN_ENROLLMENT), EnrollmentRecord.id.not_in(list(leaving)))
    )).all():  # fmt: skip
        busy.setdefault(row.contact_id, []).append(row)
    here = workspace.current(session)
    # An account a rep has put on hold (outreach/holds.py): nothing new is started for them from that account until they resume.
    on_hold = await account_holds.active(session, account_ids, datetime.utcnow().date())
    partners = await partner_owners(session, account_ids) if here == workspace.PARTNER else {}
    partner_status = await _partner_statuses(session, account_ids) if here == workspace.PARTNER else {}
    closed = await stages.closed_in_either(session)
    open_deals = (await session.execute(
        select(_deals.c.company_id, _deals.c.assigned_to_id, _deals.c.name, _deals.c.stage, _deals.c.workspace).where(
            _deals.c.company_id.in_(account_ids), _deals.c.deleted_at.is_(None), _deals.c.stage.not_in(closed))
    )).all() if account_ids else []  # fmt: skip
    deals_by_account: dict[uuid.UUID, list[Any]] = {}
    for row in open_deals:
        if row.stage not in stops.DISCOVERY_STAGES:  # those hold only the people on their call, below
            deals_by_account.setdefault(row.company_id, []).append(row)
    # The people on a deal still at Discovery scheduled or done: held as a deal's people are, while the account's other prospects carry on.
    on_discovery: dict[uuid.UUID, list[Any]] = {}
    for row in (await session.execute(
        select(_deal_contacts.c.contact_id, _deals.c.name, _deals.c.workspace, _deals.c.assigned_to_id).select_from(_deal_contacts.join(_deals, _deals.c.id == _deal_contacts.c.deal_id))
        .where(_deal_contacts.c.contact_id.in_(prospect_ids), _deals.c.deleted_at.is_(None), _deals.c.stage.in_(stops.DISCOVERY_STAGES))
    )).all() if prospect_ids else []:  # fmt: skip
        on_discovery.setdefault(row.contact_id, []).append(row)
    customers = await customers_among(session, account_ids)
    on_open_deal = {row.contact_id: row for row in (await session.execute(
        select(_deal_contacts.c.contact_id, _deals.c.name, _deals.c.workspace).select_from(_deal_contacts.join(_deals, _deals.c.id == _deal_contacts.c.deal_id))
        .where(_deal_contacts.c.contact_id.in_(prospect_ids), _deals.c.deleted_at.is_(None), _deals.c.stage.not_in(closed))
    )).all()} if everyone else {}  # fmt: skip
    deal_on_hold = await deal_people.paused(session, prospect_ids)  # nobody at an account with a deal on hold, however they are added (16 Nov 2026)
    late_stages = set(outreach_settings(settings)["late_stages"])
    days = int(settings.get("recent_contact_days") or 0)
    recent: dict[uuid.UUID, list[Any]] = {}
    if days > 0:
        for row in (await session.execute(touches.by_others(prospect_ids, datetime.utcnow() - timedelta(days=days), actor_id))).all():
            recent.setdefault(row.contact_id, []).append(row)
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(
        UserRecord.id.in_({r.created_by_id for touches in recent.values() for r in touches})))).all()) if recent else {}  # fmt: skip

    out = []
    for prospect_id in prospect_ids:
        contact = contacts.get(prospect_id)
        if contact is None:
            out.append(Check(prospect_id, "Unknown prospect", False, "This prospect doesn't exist any more."))
            continue
        name = " ".join(p for p in (contact.first_name, contact.last_name) if p) or contact.email or "Prospect"
        account = accounts.get(contact.company_id) if contact.company_id else None
        deals = deals_by_account.get(contact.company_id, []) if contact.company_id else []
        who = (NOBODY, partners.get(contact.company_id, NOBODY)) if here == workspace.PARTNER else (contact, account) if here == workspace.SALES else (NOBODY, NOBODY)
        sender = as_sender or sender_for(actor_id, is_admin, send_as, *who)
        # Their own AE and SDR working their own prospect are one team: when the sender is one of them too, the other's outreach isn't someone
        # cutting across it (5 Nov 2026). Someone outside the team sending as themselves still is cutting across it.
        team = set(owners_of(*who))
        team = team if sender in team else set()
        touched = sorted((r for r in recent.get(prospect_id, []) if r.created_by_id != sender and r.created_by_id not in team), key=lambda r: r.at, reverse=True)
        reason = note = None
        judged: list[tuple[str, str]] = []
        stop = contact_stop(contact)
        if reviewed:
            # A bad address only costs them the email steps, and the rest of the campaign can still reach them.
            stop = None if stop == "bounced" else stop
            if (contact.email or "").strip() and not can_be_emailed(contact) or not (contact.email or "").strip():
                note = "No A or B email, so the email steps are skipped."
        late = next((deal for deal in deals if deal.stage in late_stages), None) if reviewed else None
        sales_status = (account.account_status or "").lower() if account is not None else ""
        # Not a fit is each workspace's own: a Partnerships campaign reads the company's Partnerships status, never its Sales one (A6, 14 Nov).
        # A Sales do not contact still holds a Partnerships campaign too, as suppression looks across both.
        status = partner_status.get(contact.company_id, "") if here == workspace.PARTNER else sales_status
        dnd = ACCOUNT_DND in (status, sales_status)
        # The account's own AE and SDR (and admins) can add past a do not contact, an opt-out or a no, in a campaign where a rep approves each email.
        let_stop = reviewed and stops.may_let_past(actor_id, is_admin, who[1])
        if let_stop and stop in stops.LET_PAST:
            note = None if can_be_emailed(contact, True) else note
        # What nobody can override comes first, so no judgement call can stand in front of it.
        if not may_enroll(actor_id, is_admin, *who):
            reason = "Only their AE or SDR, or an admin, can add them."
        elif held := next((row for row in busy.get(prospect_id, []) if row.workspace != here or row.sender_id == sender), None):
            reason = held_by(held, here, actor_id)
        elif (hold := account_holds.on(on_hold, contact.company_id)) is not None:
            reason = account_holds.words(hold, account.name if account is not None else None, rep=sender)
        elif stop and not (let_stop and stop in stops.LET_PAST):
            reason = stops.REASONS[stop]
        elif lasting := never(contact, account):
            reason = lasting
        elif prospect_id in deal_on_hold:
            reason = deal_people.REASON
        elif emails and not (contact.email or "").strip():
            reason = "No email address, and this sequence sends email."
        # Instantly's "pushed" no longer holds anyone back: we don't send through it any more (Rakesh, 5 Nov 2026).
        elif dnd and not let_stop:
            reason = stops.REASONS[stops.ACCOUNT_DND]
        elif not as_sender and send_as != "me" and is_admin and sender == actor_id and here in (workspace.SALES, workspace.PARTNER) and actor_id not in owners_of(*who):
            reason = OWN_MAILBOX if not owners_of(*who) else OWN_MAILBOX_OWNED  # an admin who doesn't work them is never the named sender, or the From address
        else:
            # All of them, as an override has to last past each one.
            judged = [(stop, stops.stop_words(contact, stop))] if stop else []
            judged += [(stops.ACCOUNT_DND, stops.REASONS[stops.ACCOUNT_DND])] if dnd else []
            judged += history_holds(contact, datetime.utcnow())
            if status in INACTIVE_STATUSES:
                judged.append((SET_ASIDE, "Their account is set aside."))
            if prospect_id in on_open_deal:
                judged.append(("on_deal", f"On an open deal ({deal_label(on_open_deal[prospect_id], here)})."))
            if automatic and contact.company_id in customers:
                judged.append(("customer", "Their account is a customer."))
            elif automatic and not senior_enough(contact):
                judged.append(("below_director", BELOW_DIRECTOR))
            # A CEO joins only when a rep picks them on their own: never by itself, never with "everyone at the account".
            if (automatic or everyone) and is_ceo(contact.title):
                judged.append(("ceo", NOT_BY_ITSELF if automatic else "A CEO: add them on their own if you mean to."))
            if prospect_id not in on_open_deal and late is not None:
                judged.append(("late_deal", f"Their account has a deal in a late stage ({deal_label(late, here)})."))
            # The account's own AE and SDR aren't held back by a teammate's deal either, unless it's at demo done or later (Rakesh, 10 Nov 2026:
            # Mahesh is Descartes' SDR and was held by a Reprospect deal Pravalika owns). A deal in the other workspace still holds everyone.
            elif prospect_id not in on_open_deal and deals and not any(d.assigned_to_id == actor_id for d in deals) and not (
                stops.on_the_account(actor_id, who[1]) and all(d.workspace == here for d in deals) and not any(d.stage in {*late_stages, *stops.DEAL_STAGES_HOLDING} for d in deals)
            ):
                judged.append(("open_deal", f"Their account has an open deal ({deal_label(deals[0], here)})."))
            if prospect_id in on_discovery and not any(d.assigned_to_id == actor_id for d in on_discovery[prospect_id]) and not stops.on_the_account(actor_id, who[1]):
                judged.append(("open_deal", f"They were on the call for a deal at discovery ({deal_label(on_discovery[prospect_id][0], here)})."))
            # The account's own AE and SDR aren't held back by what a teammate did, unless a deal there is at demo done or later (5 Nov 2026).
            if touched and not (stops.on_the_account(actor_id, who[1]) and not any(d.stage in {*late_stages, *stops.DEAL_STAGES_HOLDING} for d in deals)):
                judged.append(("teammate", f"{names.get(touched[0].created_by_id, 'A teammate')} {touches.VERBS[touched[0].kind]} on {touched[0].at:%d %b}."))
            judged = [held for held in judged if held[0] not in MOVE_PASSES] if leaving else judged
            reason = judged[0][1] if judged else None
        blockers = [key for key, _ in judged]
        also = [words for _, words in judged[1:]]
        theirs = {*stops.LET_PAST, stops.ACCOUNT_DND}
        can_override = bool(judged) and all((stops.may_let_past(actor_id, is_admin, who[1]) if key in theirs else may_override(actor_id, is_admin, role, *who)) for key, _ in judged)
        overridden = " ".join(words for _, words in judged) if can_override and prospect_id in overriding else None
        reason = None if overridden else reason
        customer = contact.company_id in customers
        note = note or ("Their account is a customer." if customer else None) or (None if senior_enough(contact) else f"{BELOW_DIRECTOR} You can still add them.")
        out.append(Check(prospect_id, name, reason is None, reason, note if reason is None else None, customer, blockers, can_override, also, overridden))
    return out


def deal_label(deal: Any, here: str) -> str:
    """A deal's name, and its workspace when it's the other one's (46.4: suppression looks across both)."""
    return deal.name if deal.workspace == here else f"{deal.name}, in {workspace.LABELS.get(deal.workspace, deal.workspace)}"


def held_by(row: Any, here: str, me: uuid.UUID | None = None) -> str:
    """Why someone in this sender's open campaign can't join another: whose it is, and which. One in the other workspace says whose it is (46.4)."""
    if row.workspace != here:
        return f"In a {workspace.LABELS.get(row.workspace, row.workspace)} campaign: {row.sender or 'someone else'}."
    return f"Already in your campaign “{row.name}”." if row.sender_id == me else f"Already in {row.sender or 'their'}'s campaign “{row.name}”."


def is_reply_from_company(sender_domain: str, account_domain: str | None) -> bool:
    domain = (account_domain or "").lower().removeprefix("www.")
    return bool(domain) and (sender_domain == domain or sender_domain.endswith(f".{domain}"))

