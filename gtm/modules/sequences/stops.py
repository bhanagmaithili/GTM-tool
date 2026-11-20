"""The stops an account's own AE or SDR (or an admin) can add someone past, and how a campaign carries on afterwards (Rakesh, 5 Nov 2026).

A person marked do not contact, who opted out, replied or said no, or whose account is marked do not contact, can join a reviewed
campaign when the account's AE or SDR says why: the reason goes on their timeline and in the access log, naming the opt-out. Every
email still waits for a rep's approval. A bounced address, a finance title and a deleted account can't be let past: nothing can be
delivered, or nothing is targeted.
"""
from __future__ import annotations

import uuid
from collections.abc import Collection
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform.access_log import AccessEventRecord

OVERRIDE = "sequence_override"
# contact_stop's answers that can be let past; "bounced" can't. An account marked do not contact is the blocker "account_dnd".
LET_PAST = ("do_not_contact", "unsubscribed", "not_interested", "replied", "meeting_booked")
ACCOUNT_DND = "account_dnd"
REASONS = {
    "do_not_contact": "Marked do not contact.", "unsubscribed": "Opted out of email.", "bounced": "Their email bounced.", "meeting_booked": "A meeting is already booked.",
    "not_interested": "Marked not interested.", "replied": "They've already replied.", ACCOUNT_DND: "Their account is marked do not contact.",
}  # fmt: skip
# Demo done and every open stage after it, to closed: an account with a deal here keeps its teammates' outreach as a blocker.
# A deal at one of these stages (the first meeting booked or held, before a demo) holds the people on the call, not the whole account
# (Rakesh, 12 Nov 2026). From Demo scheduled on, an open deal holds as it always has.
DISCOVERY_STAGES = ("discovery_scheduled", "discovery_done")
DEAL_STAGES_HOLDING = ("demo_done", "qualified_lead", "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "workshop", "msa_review")


def on_the_account(actor_id: uuid.UUID, account: Any) -> bool:
    """The account's mapped AE or SDR (``account`` is anything with assigned_to_id and sdr_id: the account, or a partner pair)."""
    return account is not None and actor_id in {account.assigned_to_id, account.sdr_id}


def may_let_past(actor_id: uuid.UUID, is_admin: bool, account: Any) -> bool:
    return is_admin or on_the_account(actor_id, account)


def stop_words(contact: Any, stop: str) -> str:
    """The stop in plain words, with what was recorded about it: the reason and the day, when we have them."""
    base = REASONS[stop].rstrip(".")
    note = (getattr(contact, "do_not_contact_reason", None) or "").strip().rstrip(".") if stop == "do_not_contact" else ""
    at = getattr(contact, "do_not_contact_at", None) if stop == "do_not_contact" else None
    when = f" on {at:%d %b}" if isinstance(at, datetime) else ""
    return f"{base}{when}{f': {note}' if note else ''}."


async def let_past(session: AsyncSession, enrollment_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, set[str]]:
    """For each enrollment, the blockers someone chose to start it past. The access log can't be edited, so it's what says so."""
    if not enrollment_ids:
        return {}
    rows = await session.execute(select(AccessEventRecord.target_id, AccessEventRecord.detail).where(
        AccessEventRecord.action == OVERRIDE, AccessEventRecord.target_id.in_([str(one) for one in enrollment_ids])))  # fmt: skip
    found: dict[uuid.UUID, set[str]] = {}
    for target, detail in rows.all():
        found.setdefault(uuid.UUID(target), set()).update((detail or {}).get("blockers") or [])
    return found


async def past_optout(session: AsyncSession, enrollment_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """Which of these enrollments were started past a do not contact: their address can be mailed, and the flag doesn't end them."""
    return {one for one, blockers in (await let_past(session, enrollment_ids)).items() if "do_not_contact" in blockers or "unsubscribed" in blockers or ACCOUNT_DND in blockers}


# Each pipeline's own stage rule (outreach/deal_stage_rule.py) and its switch in the outreach settings. A workspace not listed has none.
STAGE_RULE_SWITCH = {"sales": "pause_on_demo", "partner": "pause_on_partner_stage"}


def beyond_own_rule(conf: dict, side: str | None, column: Any) -> list[Any]:
    """What narrows the two older account-wide stops (a meeting, or a new deal, at the account ends everyone's campaign there) for a campaign of ``side``.

    While that pipeline's own stage rule is on, the rule decides what its own deals and meetings do to its own campaigns (a demo pauses only the people on
    the deal; Qualified lead ends the rest), so those no longer end them: only a meeting or deal of ANOTHER workspace still does. For every other campaign
    nothing is narrowed and the older stops hold in full: a Partnerships or Marketing campaign is not covered by Sales' rule being on (21 Nov 2026: from
    09:26 IST that day Sales' switch had lifted the older stops for every workspace's campaigns, which this puts right).
    """
    key = STAGE_RULE_SWITCH.get(side or "")
    on = bool(key) and bool({**((conf or {}).get("outreach") or {})}.get(key))
    return [column.is_distinct_from(side)] if on else []
