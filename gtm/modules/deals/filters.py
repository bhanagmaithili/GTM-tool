"""Board filters, with the classic Pipeline's exact rules (Pipeline.tsx filteredDealBoard).

The classic page loaded every deal and filtered in the browser. Here the same
rules run on the server, over a few hundred live deals, so the board, the
table, the counts and every CSV export always describe the same deals.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from gtm.modules.deals.name_check import needs_a_look
from gtm.modules.deals.owners import FORMER
from gtm.modules.dealcycle.vocabulary import NO_MOMENTUM_STAGES
from gtm.modules.intent.vocabulary import JUNK_TAG

UNASSIGNED = "__unassigned__"
ANY_MARKETING, NOT_MARKETING, MARKED_JUNK = "__any__", "__none__", "__junk__"
NOT_SET, UNKNOWN_SOURCE = "unassigned", "unknown"
STALE_DAYS = 14
_CHANNEL_KEY = re.compile(r"[a-z0-9_]+")

_AMERICA = {"us", "usa", "united states", "united states of america", "na", "north america", "america", "americas",
            "latam", "latin america", "canada", "mexico"}  # fmt: skip


def region(raw: str | None) -> str:
    """Free-text geography as India, America or Rest of the World ("" when unset)."""
    value = (raw or "").strip().lower()
    if not value:
        return ""
    if value in _AMERICA:
        return "America"
    return "India" if value in {"india", "in"} else "Rest of the World"


def marketing_parts(value: str | None) -> tuple[str, str]:
    """ "events:SaaStr" → ("events", "SaaStr"); "linkedin_ads:Q4 Lead Gen" → ("linkedin_ads", "Q4 Lead Gen"); "google_ads" → ("google_ads", "").

    Channel keys are slugs, so older free text with a colon in it ("Partner: Acme") stays whole.
    """
    if not value:
        return "", ""
    base, sep, detail = value.partition(":")
    if sep and _CHANNEL_KEY.fullmatch(base):
        return base, detail
    return value, ""


@dataclass(frozen=True)
class DealFilters:
    q: str | None = None
    mine_for: uuid.UUID | None = None
    stages: tuple[str, ...] = ()
    owners: tuple[str, ...] = ()
    sdrs: tuple[str, ...] = ()
    geographies: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    marketing: tuple[str, ...] = ()
    events: tuple[str, ...] = ()
    priorities: tuple[str, ...] = ()
    healths: tuple[str, ...] = ()
    close: tuple[str, ...] = ()
    close_month: str | None = None
    next_step: tuple[str, ...] = ()
    activity: tuple[str, ...] = ()
    engagement: tuple[str, ...] = ()
    contacts: tuple[str, ...] = ()
    committed: bool = False
    close_passed: bool = False
    needs_attention: bool = False
    needs_a_move: bool = False
    stalled: bool = False
    high_intent: bool = False
    name_mismatch: bool = False
    meddpicc_pending: bool = False
    waiting_on_head_of_sales: bool = False
    account_id: uuid.UUID | None = None
    partner_types: tuple[str, ...] = ()
    platforms: tuple[str, ...] = ()
    tiers: tuple[str, ...] = ()
    plan_ids: frozenset[uuid.UUID] | None = None  # the deals behind a Quota figure (gtm.modules.plan.links)


def _slot(values: tuple[str, ...], person: Any) -> bool:
    """Someone who's left counts as nobody (spec 45.5), though their own id still finds their deals."""
    gone = person is None or person.name == FORMER
    return (gone and UNASSIGNED in values) or (person is not None and str(person.id) in values)


def no_meeting_date(card: Any) -> bool:
    """An open deal that should have a date of meeting by now. Reprospect and Marketing leads haven't got that far."""
    return not card.is_closed and card.close_date_est is None and card.stage not in NO_MOMENTUM_STAGES


def close_date_passed(card: Any, today: date) -> bool:
    """Only where the stage shows a close date: a date left on any other stage isn't one the rep can see to fix."""
    return not card.is_closed and card.shows_close_date and bool(card.close_date) and card.close_date < today


def _close_ok(card: Any, wanted: tuple[str, ...], today: date) -> bool:
    if card.is_closed:
        return False
    if "missing" in wanted and no_meeting_date(card):
        return True
    if card.close_date_est is None:
        return False
    when = card.close_date_est
    return (
        ("overdue" in wanted and when < today)
        or ("this_week" in wanted and today <= when <= today + timedelta(days=7))
        or ("next_30" in wanted and today <= when <= today + timedelta(days=30))
    )


def matches(card: Any, f: DealFilters, today: date) -> bool:
    """The filters that need only the deal row."""
    if f.plan_ids is not None and card.id not in f.plan_ids:
        return False
    if f.q and f.q.strip():
        needle = f.q.strip().lower()
        if needle not in card.name.lower() and needle not in (card.account_name or "").lower():
            return False
    if f.mine_for and f.mine_for not in (card.owner_id, card.sdr_id):
        return False
    if f.stages and card.stage not in f.stages:
        return False
    # The person, not the column: an id left behind by someone who no longer exists shows nobody, so it's Unassigned.
    if f.owners and not _slot(f.owners, card.owner):
        return False
    if f.sdrs and not _slot(f.sdrs, card.sdr):
        return False
    if f.geographies:
        geo = region(card.geography)
        if not ((not geo and "unassigned" in f.geographies) or (geo and geo in f.geographies)):
            return False
    if f.tags and not set(card.tags) & set(f.tags):
        return False
    if f.sources and card.source_choice not in f.sources:
        return False
    if f.marketing:
        base = marketing_parts(card.marketing_source)[0]
        channel = NOT_MARKETING in f.marketing if not base else ANY_MARKETING in f.marketing or base in f.marketing
        if not channel and not (MARKED_JUNK in f.marketing and JUNK_TAG in card.tags):
            return False
    if f.events:
        base, detail = marketing_parts(card.marketing_source)
        if base != "events" or detail.strip().lower() not in {event.lower() for event in f.events}:
            return False
    if f.priorities and (card.priority or NOT_SET) not in f.priorities:
        return False
    if f.healths and (card.health or "unknown").lower() not in f.healths:
        return False
    if f.close and not _close_ok(card, f.close, today):
        return False
    if f.close_month and (card.close_date_est.isoformat()[:7] if card.close_date_est else "") != f.close_month:
        return False
    if f.close_passed and not close_date_passed(card, today):
        return False
    if f.next_step:
        has = bool((card.next_step or "").strip())
        if not (("has" in f.next_step and has) or ("missing" in f.next_step and not has)):
            return False
    if f.contacts and not (("has" in f.contacts and card.contact_count > 0) or ("missing" in f.contacts and card.contact_count == 0)):
        return False
    if f.committed and (card.is_closed or not card.commit):
        return False
    if f.high_intent and not card.deal.high_intent:
        return False
    if f.name_mismatch and not needs_a_look(card.deal.name, card.account_name, card.deal.company_id, card.deal.name_confirmed):
        return False
    if f.meddpicc_pending and not card.meddpicc_pending:
        return False
    if f.waiting_on_head_of_sales and not card.waiting_on_head_of_sales:
        return False
    return not (f.stalled and not card.stalled)


def last_touch(card: Any) -> datetime | None:
    """The latest touch on either side (an email, call, message or meeting, by the engagement rules)."""
    summary = card.summary
    return max((e.at for e in (summary.last_rep, summary.last_client) if e), default=None) if summary else None


def waiting_on_us(card: Any) -> bool:
    return bool(card.summary and card.summary.state == "waiting_on_us")


def needs_attention(card: Any, now: datetime) -> bool:
    """The Pipeline's chip: an open deal with a client waiting on us, or a next step that's overdue."""
    if card.is_closed:
        return False
    return waiting_on_us(card) or bool(card.next_step_due_at and card.next_step_due_at < now)


def needs_a_move(card: Any, now: datetime) -> bool:
    """My day's wider net: also no next step, no contact, or no touch in 14 days and no meeting booked."""
    if card.is_closed:
        return False
    if not (card.next_step or "").strip() or card.contact_count == 0 or waiting_on_us(card):
        return True
    if card.next_step_due_at and card.next_step_due_at < now:
        return True
    if card.summary and card.summary.next_meeting:
        return False
    touched = last_touch(card)
    return touched is None or (now - touched).total_seconds() / 86_400 >= STALE_DAYS


ACTIVITY_TAGS = ("engaged", "gone_quiet", "chasing", "cooling")  # The cards' own tags, also offered under Activity.


def activity_matches(card: Any, choice: str, now: datetime) -> bool:
    """One Activity choice: "none" (never touched), a "7d"-style window since the last touch, or a card tag (open deals only)."""
    if choice in ACTIVITY_TAGS:
        return not card.is_closed and card.summary is not None and card.summary.state == choice
    touched = last_touch(card)
    if choice == "none" or touched is None:
        return choice == "none" and touched is None
    return (now - touched).total_seconds() / 86_400 >= int(choice.removesuffix("d"))


def matches_engagement(card: Any, f: DealFilters, now: datetime) -> bool:
    """The filters that need the engagement summary. Engagement states are for open deals: a closed one is in none."""
    if f.activity and not any(activity_matches(card, choice, now) for choice in f.activity):
        return False
    if f.engagement and (card.is_closed or card.summary is None or card.summary.state not in f.engagement):
        return False
    if f.needs_a_move and not needs_a_move(card, now):
        return False
    return not (f.needs_attention and not needs_attention(card, now))
