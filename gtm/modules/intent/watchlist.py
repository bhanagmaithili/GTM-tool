"""Keeping the watchlist in step with deals, the Account Backlog and every other account (spec 7.2 and 15.1).

Every live account with a real domain is on it (Rakesh, 4 Nov: no stage is left out), in the segment its most urgent record
gives it. One with no deal is warm if someone owns it and longtail if nobody does. Left out are only people's decisions: do not
target, Not a fit and DND accounts, keep watching = no, junk, and systems integrators (Partnership sourcing has its own).

The tick compares what deals say with what's on the list instead of each stage writer calling a hook, so the board, bulk
moves, Zippy and automations are all covered, and a writer added later can't forget to. A deal joins, moves segment or
leaves within a minute of changing.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import excluded as excluded_companies
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.accounts.vocabulary import AGENCY_TAG, INACTIVE_STATUSES
from gtm.modules.intent.models import IntentAlertRecord, IntentWatchRecord
from gtm.modules.intent.vocabulary import CHECKED_SEGMENTS, ENTERED_RECENTLY_DAYS, JUNK_TAG, MQL_STAGE, SEGMENT_ORDER, is_watching, segment_of_deal
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.vocabulary import UNASSIGNED_STATUSES
from gtm.modules.intent import partner_watch
from gtm.modules.sourcing import returning
from gtm.modules.sourcing.settings import load as load_settings

_w = IntentWatchRecord
# The stage a watched account with no deal shows.
NO_DEAL = "no_deal"


@dataclass
class _Candidate:
    domain: str
    segment: str
    stage: str
    company_id: uuid.UUID | None
    company_name: str
    deal_id: uuid.UUID | None = None
    sourcing_account_id: uuid.UUID | None = None
    entered: date | None = None
    reason: str = "entered_stage"
    workspace: str = "sales"


RETURNED = "returned"  # a returning account that re-qualified (sourcing/returning.py)


def now_of(today: date) -> datetime:
    return datetime(today.year, today.month, today.day)


def _better(new: _Candidate, old: _Candidate | None) -> bool:
    """The company's most urgent record speaks for it; of equals, the one that moved last."""
    if old is None:
        return True
    ranks = (SEGMENT_ORDER.index(new.segment), SEGMENT_ORDER.index(old.segment))
    return ranks[0] < ranks[1] or (ranks[0] == ranks[1] and (new.entered or date.min) > (old.entered or date.min))


async def _candidates(session: AsyncSession, today: date, partner: bool = False) -> tuple[dict[str, _Candidate], set[str], list[uuid.UUID]]:
    """What should be on the list, by domain, the domains that must never be, and flagged deals someone asked not to watch."""
    pipeline = await deal_stages.load(session)
    groups = {stage.id: stage.group for stage in pipeline.stages}
    deals = (await session.execute(
        select(DealRecord.id, DealRecord.stage, DealRecord.stage_entered_at, DealRecord.created_at, DealRecord.revisit_date, DealRecord.do_not_target, DealRecord.tags,
               DealRecord.motion_fit, DealRecord.keep_watching, DealRecord.watch_until, DealRecord.high_intent, AccountRecord.id.label("company_id"), AccountRecord.name, AccountRecord.domain, AccountRecord.disposition)
        .join(AccountRecord, AccountRecord.id == DealRecord.company_id)
        .where(DealRecord.deleted_at.is_(None), AccountRecord.deleted_at.is_(None), DealRecord.pipeline_type == "deal")
    )).all()  # fmt: skip
    found: dict[str, _Candidate] = {}
    excluded: set[str] = set()
    # Not watched because someone said so, or it's Partnerships': the account doesn't come back as one with no deal.
    kept_out: set[str] = set()
    not_watched: list[uuid.UUID] = []
    for deal in deals:
        domain = root_domain(deal.domain)
        if not domain:
            continue
        if deal.do_not_target or deal.disposition == "do_not_target":
            excluded.add(domain)
            continue
        if not is_watching(deal.keep_watching, deal.watch_until, today):
            if deal.high_intent:
                not_watched.append(deal.id)
            kept_out.add(domain)
            continue
        if JUNK_TAG in (deal.tags or []) or deal.motion_fit == "M3":
            kept_out.add(domain)
            continue  # Junk isn't tracked, and a systems integrator belongs to Partnership sourcing.
        entered = (deal.stage_entered_at or deal.created_at).date() if (deal.stage_entered_at or deal.created_at) else None
        # A stage nobody's mapped is still watched, at the back.
        segment = segment_of_deal(deal.stage, groups.get(deal.stage), entered, deal.revisit_date, today) or "longtail"
        candidate = _Candidate(domain, segment, deal.stage, deal.company_id, deal.name, deal_id=deal.id, entered=entered, reason="mql_gate" if deal.stage == MQL_STAGE else "entered_stage")
        if _better(candidate, found.get(domain)):
            found[domain] = candidate
    # A returning account being re-qualified, or one that didn't qualify, isn't watched for itself; its deals still are (Rakesh, 5 Nov).
    blocked = set((await session.scalars(returning.unwatched_ids())).all())
    # A backlog row whose account was deleted or merged away doesn't keep it watched: the account's gone (5 Nov).
    rows = (await session.execute(
        select(SourcingAccountRecord.id, SourcingAccountRecord.domain, SourcingAccountRecord.company_name, SourcingAccountRecord.company_id, SourcingAccountRecord.status, SourcingAccountRecord.backlog_at, SourcingAccountRecord.section)
        .outerjoin(AccountRecord, AccountRecord.id == SourcingAccountRecord.company_id)
        .where(SourcingAccountRecord.status.in_(UNASSIGNED_STATUSES), SourcingAccountRecord.is_test.is_(False), or_(SourcingAccountRecord.company_id.is_(None), AccountRecord.deleted_at.is_(None)))
    )).all()  # fmt: skip
    for row in rows:
        if not root_domain(row.domain) or row.company_id in blocked or (partner and row.section == "partner"):
            continue
        candidate = _Candidate(row.domain, "hot", row.status, row.company_id, row.company_name, sourcing_account_id=row.id, entered=row.backlog_at.date() if row.backlog_at else None, reason="approved")
        if _better(candidate, found.get(row.domain)):
            found[row.domain] = candidate
    # Agency accounts the migration looked at and left with Agency come up on the warm schedule (spec 31.8).
    agency = (await session.execute(select(AccountRecord.id, AccountRecord.name, AccountRecord.domain).where(AccountRecord.priority_tag == AGENCY_TAG, AccountRecord.deleted_at.is_(None)))).all()
    for company in agency:
        domain = root_domain(company.domain)
        if domain and company.id not in blocked and _better(_Candidate(domain, "warm", AGENCY_TAG, company.id, company.name), found.get(domain)):
            found[domain] = _Candidate(domain, "warm", AGENCY_TAG, company.id, company.name)
    # Everything else: an account with no deal (or none we watch) is still on the list.
    accounts = (await session.execute(
        select(AccountRecord.id, AccountRecord.name, AccountRecord.domain, AccountRecord.disposition, AccountRecord.assigned_to_id, AccountRecord.sdr_id)
        .where(AccountRecord.deleted_at.is_(None), func.coalesce(func.lower(AccountRecord.account_status), "").not_in(INACTIVE_STATUSES))
    )).all()  # fmt: skip
    for company in accounts:
        domain = root_domain(company.domain)
        if not domain or domain in found or domain in kept_out or company.id in blocked:
            continue
        if company.disposition == "do_not_target":
            excluded.add(domain)
            continue
        found[domain] = _Candidate(domain, "warm" if company.assigned_to_id or company.sdr_id else "longtail", NO_DEAL, company.id, company.name, reason="account")
    # A returning account that qualified is checked for intent, to see if it can be warmed up: cold and DND too (Rakesh, 5 Nov).
    qualified = returning.watched(now_of(today)).subquery()
    for company in (await session.execute(
        select(AccountRecord.id, AccountRecord.name, AccountRecord.domain, AccountRecord.disposition, qualified.c.approved_at)
        .join(qualified, qualified.c.company_id == AccountRecord.id).where(AccountRecord.deleted_at.is_(None))
    )).all():  # fmt: skip
        domain = root_domain(company.domain)
        if not domain or domain in kept_out or company.disposition == "do_not_target":
            continue
        candidate = _Candidate(domain, "hot", RETURNED, company.id, company.name, entered=company.approved_at.date(), reason=RETURNED)
        if _better(candidate, found.get(domain)):
            found[domain] = candidate
    # An excluded company (a competitor, a partner-led one) is not looked up for intent in Sales unless a deal of ours is on it: deals stay as they are.
    for domain in await excluded_companies.domains(session):
        if domain in found and found[domain].deal_id is None:
            del found[domain]
    if partner:
        # Partnerships' own accounts, segments and exclusions. A Sales deal on the same company keeps it in Sales; anything else (the account-only rows the
        # Sales agent was watching under the wrong segments) moves to the partner runner.
        for domain, candidate in (await partner_watch.candidates(session, today, lambda *a, **k: _Candidate(*a, workspace="partner", **k))).items():
            if domain not in excluded and (found.get(domain) is None or found[domain].deal_id is None):
                found[domain] = candidate
    return found, excluded, not_watched


async def _clear_high_intent(session: AsyncSession, deal_id: uuid.UUID, now: datetime, note: str) -> None:
    await session.execute(update(DealRecord).where(DealRecord.id == deal_id, DealRecord.high_intent.is_(True)).values(high_intent=False, high_intent_payload=None))
    await session.execute(update(IntentAlertRecord).where(IntentAlertRecord.deal_id == deal_id, IntentAlertRecord.status == "open").values(status="resolved", resolved_at=now, resolved_note=note))


async def reconcile(session: AsyncSession, now: datetime) -> dict[str, int]:
    """Bring the list in step. Safe to run every minute: it writes only what's different."""
    today = now.date()
    partner_on = bool(((await load_settings(session)).intent or {}).get("partner_intent_enabled"))
    found, excluded, not_watched = await _candidates(session, today, partner_on)
    existing = {row.domain: row for row in (await session.scalars(select(_w))).all()}
    tally = {"added": 0, "moved": 0, "removed": 0}
    for deal_id in not_watched:
        await _clear_high_intent(session, deal_id, now, "Marked not to watch")
    for domain, row in existing.items():
        if domain in found and domain not in excluded:
            continue
        if row.queued_run_id or row.trigger_reason == "manual":
            continue  # Someone asked for a check. It finishes, and the row goes next time.
        if domain in excluded and row.deal_id:
            await _clear_high_intent(session, row.deal_id, now, "Marked do not target")
        await session.delete(row)
        tally["removed"] += 1
    for domain, candidate in found.items():
        if domain in excluded:
            continue
        row = existing.get(domain)
        if row is None:
            recent = candidate.entered is not None and today - candidate.entered <= timedelta(days=ENTERED_RECENTLY_DAYS)
            triggered = candidate.segment in CHECKED_SEGMENTS and (recent or candidate.reason == "mql_gate")
            session.add(IntentWatchRecord(
                domain=domain, company_name=candidate.company_name, company_id=candidate.company_id, deal_id=candidate.deal_id, sourcing_account_id=candidate.sourcing_account_id,
                segment=candidate.segment, stage=candidate.stage, workspace=candidate.workspace, trigger_reason=candidate.reason if triggered else None, triggered_at=now if triggered else None,
                sweep_state={}, created_at=now, updated_at=now,
            ))  # fmt: skip
            tally["added"] += 1
            continue
        moved_stage = row.stage != candidate.stage
        record_changed = row.deal_id != candidate.deal_id or row.sourcing_account_id != candidate.sourcing_account_id
        if not (moved_stage or record_changed or row.workspace != candidate.workspace or row.segment != candidate.segment or row.company_id != candidate.company_id or row.company_name != candidate.company_name):
            continue
        # Moving into active work or a win means someone's on it: the alert has done its job (spec 7.2).
        if moved_stage and row.deal_id and candidate.segment in ("active", "client") and row.segment != candidate.segment:
            await _clear_high_intent(session, row.deal_id, now, "Deal moved on")
        # Dropping to no deal (a deal closed or deleted, a backlog row assigned) isn't news: the account waits for its turn.
        if moved_stage and candidate.segment in CHECKED_SEGMENTS and candidate.stage != NO_DEAL and not row.trigger_reason:
            row.trigger_reason, row.triggered_at = candidate.reason, now
        row.workspace = candidate.workspace
        row.segment, row.stage, row.deal_id, row.sourcing_account_id, row.company_id, row.company_name, row.updated_at = (
            candidate.segment, candidate.stage, candidate.deal_id, candidate.sourcing_account_id, candidate.company_id, candidate.company_name, now,
        )  # fmt: skip
        tally["moved"] += 1
    if not_watched or any(tally.values()):
        await session.commit()
    return tally


async def partner_preview(session: AsyncSession, now: datetime) -> list[dict[str, str | None]]:
    """The dry run for turning partner intent on: every account that would be checked by the partner runner, what it is on the list as now, and where it moves. Writes nothing."""
    found, excluded, _ = await _candidates(session, now.date(), True)
    existing = {row.domain: row for row in (await session.scalars(select(_w))).all()}
    out = []
    for domain, candidate in sorted(found.items()):
        if candidate.workspace != "partner" or domain in excluded:
            continue
        now_row = existing.get(domain)
        out.append({
            "domain": domain, "company": candidate.company_name, "stage": candidate.stage, "segment": candidate.segment,
            "on_list_now": None if now_row is None else f"{now_row.workspace}/{now_row.segment}", "change": "added" if now_row is None else ("moves from Sales" if now_row.workspace != "partner" else "already partner"),
        })  # fmt: skip
    return out
