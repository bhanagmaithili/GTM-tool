"""Whose My day a task or a follow-up is on (spec 53.4).

Only the account's own SDR or AE sees work on an account: in Sales its owners on ``companies``, in Partnerships its
partner owners on ``company_workspace``. A prospect deliberately given its own SDR still shows that SDR its follow-ups.
Work with no account, and work on a deal, keeps the rule it had.

Once a meeting with the account has been held (marked Held, so in the past and not cancelled, a no-show or moved), or a deal
on it has reached the demo-done stage or later, the account is past the demo: its prospecting (follow-ups, sequence steps,
the system's prospecting tasks) leaves My day for everyone but its AE. A booked meeting that hasn't happened, a no-show or
an open deal alone changes nothing, so the SDR can book again. Campaigns, the deal cycle and Review & send are untouched.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Boolean, String, TableClause, and_, case, column, false, func, not_, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals import stages as pipeline_settings
from gtm.modules.meetings.work import hidden_ids
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace

_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("sdr_id", UUID), column("assigned_to_id", UUID)).alias("owned_contacts")
_companies = table("companies", column("id", UUID), column("sdr_id", UUID), column("assigned_to_id", UUID))
_partner_owners = table("company_workspace", column("company_id", UUID), column("workspace", String), column("ae_id", UUID), column("sdr_id", UUID), column("status", String))
_meetings = table(
    "meetings", column("id", UUID), column("company_id", UUID), column("deal_id", UUID), column("scheduled_at"), column("status", String), column("is_internal", Boolean),
)  # fmt: skip
_deals = workspace.table("deals", column("id", UUID), column("company_id", UUID), column("stage", String), column("deleted_at"))

HELD = "completed"
# The stage from which a deal is past its demo, for each pipeline; with every open stage after it, and a win.
DEMO_DONE = ("discovery_done", "demo_done", "p_first_meeting_done")
WON = ("closed_won",)
ACCOUNT_TASKS = ("company", "account")


def past_demo_stages(settings: pipeline_settings.PipelineSettings) -> tuple[str, ...]:
    ids = [stage.id for stage in settings.stages]
    start = min((ids.index(marker) for marker in DEMO_DONE if marker in ids), default=None)
    if start is None:
        return ()
    return tuple(stage.id for stage in settings.stages[start:] if stage.group == "active" or stage.id in WON)


@dataclass(frozen=True)
class Scope:
    me: uuid.UUID
    partner: bool
    past_demo: tuple[str, ...]
    now: datetime
    marketing: bool = False  # Marketing owns programs, not contacts (D5): no prospect is "mine" there

    def _accounts(self, *, ae_only: bool = False):
        """The accounts I'm the SDR or AE of (or only the AE of), in this workspace."""
        if self.marketing:
            return select(_companies.c.id).where(false())
        if self.partner:
            owner = _partner_owners.c.ae_id == self.me if ae_only else or_(_partner_owners.c.ae_id == self.me, _partner_owners.c.sdr_id == self.me)
            # Not a fit and Do not contact (a partner account's own status) are off the working lists.
            return select(_partner_owners.c.company_id).where(_partner_owners.c.workspace == workspace.PARTNER, owner, func.coalesce(_partner_owners.c.status, "").not_in(("not_a_fit", "dnd")))
        owner = _companies.c.assigned_to_id == self.me if ae_only else or_(_companies.c.assigned_to_id == self.me, _companies.c.sdr_id == self.me)
        return select(_companies.c.id).where(owner)

    def _held(self):
        """Accounts past their demo: a meeting with them held, or a deal at demo done or later."""
        on_deal = select(_deals.c.company_id).where(_deals.c.id == _meetings.c.deal_id).correlate(_meetings).scalar_subquery()
        account = func.coalesce(_meetings.c.company_id, on_deal)
        met = select(account).where(
            _meetings.c.status == HELD, _meetings.c.scheduled_at < self.now, _meetings.c.is_internal.is_not(True), _meetings.c.id.not_in(hidden_ids()), account.is_not(None),
        )  # fmt: skip
        if not self.past_demo:
            return met
        moved_on = select(_deals.c.company_id).where(_deals.c.deleted_at.is_(None), _deals.c.stage.in_(self.past_demo), _deals.c.company_id.is_not(None))
        return met.union(moved_on)

    def _gone_quiet(self, account):
        """Prospecting on an account past its demo, for someone who isn't its AE."""
        return and_(account.is_not(None), account.in_(self._held()), account.not_in(self._accounts(ae_only=True)))

    def followups(self, contacts: TableClause):
        """On My day's ``contacts``: the prospect's SDR, or its AE when it has none, and they're on the account (or it's theirs alone).
        In Partnerships a contact's own owners are Sales', so its people are those at the accounts I'm a partner owner of (46.4)."""
        if self.marketing:
            return false()
        if self.partner:
            return and_(contacts.c.company_id.in_(self._accounts()), not_(self._gone_quiet(contacts.c.company_id)))
        mine = func.coalesce(contacts.c.sdr_id, contacts.c.assigned_to_id) == self.me
        on_account = or_(contacts.c.company_id.is_(None), contacts.c.sdr_id == self.me, contacts.c.company_id.in_(self._accounts()))
        return and_(mine, on_account, not_(self._gone_quiet(contacts.c.company_id)))

    def tasks(self):
        """On ``tasks``: assigned to me, and, on a prospect or an account, one I'm on."""
        of_contact = select(_contacts.c.company_id).where(_contacts.c.id == tasks.c.entity_id).correlate(tasks).scalar_subquery()
        account = case((tasks.c.entity_type.in_(ACCOUNT_TASKS), tasks.c.entity_id), (tasks.c.entity_type == "contact", of_contact), else_=None)
        theirs_alone = and_(tasks.c.entity_type == "contact", tasks.c.entity_id.in_(select(_contacts.c.id).where(_contacts.c.sdr_id == self.me)))
        on_account = or_(account.is_(None), account.in_(self._accounts()), theirs_alone)
        prospecting = and_(
            tasks.c.entity_type.in_(("contact", *ACCOUNT_TASKS)), tasks.c.source.is_distinct_from("deal_cycle"),
            or_(tasks.c.enrollment_id.is_not(None), func.coalesce(tasks.c.source, "") == "cadence", func.coalesce(tasks.c.task_type, "") == "system"),
        )  # fmt: skip
        return and_(tasks.c.assigned_to_id == self.me, on_account, not_(and_(prospecting, self._gone_quiet(account))))


async def scope(session: AsyncSession, me: uuid.UUID, now: datetime) -> Scope:
    settings = await pipeline_settings.load(session)
    return Scope(me=me, partner=workspace.current(session) == workspace.PARTNER, past_demo=past_demo_stages(settings), now=now, marketing=workspace.current(session) == workspace.MARKETING)

