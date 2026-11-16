"""The facts and flags behind an event account: one set-based reader for the reasons panel, the bulk approval counts and the importer's split.

Every flag here comes from the rule the enrol checks already use (account status set aside, an account hold, partner-only, people who must not be contacted),
read for a whole list in a few queries instead of one per row, so 258 rows stay fast and the three screens can never disagree.
Reads only: nothing here writes.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import column, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.partner_only import partner_only_ids
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES
from gtm.modules.deals.models import DealRecord
from gtm.modules.events import accounts_match as match
from gtm.modules.events.accounts_review_schemas import EventReviewFlag
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import holds as account_holds
from gtm.modules.sequences import rules
from gtm.platform.types import utc_now_naive

CHUNK = 1000
STATUS_WORDS = {"dnd": "Account is marked do not disturb.", "not_a_fit": "Account is marked not a fit."}
ON_HOLD_DEAL = "on_hold"


@dataclass
class AccountFacts:
    account: AccountRecord
    state: match.State
    status: str
    hold: object | None
    partner_only: bool
    deal_on_hold: bool
    people: int
    do_not_contact: int
    unsubscribed: int

    @property
    def set_aside(self) -> bool:
        return self.status in INACTIVE_STATUSES


def _chunks(ids: list[uuid.UUID]) -> Iterable[list[uuid.UUID]]:
    for at in range(0, len(ids), CHUNK):
        yield ids[at:at + CHUNK]


async def facts_of(session: AsyncSession, account_ids: Iterable[uuid.UUID | None], today: datetime | None = None) -> dict[uuid.UUID, AccountFacts]:
    """Each account's group and flag facts, for the whole list at once."""
    ids = list({i for i in account_ids if i})
    if not ids:
        return {}
    day = (today or utc_now_naive()).date()
    accounts: dict[uuid.UUID, AccountRecord] = {}
    partner: set[uuid.UUID] = set()
    on_hold_deals: set[uuid.UUID] = set()
    people: dict[uuid.UUID, list[ProspectRecord]] = {}
    for part in _chunks(ids):
        accounts.update({a.id: a for a in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(part), AccountRecord.deleted_at.is_(None)))).all()})
        partner |= set((await session.scalars(partner_only_ids().where(column("company_id").in_(part)))).all())
        on_hold_deals |= set((await session.scalars(select(DealRecord.company_id).where(DealRecord.company_id.in_(part), DealRecord.stage == ON_HOLD_DEAL, DealRecord.deleted_at.is_(None)).distinct())).all())
        for p in (await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id.in_(part)))).all():
            people.setdefault(p.company_id, []).append(p)
    states = await match.states_of(session, list(accounts))
    held = await account_holds.active(session, set(accounts), day)
    out: dict[uuid.UUID, AccountFacts] = {}
    for account_id, account in accounts.items():
        stops = [rules.contact_stop(p) for p in people.get(account_id, [])]
        out[account_id] = AccountFacts(
            account=account, state=states.get(account_id) or match.State("new_to_beacon"), status=(account.account_status or "").lower(), hold=account_holds.on(held, account_id), partner_only=account_id in partner,
            deal_on_hold=account_id in on_hold_deals, people=len(stops), do_not_contact=sum(1 for s in stops if s == "do_not_contact"), unsubscribed=sum(1 for s in stops if s == "unsubscribed"),
        )  # fmt: skip
    return out


DELETED_WORDS = "This account was deleted. Link another account or ignore it."


async def deleted_ids(session: AsyncSession, account_ids: Iterable[uuid.UUID | None]) -> set[uuid.UUID]:
    """Which of these accounts have been soft-deleted (their rows can't be approved: the account is gone)."""
    ids = list({i for i in account_ids if i})
    out: set[uuid.UUID] = set()
    for part in _chunks(ids):
        out |= set((await session.scalars(select(AccountRecord.id).where(AccountRecord.id.in_(part), AccountRecord.deleted_at.is_not(None)))).all())
    return out


def flags_of(facts: AccountFacts | None, *, suggested_name: str | None, ae_id: uuid.UUID | None, sdr_id: uuid.UUID | None, account_deleted: bool = False) -> list[EventReviewFlag]:
    """The flags for one row. ``blocking`` ones stop a bulk approval; the others only tell."""
    if account_deleted:
        return [EventReviewFlag(key="account_deleted", label=DELETED_WORDS, blocking=True)]
    if facts is None:
        return [EventReviewFlag(key="loose_match" if suggested_name else "unmatched", label="Link the account first.", blocking=True,
                                detail=f"Suggested account: {suggested_name} (not linked until a person confirms)." if suggested_name else "No account in the CRM matches.")]  # fmt: skip
    account, flags = facts.account, []
    if facts.set_aside:
        flags += [EventReviewFlag(key=facts.status, label=STATUS_WORDS.get(facts.status, f"Account status is {facts.status}."), blocking=True), EventReviewFlag(key="set_aside", label="Their account is set aside.", blocking=True, detail=account.account_status_reason)]
    if facts.hold is not None:
        flags.append(EventReviewFlag(key="hold", label="The account is on hold.", blocking=True, detail=account_holds.words(facts.hold, account.name)))  # type: ignore[arg-type]
    if facts.partner_only:
        flags.append(EventReviewFlag(key="partner_only", label="A Partnerships-only account: never started from here.", blocking=True))
    if ae_id is None and sdr_id is None:
        flags.append(EventReviewFlag(key="no_owner", label="No AE or SDR.", blocking=False))
    if facts.do_not_contact or facts.unsubscribed:
        flags.append(EventReviewFlag(key="people_stopped", label="People who must not be contacted.", blocking=False, detail=f"{facts.do_not_contact} do not contact, {facts.unsubscribed} unsubscribed."))
    return flags


def blocking(flags: list[EventReviewFlag]) -> list[EventReviewFlag]:
    return [f for f in flags if f.blocking]
