"""Which meetings are a rep's work.

A customer's delivery calls, what someone chose to ignore, a call with nobody outside Beacon on it and a meeting with no
account or deal stay on the calendar and in the account's history, and ask nothing of anyone: no place on My Day or the
meetings list, no outcome, no brief, no credits, no new deal, no reports. Linking a meeting to an account brings it back.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import Boolean, Integer, String, and_, column, false, func, literal_column, or_, select, table, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle.vocabulary import CLOSED, WON_STAGE
from gtm.modules.meetings.models import MeetingIgnoreRecord
from gtm.platform.domains import OUR_DOMAINS, TEST_PROSPECT_PATTERN
from gtm.platform import workspace

Span = Literal["one", "days_30", "days_60", "forever"]

_DAYS = {"days_30": 30, "days_60": 60}
_r = MeetingIgnoreRecord
# An alias, so these subqueries never get mixed up with the meetings table of whichever query they're added to.
_m = table(
    "meetings", column("id", UUID(as_uuid=True)), column("title", String), column("company_id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)),
    column("scheduled_at"), column("status", String), column("external_source", String), column("external_source_id", String), column("owner_user_id", UUID(as_uuid=True)),
    column("is_internal", Boolean), column("attendees", JSONB),
).alias("work_meeting")  # fmt: skip
_d = workspace.table("deals", column("id", UUID(as_uuid=True)), column("company_id", UUID(as_uuid=True)), column("stage", String), column("stage_entered_at"), column("deleted_at"))
_c = table("contacts", column("id", UUID(as_uuid=True)), column("company_id", UUID(as_uuid=True)))
# Google names each meeting of a repeating invite after its series: abc123_20261209T150000Z.
_REPEATS = re.compile(r"^(.+)_\d{8}(?:T\d{6}Z)?$")
_REPEATS_SQL = r"_[0-9]{8}(T[0-9]{6}Z)?$"
# On a customer with something else open, a repeating call with one of these in its title is still selling.
_SELLING = "intro|introduction|introductory|discovery|demo|poc|pov|pilot|proposal|pricing|commercials?|negotiation|expansion|upsell|renewal|business case"
_SALE_WORDS = rf"\m({_SELLING})\M"
# Enough to keep a one-off with no account in front of its owner, though not to call a customer's repeating call a sale.
_LINK_WORDS = rf"\m({_SELLING}|walkthrough|deep[ -]?dive|evaluation|presentation)\M"
# The words reps use for a slot they've blocked. "Hold" needs its colon or dash, as it's an ordinary word in a title otherwise.
_HOLD_WORDS = r"\m(placeholder|place holder|blocker|tentative|block for)\M|\mhold\s*[:–—-]"
MANY_COMPANIES = 3
# Everyone on the invite with an address, leaving out meeting rooms and shared calendars, which are Google's and nobody's.
# Every name below is qualified, as an unqualified one can reach out to a table of whichever query this is added to.
_PEOPLE = """
    SELECT lower(trim(person.entry ->> 'email')) AS address
    FROM jsonb_array_elements(CASE WHEN jsonb_typeof(CAST(work_meeting.attendees AS jsonb)) = 'array' THEN CAST(work_meeting.attendees AS jsonb) ELSE CAST('[]' AS jsonb) END) AS person(entry)
    WHERE lower(trim(person.entry ->> 'email')) LIKE '%@%' AND lower(trim(person.entry ->> 'email')) !~ '@([a-z0-9.-]+[.])?calendar[.]google[.]com$'
"""
_OURS = ", ".join(f"'{domain}'" for domain in sorted(OUR_DOMAINS))
_WORKSPACE_DOMAINS = """
    SELECT lower(regexp_replace(trim(listed.domain), '^www[.]', ''))
    FROM workspace_settings AS settings, jsonb_array_elements_text(COALESCE(CAST(settings.internal_domains AS jsonb), CAST('[]' AS jsonb))) AS listed(domain)
    WHERE settings.id = 1
"""
# The same rule as gtm.platform.domains: our domains and the workspace's, except that a test prospect counts as outside.
_OUTSIDE = f"""(invited.address ~ '{TEST_PROSPECT_PATTERN}' OR NOT (
    split_part(invited.address, '@', 2) IN ({_OURS}) OR split_part(invited.address, '@', 2) LIKE 'beaconli.%'
    OR regexp_replace(split_part(invited.address, '@', 2), '^www[.]', '') IN ({_WORKSPACE_DOMAINS})
))"""
_HAS_PEOPLE = literal_column(f"EXISTS ({_PEOPLE})", Boolean)
_HAS_OUTSIDER = literal_column(f"EXISTS (SELECT 1 FROM ({_PEOPLE}) AS invited WHERE {_OUTSIDE})", Boolean)
_OUTSIDE_COMPANIES = literal_column(f"(SELECT count(DISTINCT split_part(invited.address, '@', 2)) FROM ({_PEOPLE}) AS invited WHERE {_OUTSIDE})", Integer)


def series_of(source_id: str | None) -> str | None:
    found = _REPEATS.match(source_id or "")
    return found.group(1) if found else None


def _customer_call():
    """After the account's deal was won, so what came before is still the sale that won it. Then a repeating invite is delivery unless its title says it's still selling. A one-off is too, if nothing else is open and it isn't tied to another deal, as an open deal can be a real upsell and one that was lost or put on hold was one."""
    account = func.coalesce(_m.c.company_id, select(_d.c.company_id).where(_d.c.id == _m.c.deal_id).correlate(_m).scalar_subquery())
    live = _d.c.deleted_at.is_(None)
    since_won = select(_d.c.id).where(_d.c.company_id == account, _d.c.stage == WON_STAGE, live, or_(_d.c.stage_entered_at.is_(None), _d.c.stage_entered_at <= _m.c.scheduled_at)).correlate(_m).exists()
    nothing_open = account.not_in(select(_d.c.company_id).where(_d.c.stage.not_in(CLOSED), _d.c.company_id.is_not(None), live))
    on_another_deal = select(_d.c.id).where(_d.c.id == _m.c.deal_id, _d.c.stage != WON_STAGE, live).correlate(_m).exists()
    repeats = and_(_m.c.external_source_id.op("~")(_REPEATS_SQL), func.coalesce(_m.c.title, "").op("!~*")(_SALE_WORDS))
    return and_(since_won, or_(and_(nothing_open, ~on_another_deal), repeats))


def _not_flagged():
    return func.coalesce(_m.c.is_internal, false()).is_(False)


def _internal():
    """Nobody outside Beacon on the invite, though it isn't marked internal. A row with no attendee data says nothing either way."""
    return and_(_not_flagged(), _HAS_PEOPLE, ~_HAS_OUTSIDER)


def _unlinked():
    """No account and no deal, so nothing to credit or brief. Something a person added by hand is theirs to keep, and one marked internal already has its own list."""
    has_deal = select(_d.c.id).where(_d.c.id == _m.c.deal_id, _d.c.deleted_at.is_(None)).correlate(_m).exists()
    return and_(_m.c.company_id.is_(None), ~has_deal, func.coalesce(_m.c.external_source, "manual") != "manual", _not_flagged())


def _many_companies():
    return _OUTSIDE_COMPANIES >= MANY_COMPANIES


def _covers():
    """It names this meeting or its Google series, or has the same title on the same account, which is how a tl;dv copy with no series is found. With no account, it has to be the same person's calendar too."""
    series = func.regexp_replace(_m.c.external_source_id, _REPEATS_SQL, "")
    same_title = and_(
        _r.title_key == func.lower(func.trim(_m.c.title)),
        _r.company_id.is_not_distinct_from(_m.c.company_id),
        or_(_r.company_id.is_not(None), _r.owner_user_id.is_not_distinct_from(_m.c.owner_user_id)),
    )
    return or_(_r.meeting_id == _m.c.id, _r.series_key == series, same_title)


def _in_force():
    """Goes by when the meeting is, so one inside the 30 days stays ignored afterwards and only later ones come back. Earlier repeats someone logged as held stay counted, unless it's the one they clicked."""
    not_logged = func.coalesce(_m.c.status, "scheduled") == "scheduled"
    from_now_on = or_(_r.meeting_id == _m.c.id, not_logged, _m.c.scheduled_at >= _r.created_at)
    return and_(_r.ended_at.is_(None), from_now_on, or_(_r.until.is_(None), _m.c.scheduled_at.is_(None), _m.c.scheduled_at < _r.until))


def _ignored():
    return select(_r.id).where(_in_force(), _covers()).correlate(_m).exists()


def hidden_ids():
    """Every meeting that isn't anyone's work, for ``meeting_id.not_in(hidden_ids())``."""
    return select(_m.c.id).where(or_(_ignored(), _customer_call(), _internal(), _unlinked()))


def settled_ids():
    """What linking wouldn't change. For what matches an account itself, as the booked-meeting scan and the reminder do, and for the list of what's been left out."""
    return select(_m.c.id).where(or_(_ignored(), _customer_call(), _internal()))


def needs_account_ids():
    """The queue: no account yet, and nobody's said it doesn't matter."""
    return select(_m.c.id).where(_unlinked(), ~_ignored(), ~_internal())


def to_link_ids():
    """A one-off with one or two companies whose title sounds like a sale. Most of these turn out to be real meetings on a company nobody's linked yet, so they stay in front of the owner, asking to be linked. Some aren't, so the title alone never counts: no outcome, brief or credit until someone links it."""
    one_off = func.coalesce(_m.c.external_source_id, "").op("!~")(_REPEATS_SQL)
    return needs_account_ids().where(func.coalesce(_m.c.title, "").op("~*")(_LINK_WORDS), one_off, func.coalesce(_OUTSIDE_COMPANIES, 0) < MANY_COMPANIES)


def hold_ids():
    """A slot held on the calendar with nothing logged, which may never have been a meeting, so nobody's asked how it went. It stays on the calendar and in the counts, and logging or renaming it makes it an ordinary meeting."""
    return select(_m.c.id).where(func.coalesce(_m.c.status, "scheduled") == "scheduled", func.coalesce(_m.c.title, "").op("~*")(_HOLD_WORDS))


def customer_only_accounts():
    """Won, with nothing open. An open deal beside a won one can be a real upsell."""
    live = (_d.c.deleted_at.is_(None), _d.c.company_id.is_not(None))
    return select(_d.c.company_id).where(_d.c.stage == WON_STAGE, *live).except_(select(_d.c.company_id).where(_d.c.stage.not_in(CLOSED), *live))


async def is_customer_only(session: AsyncSession, entity_type: str, entity_id: uuid.UUID | None) -> bool:
    """Whether what a task would be about sits on a customer with nothing else open."""
    if entity_id is None:
        return False
    if entity_type in ("company", "account"):
        account = select(_d.c.company_id).where(_d.c.company_id == entity_id).limit(1).scalar_subquery()
    elif entity_type == "deal":
        account = select(_d.c.company_id).where(_d.c.id == entity_id).scalar_subquery()
    elif entity_type == "contact":
        account = select(_c.c.company_id).where(_c.c.id == entity_id).scalar_subquery()
    else:
        return False
    return bool(await session.scalar(select(account.in_(customer_only_accounts()))))


@dataclass(frozen=True)
class Reason:
    kind: Literal["customer", "ignored", "internal", "no_account", "many_companies"]
    until: datetime | None = None
    by_id: uuid.UUID | None = None
    at: datetime | None = None
    just_this_one: bool = False


async def reasons(session: AsyncSession, meeting_ids: list[uuid.UUID]) -> dict[uuid.UUID, Reason]:
    """Why each of these isn't work. Being ignored comes first, as that's the one someone can undo."""
    if not meeting_ids:
        return {}
    found: dict[uuid.UUID, Reason] = {}
    rules = (await session.execute(
        select(_m.c.id, _customer_call().label("customer"), _internal().label("internal"), _unlinked().label("unlinked"), _many_companies().label("many")).where(_m.c.id.in_(meeting_ids))
    )).all()  # fmt: skip
    for rule in rules:
        if rule.internal:
            found[rule.id] = Reason("internal")
        elif rule.customer:
            found[rule.id] = Reason("customer")
        elif rule.unlinked:
            found[rule.id] = Reason("many_companies" if rule.many else "no_account")
    rows = await session.execute(
        select(_m.c.id, _r.until, _r.created_by_id, _r.created_at, _r.series_key, _r.title_key)
        .select_from(_m).join(_r, and_(_in_force(), _covers())).where(_m.c.id.in_(meeting_ids)).order_by(_r.created_at)
    )  # fmt: skip
    for row in rows:
        found[row.id] = Reason("ignored", until=row.until, by_id=row.created_by_id, at=row.created_at, just_this_one=row.series_key is None and row.title_key is None)
    return found


async def is_hidden(session: AsyncSession, meeting_id: uuid.UUID) -> bool:
    return meeting_id in await reasons(session, [meeting_id])


async def hidden_source_ids(session: AsyncSession, source_ids: list[str]) -> set[str]:
    """Which of these calendar events are saved as meetings nobody needs reminding of. The reminder matches accounts itself, so having none saved yet isn't a reason."""
    if not source_ids:
        return set()
    rows = await session.scalars(select(_m.c.external_source_id).where(_m.c.external_source_id.in_(source_ids), _m.c.id.in_(settled_ids())))
    return set(rows.all())


async def stop_ignoring(session: AsyncSession, meeting_id: uuid.UUID, by: uuid.UUID, now: datetime) -> None:
    """Ends everything covering this meeting, and keeps the rows: who ignored it, and who brought it back."""
    covering = select(_r.id).select_from(_m).join(_r, and_(_r.ended_at.is_(None), _covers())).where(_m.c.id == meeting_id)
    await session.execute(update(_r).where(_r.id.in_(covering)).values(ended_at=now, ended_by_id=by).execution_options(synchronize_session=False))


async def ignore(session: AsyncSession, meeting_id: uuid.UUID, by: uuid.UUID, span: Span, now: datetime) -> None:
    """Choosing again replaces what was there. The caller checks the meeting exists."""
    await stop_ignoring(session, meeting_id, by, now)
    if span == "one":
        session.add(_r(meeting_id=meeting_id, created_by_id=by, created_at=now))
        return
    row = (await session.execute(select(_m.c.title, _m.c.company_id, _m.c.owner_user_id, _m.c.external_source_id, _m.c.scheduled_at).where(_m.c.id == meeting_id))).one()
    # Counted from the meeting if it's further off, so the one you clicked is always covered.
    start = max(now, row.scheduled_at or now)
    session.add(_r(
        meeting_id=meeting_id, series_key=series_of(row.external_source_id), title_key=(row.title or "").strip().lower() or None, company_id=row.company_id, owner_user_id=row.owner_user_id,
        until=start + timedelta(days=_DAYS[span]) if span in _DAYS else None, created_by_id=by, created_at=now,
    ))  # fmt: skip


def not_client_ids():
    """Meetings that can't hold a client's questions: ignored by a rep, or with nobody outside Beacon on them. Unlike ``hidden_ids`` a customer's calls stay in."""
    return select(_m.c.id).where(or_(_ignored(), _internal(), ~_not_flagged()))
