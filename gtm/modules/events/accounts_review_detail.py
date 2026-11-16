"""The reasons panel for one row waiting for review: real reasons, from the same code that works out the groups and runs the enrol checks.

Read-only: it never enrols, writes or changes anything. The activity (touches, meetings, deals, notes) is the account's own timeline, which the page shows with
the account's own component, so this returns the account's id for it rather than a second copy of those queries.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import column, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.partner_only import partner_only_ids
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES
from gtm.modules.deals.models import DealRecord
from gtm.modules.dealcycle.vocabulary import WON_STAGE
from gtm.modules.events import accounts_match as match
from gtm.modules.events import accounts_sequences as sequences
from gtm.modules.events import accounts_service as service
from gtm.modules.events import accounts_vocab as v
from gtm.modules.events.accounts_models import EventAccountReviewRecord
from gtm.modules.events.accounts_review_schemas import EventReviewDeal, EventReviewDetail, EventReviewFlag, EventReviewHistoryLine, EventReviewPeople
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import enroll as sequence_enroll
from gtm.modules.sequences import holds as account_holds
from gtm.modules.sequences import rules
from gtm.modules.sequences.service import get as get_sequence
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Problem
from gtm.platform.schemas import PersonRef

CHUNK = 500
STATUS_WORDS = {"dnd": "Account is marked do not disturb.", "not_a_fit": "Account is marked not a fit."}


def _ref(names: dict[uuid.UUID, str], user_id: uuid.UUID | None) -> PersonRef | None:
    return PersonRef(id=user_id, name=names.get(user_id, "Someone")) if user_id else None


def _deal(deal: DealRecord, names: dict[uuid.UUID, str]) -> EventReviewDeal:
    return EventReviewDeal(id=deal.id, name=deal.name, stage=deal.stage, owner=_ref(names, deal.assigned_to_id), updated_at=deal.updated_at)  # type: ignore[arg-type]


def _day(at: datetime | None) -> str:
    return f"{at:%d %b %Y}" if at else "unknown"


async def _would_start(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, people: list[ProspectRecord], partner: set[uuid.UUID]) -> tuple[int, int, dict[str, int], str | None]:
    """How many of these people a Start would pick, with the sequence page's own check (rules.checks). Reads only."""
    try:
        sequence = await get_sequence(session, actor, sequence_id)
        if not sequence.reviewed:
            return 0, 0, {}, "Pick a reviewed sequence: from the event page every step waits for the rep."
        if sequence.status != "active" or sequence.current_version_id is None:
            return 0, 0, {}, "That sequence isn't live yet."
        if await sequence_enroll.closed_to_new_people(session, sequence):
            return 0, 0, {}, "That sequence sends on its own, so nobody new can join it."
        reasons: dict[str, int] = {}
        will = 0
        mine = [p for p in people if p.company_id not in partner]
        for p in people:
            if p.company_id in partner:
                reasons[sequences.PARTNER_ONLY] = reasons.get(sequences.PARTNER_ONLY, 0) + 1
        ids = [p.id for p in mine]
        for at in range(0, len(ids), CHUNK):
            for c in await sequence_enroll.check(session, actor, sequence.id, ids[at:at + CHUNK]):
                if c.ok:
                    will += 1
                else:
                    reasons[c.reason or "Not added."] = reasons.get(c.reason or "Not added.", 0) + 1
        return will, len(people) - will, reasons, None
    except Problem as error:
        return 0, 0, {}, str(error)


async def detail(session: AsyncSession, actor: Actor, event_id: uuid.UUID, row_id: uuid.UUID, sequence_id: uuid.UUID | None = None) -> EventReviewDetail:
    row = await service.row_of(session, event_id, row_id)
    account = await session.get(AccountRecord, row.account_id) if row.account_id else None
    suggested = await session.get(AccountRecord, row.suggested_account_id) if row.suggested_account_id else None
    state = (await match.states_of(session, [row.account_id])).get(row.account_id) if row.account_id else None
    group = state.group if state else v.NEW
    deal: DealRecord | None = None
    prospected_by: list[str] = []
    people: list[ProspectRecord] = []
    flags: list[EventReviewFlag] = []
    if account is None:
        rule = "Not tied to an account in the CRM yet, so nothing is known about it." + (f" It may be {suggested.name}." if suggested else "")
    elif group == v.CUSTOMER:
        deal = await session.scalar(select(DealRecord).where(DealRecord.company_id == account.id, DealRecord.stage == WON_STAGE, DealRecord.deleted_at.is_(None)).order_by(DealRecord.updated_at.desc()).limit(1))
        rule = ""
    elif group == v.ACTIVE_DEAL:
        deal = (await match.open_deals_for_account(session, [account.id])).get(account.id)
        rule = ""
    elif group == v.PROSPECTED:
        any_deal = await session.scalar(select(DealRecord.id).where(DealRecord.company_id == account.id, DealRecord.deleted_at.is_(None)).limit(1))
        has_people = await session.scalar(select(ProspectRecord.id).where(ProspectRecord.company_id == account.id).limit(1))
        prospected_by = [w for w, ok in (("status", bool(state and state.status)), ("people", has_people is not None), ("deal", any_deal is not None)) if ok]
        said = {"status": f"its status is {state.status if state else ''}", "people": "it has people in the CRM", "deal": "it has a deal"}
        rule = "Already prospected: " + ", and ".join(said[p] for p in prospected_by) + "."
    else:
        rule = "New to Beacon: no people, no deals and no status."
    if account is not None:
        people = list((await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id == account.id).order_by(ProspectRecord.created_at, ProspectRecord.id))).all())
    owner_ids = {row.owner_ae_id, row.owner_sdr_id, account.assigned_to_id if account else None, account.sdr_id if account else None, deal.assigned_to_id if deal else None}
    names = await match.user_names(session, owner_ids)
    ae_id, sdr_id = row.owner_ae_id or (account.assigned_to_id if account else None), row.owner_sdr_id or (account.sdr_id if account else None)
    if account is None:
        flags.append(EventReviewFlag(key="loose_match" if suggested else "unmatched", label="Link the account first.", blocking=True,
                                detail=f"Suggested account: {suggested.name} (not linked until a person confirms)." if suggested else "No account in the CRM matches."))
    else:
        status = (account.account_status or "").lower()
        if status in INACTIVE_STATUSES:
            flags += [EventReviewFlag(key=status, label=STATUS_WORDS.get(status, f"Account status is {status}."), blocking=True), EventReviewFlag(key="set_aside", label="Their account is set aside.", blocking=True, detail=account.account_status_reason)]
        hold = account_holds.on(await account_holds.active(session, {account.id}, datetime.utcnow().date()), account.id)
        if hold is not None:
            flags.append(EventReviewFlag(key="hold", label="The account is on hold.", blocking=True, detail=account_holds.words(hold, account.name)))
        if await session.scalar(partner_only_ids().where(column("company_id") == account.id)) is not None:
            flags.append(EventReviewFlag(key="partner_only", label="A Partnerships-only account: never started from here.", blocking=True))
        if ae_id is None and sdr_id is None:
            flags.append(EventReviewFlag(key="no_owner", label="No AE or SDR.", blocking=False))
    stops = [rules.contact_stop(p) for p in people]
    dnc, unsub = sum(1 for s in stops if s == "do_not_contact"), sum(1 for s in stops if s == "unsubscribed")
    if dnc or unsub:
        flags.append(EventReviewFlag(key="people_stopped", label="People who must not be contacted.", blocking=False, detail=f"{dnc} do not contact, {unsub} unsubscribed."))
    summary = EventReviewPeople(total=len(people), do_not_contact=dnc, unsubscribed=unsub)
    if sequence_id is not None and people:
        partner = set((await session.scalars(partner_only_ids().where(column("company_id") == (account.id if account else None)))).all())
        summary.sequence_id = sequence_id
        summary.will_start, summary.left_out, summary.left_out_reasons, summary.note = await _would_start(session, actor, sequence_id, people, partner)
    history_rows = (await session.scalars(select(EventAccountReviewRecord).where(EventAccountReviewRecord.row_id == row.id, workspace.mine(EventAccountReviewRecord.workspace, session)).order_by(EventAccountReviewRecord.at, EventAccountReviewRecord.id))).all()
    hist_names = await match.user_names(session, {h.by_id for h in history_rows})
    history = [EventReviewHistoryLine(state=h.state, comment=h.comment, by=_ref(hist_names, h.by_id), at=h.at) for h in history_rows]  # type: ignore[arg-type]
    if deal is not None and group == v.CUSTOMER:
        rule = f"A customer: Closed Won deal {deal.name}, owner {names.get(deal.assigned_to_id, 'nobody')}."
    elif deal is not None:
        rule = f"Has an open deal: {deal.name} at {deal.stage}, owner {names.get(deal.assigned_to_id, 'nobody')}, last updated {_day(deal.updated_at)}."
    elif group in (v.CUSTOMER, v.ACTIVE_DEAL):
        rule = "A customer." if group == v.CUSTOMER else "Has an open deal."
    return EventReviewDetail(
        row_id=row.id, event_id=event_id, account_id=row.account_id, name=(account.name if account else row.raw_name) or row.raw_domain or "Unnamed company", review_state=row.review_state, group=v.NOT_ATTENDING if not row.attending else group,  # type: ignore[arg-type]
        rule=rule, deal=_deal(deal, names) if deal else None, prospected_by=prospected_by, flags=flags, suggested_id=suggested.id if suggested else None, suggested_name=suggested.name if suggested else None,
        ae=_ref(names, ae_id), sdr=_ref(names, sdr_id), people=summary, history=history, can_approve_now=account is not None,
    )  # fmt: skip
