"""An account going to new owners: its AE or SDR, and the prospects that were following the last one.

The same rule the classic assignment uses (app/services/sdr_reassignment.py): a prospect moves when it had the last owner
(or none, when ``take_empty``); one with a different owner is a deliberate split and is kept, and counted. A new SDR starts
the prospect fresh, as there (the old SDR's touches stay on the timeline). Sequence steps and open tasks follow; deals don't
(a deal's owners are the deal's own). A shared account's marketing prospects follow its marketing owners, so they stay.
Someone who has left is never written. Caller commits.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.sequences import engine
from gtm.modules.tasks import handover as task_handover
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord

_SALES_PEOPLE = "(c.lead_origin = 'marketing' OR p.lead_origin IS NULL OR p.lead_origin <> 'marketing')"
_ACCOUNT_AE = text("UPDATE companies SET assigned_to_id = :who, assigned_rep = :name, assigned_rep_name = :name, assigned_rep_email = :email, updated_at = :now WHERE id = :company")
_ACCOUNT_SDR = text("UPDATE companies SET sdr_id = :who, sdr_name = :name, sdr_email = :email, sdr_assigned_at = :now, updated_at = :now WHERE id = :company")
# Who follows: the last owner's prospects, or ones with none, as (id, their owner until now).
_FOLLOWERS = (
    "SELECT p.id, p.{slot} FROM contacts p JOIN companies c ON c.id = p.company_id WHERE c.id = :company AND "
    + _SALES_PEOPLE + " AND (p.{slot} = :was OR (:empty AND p.{slot} IS NULL)) AND p.{slot} IS DISTINCT FROM :who FOR UPDATE OF p"
)
_MOVE_AE = text("UPDATE contacts SET assigned_to_id = :who, assigned_rep_email = :email, updated_at = :now WHERE id = ANY(:ids)")
# A new SDR sees the prospect untouched: the same columns reset_contact_outreach_progress clears, with Instantly's lifetime counts kept as a baseline.
_MOVE_SDR = text(
    "UPDATE contacts p SET sdr_id = :who, sdr_name = :name, sdr_assigned_at = :now, updated_at = :now, "
    "instantly_open_baseline = coalesce(p.instantly_open_baseline, 0) + coalesce(p.email_open_count, 0), instantly_click_baseline = coalesce(p.instantly_click_baseline, 0) + coalesce(p.email_click_count, 0), "
    "email_open_count = 0, email_click_count = 0, email_last_opened_at = NULL, call_status = NULL, call_disposition = NULL, call_notes = NULL, call_last_at = NULL, next_followup_at = NULL, "
    "linkedin_status = NULL, linkedin_last_at = NULL, sequence_status = NULL, instantly_status = NULL WHERE p.id = ANY(:ids)"
)
_KEPT = (f"SELECT count(*) FROM contacts p JOIN companies c ON c.id = p.company_id WHERE c.id = :company AND {_SALES_PEOPLE} AND p.{{slot}} IS NOT NULL AND p.{{slot}} IS DISTINCT FROM :was AND p.{{slot}} IS DISTINCT FROM :who")


@dataclass
class HandedOver:
    ae_moved: int = 0
    sdr_moved: int = 0
    kept: int = 0  # prospects with a different owner of their own, left as they are


async def active_person(session: AsyncSession, user_id: uuid.UUID | None, *, sdr: bool) -> UserRecord | None:
    """The person to write, or None for nobody. Someone who has left, or isn't in sales, can't be picked."""
    if user_id is None:
        return None
    person = await session.get(UserRecord, user_id)
    if person is None or not person.is_active:
        raise Unprocessable("Pick someone who's still on the team.")
    if (person.role == "sdr") != sdr and person.role not in ("admin", "superadmin", "sales_head", "ceo"):
        raise Unprocessable("Pick an SDR for the SDR, and an AE for the AE.")
    return person


async def hand_over(session: AsyncSession, account: AccountRecord, now: datetime, *, ae: UserRecord | None = None, sdr: UserRecord | None = None, take_empty: bool = True) -> HandedOver:
    """Gives the account to ``ae`` and/or ``sdr`` (None leaves that slot as it is)."""
    done = HandedOver()
    for person, is_sdr in ((ae, False), (sdr, True)):
        if person is None:
            continue
        was = account.sdr_id if is_sdr else account.assigned_to_id
        values = {"company": account.id, "who": person.id, "name": person.name, "email": person.email, "now": now, "was": was, "empty": take_empty}
        await session.execute(_ACCOUNT_SDR if is_sdr else _ACCOUNT_AE, values)
        slot = "sdr_id" if is_sdr else "assigned_to_id"
        followers = (await session.execute(text(_FOLLOWERS.format(slot=slot)), values)).all()
        moved = [row[0] for row in followers]
        if moved:
            await session.execute(_MOVE_SDR if is_sdr else _MOVE_AE, {**values, "ids": moved})
        for contact_id, before in followers:
            await engine.follow_owner_change(session, contact_id, person.id, before)
        await task_handover.follow_account_owner(session, account.id, was, person.id, now)
        done.kept += await session.scalar(text(_KEPT.format(slot=slot)), values) or 0
        if is_sdr:
            done.sdr_moved = len(moved)
        else:
            done.ae_moved = len(moved)
    await session.flush()
    session.expire(account)
    return done
