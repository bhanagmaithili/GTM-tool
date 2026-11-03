"""Move sales deals to Partnerships (spec 46.11). Shows what it would do unless told to apply.

Each deal goes to the partner pipeline at the partner stage its sales stage maps to, and the sales stage it had is kept as a
stage note and in the stage history, like any other move. Its owner and SDR come from the partnerships team: people given
Partnerships personally (an admin who has it only by role isn't on the team), never whoever has the deal in Sales.
The account's AE and SDR are its sales owners and stay as they are (46.4). A deal already in Partnerships is left alone,
so running it twice changes nothing the second time. If any deal can't move, nothing moves.

    python -m gtm.tools.move_deals_to_partners            # the six deals of Rakesh's answer d), changing nothing
    python -m gtm.tools.move_deals_to_partners --apply    # move them
    python -m gtm.tools.move_deals_to_partners --move "Devsinc=shahruk@beacon.li,anand@beacon.li" --stage new_stage_18=p_identified
"""
from __future__ import annotations

import argparse
import asyncio
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, update

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import partner_stages, stage_notes
from gtm.modules.deals.models import DealRecord, StageHistoryRecord
from gtm.modules.deals.owners import _activities
from gtm.platform import workspace
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord, personal
from gtm.platform.types import utc_now_naive

SOURCE = "partner_move"
# Rakesh's answer d) (46.11): who has each deal in Partnerships, as (deal, owner, SDR). Hitachi Vantara's owner already has it.
DEFAULT_MOVES: tuple[tuple[str, str, str], ...] = (
    ("Hitachi Vantara", "anand@beacon.li", "shahruk@beacon.li"),
    ("Devsinc", "shahruk@beacon.li", "anand@beacon.li"),
    ("IT Convergence", "shahruk@beacon.li", "anand@beacon.li"),
    ("Utilitarian Labs", "shahruk@beacon.li", "anand@beacon.li"),
    ("Mako IT Lab", "shahruk@beacon.li", "anand@beacon.li"),
    ("TDSYNNEX", "shahruk@beacon.li", "anand@beacon.li"),
)
# The nearest partner stage to each sales stage these deals are at. A stage not here stops the run until it's given.
DEFAULT_STAGE_MAP: dict[str, str] = {"new_stage_18": "p_identified", "demo_scheduled": "p_first_meeting_scheduled"}


class Refused(Exception):
    """A deal can't move as asked; nothing is changed."""


@dataclass(frozen=True)
class Move:
    deal: str
    owner: str
    sdr: str


@dataclass
class _Plan:
    deal: Any
    account: Any
    to_stage: str
    owner: Any
    sdr: Any


def parse_move(value: str) -> Move:
    """``deal=owner,sdr``: the deal by id or company name, the two people by email."""
    deal, _, people = value.partition("=")
    owner, _, sdr = people.partition(",")
    if not (deal.strip() and owner.strip() and sdr.strip()):
        raise argparse.ArgumentTypeError(f"Give a move as deal=owner,sdr, not {value!r}.")
    return Move(deal.strip(), owner.strip().lower(), sdr.strip().lower())


def parse_stage(value: str) -> tuple[str, str]:
    sales, _, partner = value.partition("=")
    if not (sales.strip() and partner.strip()):
        raise argparse.ArgumentTypeError(f"Give a stage as sales_stage=partner_stage, not {value!r}.")
    return sales.strip(), partner.strip()


async def _person(session, email: str) -> Any:
    user = await session.scalar(select(UserRecord).where(func.lower(UserRecord.email) == email))
    if user is None or not user.is_active:
        raise Refused(f"{email} isn't someone in the CRM who's here.")
    if (await personal(session, user.id)).get(workspace.CAPABILITY) is not True:
        raise Refused(f"{user.name} ({email}) isn't on the partnerships team: Partnerships isn't given to them personally.")
    return user


async def _deal(session, key: str) -> Any:
    try:
        found = [await session.get(DealRecord, uuid.UUID(key), execution_options=workspace.ALL_WORKSPACES)]
    except ValueError:
        query = select(DealRecord).join(AccountRecord, AccountRecord.id == DealRecord.company_id).where(func.lower(AccountRecord.name) == key.lower())
        found = list((await session.scalars(query.where(DealRecord.deleted_at.is_(None)).execution_options(**workspace.ALL_WORKSPACES))).all())
    found = [deal for deal in found if deal is not None and deal.deleted_at is None]
    if len(found) != 1:
        raise Refused(f"{key}: {'no deal' if not found else f'{len(found)} deals ({', '.join(str(deal.id) for deal in found)}); give the one by id'}.")
    return found[0]


async def _names(session, ids: set[Any]) -> dict[Any, str]:
    ids.discard(None)
    return dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(list(ids))))).tuples().all()) if ids else {}


async def plan(session, moves: list[Move], stage_map: dict[str, str]) -> tuple[list[_Plan], list[str]]:
    """What each move does, checked in full before anything is written. Deals already in Partnerships are skipped."""
    partner = await partner_stages.ids(session)
    plans, skipped = [], []
    for move in moves:
        deal = await _deal(session, move.deal)
        account = await session.get(AccountRecord, deal.company_id) if deal.company_id else None
        if deal.workspace == workspace.PARTNER:
            skipped.append(f"  {deal.id} | {account.name if account else deal.name} | already in Partnerships at {deal.stage}, left as it is")
            continue
        to_stage = stage_map.get(deal.stage)
        if to_stage is None:
            raise Refused(f"{move.deal}: no partner stage for {deal.stage}. Give one with --stage {deal.stage}=<partner stage>.")
        if to_stage not in partner:
            raise Refused(f"{move.deal}: {to_stage} isn't a partner stage ({', '.join(sorted(partner))}).")
        plans.append(_Plan(deal, account, to_stage, await _person(session, move.owner), await _person(session, move.sdr)))
    return plans, skipped


async def _move(session, step: _Plan, names: dict[Any, str], now: datetime) -> None:
    deal, from_stage = step.deal, step.deal.stage
    said = (
        f"Moved to Partnerships (spec 46.11). In Sales it was at {from_stage}. "
        f"Owner {names.get(deal.assigned_to_id, 'empty')} -> {step.owner.name}; SDR {names.get(deal.sdr_id, 'empty')} -> {step.sdr.name}."
    )
    await session.execute(
        update(DealRecord).where(DealRecord.id == deal.id).values(
            workspace=workspace.PARTNER, stage=step.to_stage, stage_entered_at=now, days_in_stage=0, assigned_to_id=step.owner.id, sdr_id=step.sdr.id, updated_at=now,
        ).execution_options(synchronize_session=False, **workspace.ALL_WORKSPACES)
    )  # fmt: skip
    session.add(StageHistoryRecord(id=uuid.uuid4(), deal_id=deal.id, from_stage=from_stage, to_stage=step.to_stage, changed_by_id=None, changed_at=now, reason=said, source=SOURCE))
    keep = deal.keep_watching if deal.keep_watching in ("yes", "no", "until") else "no"
    stage_notes.add(session, deal.id, from_stage, step.to_stage, None, stage_notes.StageNoteIn(note=said, reason_category="other", keep_watching=keep, watch_until=deal.watch_until), now, moved_by="agent")
    await session.execute(_activities.insert().values(id=uuid.uuid4(), deal_id=deal.id, type="field_change", source="system", content=said, created_by_id=None, created_at=now))


async def run(session, moves: list[Move], stage_map: dict[str, str], *, apply: bool) -> list[str]:
    plans, skipped = await plan(session, moves, stage_map)
    names = await _names(session, {who for step in plans for who in (step.deal.assigned_to_id, step.deal.sdr_id)} | {who for step in plans if step.account for who in (step.account.assigned_to_id, step.account.sdr_id)})
    before = {step.deal.id: (step.deal.stage, step.deal.assigned_to_id, step.deal.sdr_id) for step in plans}
    now = utc_now_naive()
    if apply:
        for step in plans:
            await _move(session, step, names, now)
        await session.flush()
    out = [f"{'Moved' if apply else 'Would move, nothing changed'}: {len(plans)} deals to Partnerships", ""]
    for step in plans:
        stage, owner, sdr = before[step.deal.id]
        account = await session.get(AccountRecord, step.account.id, populate_existing=True) if step.account else None
        ae_sdr = f"{names.get(account.assigned_to_id, 'empty')} / {names.get(account.sdr_id, 'empty')}" if account else "no account"
        out.append(
            f"  {step.deal.id} | {account.name if account else step.deal.name} | {stage} -> {step.to_stage} | owner {names.get(owner, 'empty')} -> {step.owner.name}"
            f" | SDR {names.get(sdr, 'empty')} -> {step.sdr.name} | account AE / SDR {ae_sdr}, unchanged"
        )  # fmt: skip
    out += ["", f"Already in Partnerships, skipped: {len(skipped)}", *skipped]
    return out


async def main(moves: list[Move], stage_map: dict[str, str], apply: bool) -> None:
    async with get_session_factory()() as session:
        try:
            lines = await run(session, moves, stage_map, apply=apply)
        except Refused as refused:
            await session.rollback()
            print(f"Nothing moved: {refused}")
            await get_engine().dispose()
            raise SystemExit(1) from None
        if apply:
            await session.commit()
        else:
            await session.rollback()
    print("\n".join(lines))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--move", type=parse_move, action="append", help="deal=owner,sdr; the deal by id or company name. Repeat per deal. Default: answer d)'s six.")
    parser.add_argument("--stage", type=parse_stage, action="append", default=[], help="sales_stage=partner_stage, added to or replacing the default map.")
    args = parser.parse_args()
    chosen = args.move or [Move(*row) for row in DEFAULT_MOVES]
    asyncio.run(main(chosen, {**DEFAULT_STAGE_MAP, **dict(args.stage)}, args.apply))
