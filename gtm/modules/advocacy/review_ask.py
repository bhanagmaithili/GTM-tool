"""Review asks (D40-1, D40-2, D40-4; A6-2, A6-4): a monthly check drafts one 'Review ask' for each customer who may be asked, the account owner approves it, and the owner sends it one-to-one from their own Gmail.

- Who may be asked: a customer with a granted, unexpired permission on record and none withdrawn, with a Closed Won deal older than 90 days (the eligible-client rule, D40-1: the days are
  settable and the rule can be switched off in Review asks settings; Rakesh can change it), whose last ask of any kind is outside the cool-down (gtm.modules.advocacy.asks), with an
  account owner and no Review ask already on its way.
- The draft is a content piece of kind ``review_ask`` (Review and send). The standard approval chain for it is the account owner, then Raghav (the head seat), set with Suggested chains (A6-2).
- The review link in it carries its source: ``utm_source=g2|capterra|gartner`` (A6-4).
- Sending is OFF until an admin turns it on after Rakesh approves. Nothing in this file sends while ``send_on`` is false, and the monthly check only drafts: it never sends.
"""
from __future__ import annotations

import random
import uuid
from datetime import date, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import String, column, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail, GmailError, build_raw
from gtm.modules.advocacy import asks, permissions, test_lead_guard
from gtm.modules.advocacy.models import AdvocacyAskRecord as Ask
from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.modules.advocacy.review_ask_schemas import (
    AskAudit, ReviewAskAuditRow, ReviewAskCandidate, ReviewAskDraft, ReviewAskSendIn, ReviewAskSent, ReviewAskSettings, ReviewAskSettingsChange, Site,
)  # fmt: skip
from gtm.modules.advocacy.schemas import AdvocacyCustomerRef as CustomerRef
from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing.tables import companies
from gtm.platform import workspace
from gtm.modules.outreach import inbox_limits as limits
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.outreach.vocabulary import INBOX_ACTIVE, SEND_GAP_MINUTES
from gtm.modules.sequences import engine
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.outbound import BLOCKED_NOTE, TEST_LEAD_NOTE, is_test_lead, may_reach
from gtm.platform.schemas import PersonRef

SLOT = "marketing.advocacy.review_ask"
MONTHLY_KEY, SEND_KEY, LINKS_KEY = "review_ask_monthly_on", "review_ask_send_on", "review_ask_links"  # in the Marketing settings map: no migration
SITES: tuple[str, ...] = ("g2", "capterra", "gartner")
WON_RULE_KEY, WON_DAYS_KEY = "review_ask_won_rule_on", "review_ask_won_days"  # the eligible-client rule: on unless switched off; the days a Closed Won deal must be old (default 90)
DEFAULT_WON_DAYS = 90
AGENT_KEY = "review_ask_agent_on"  # own switch for the Studio slot (default off), beside the others in the Marketing settings map
# A review ask needs the customer's agreement to be named publicly: a 'reference' permission (a 'review' kind may be added later). A logo, quote or case-study permission is not that.
REVIEW_KINDS: tuple[str, ...] = ("reference", "review")
MAX_PER_RUN = 10
OPEN_PIECE = ("draft", "in_review", "sent_back", "approved")
STALE_DAYS = 30
SENDING_OFF = "Review asks aren't being sent yet. An admin turns sending on after Rakesh approves it."
BODY = (
    "Hi {name},\n\nThank you for working with us. If Beacon has been useful, would you share a short review? It takes about five minutes and helps other teams find us:\n\n{link}\n\n"
    "No pressure at all, and thank you either way."
)  # fmt: skip


async def _stored(session: AsyncSession) -> dict:
    return dict((await load_settings(session)).event_sweeps or {})


_deals = workspace.table("deals", column("company_id", UUID(as_uuid=True)), column("stage", String), column("stage_entered_at"), column("close_date_est"), column("deleted_at"))


def won_rule(stored: dict) -> tuple[bool, int]:
    """(on, days) of the eligible-client rule: a Closed Won deal at least ``days`` old. On unless switched off."""
    days = stored.get(WON_DAYS_KEY)
    return stored.get(WON_RULE_KEY) is not False, days if isinstance(days, int) and days >= 1 else DEFAULT_WON_DAYS


async def won_long_enough(session: AsyncSession, account_ids: list[uuid.UUID], today: date, days: int) -> set[uuid.UUID]:
    """Of these customers, those with a Closed Won deal that has been won for at least ``days`` days (the day it entered Closed Won, else its close date)."""
    if not account_ids:
        return set()
    cutoff = datetime.combine(today - timedelta(days=days), datetime.max.time())
    won_at = func.coalesce(_deals.c.stage_entered_at, _deals.c.close_date_est)

    async def read() -> set[uuid.UUID]:
        return set((await session.scalars(select(_deals.c.company_id).where(_deals.c.company_id.in_(account_ids), _deals.c.stage == "closed_won", _deals.c.deleted_at.is_(None), won_at <= cutoff).distinct())).all())

    return await permissions._as_sales(session, read)  # Closed Won deals are Sales' rows; Marketing reads them as Sales, read-only, then goes back


async def slot_ready(session: AsyncSession) -> bool:
    slot = await session.get(StudioJobSlotRecord, SLOT)
    return bool(slot and slot.ready)


async def settings_view(session: AsyncSession) -> ReviewAskSettings:
    stored = await _stored(session)
    return ReviewAskSettings(monthly_on=bool(stored.get(MONTHLY_KEY)), send_on=bool(stored.get(SEND_KEY)), links=dict(stored.get(LINKS_KEY) or {}), slot_ready=await slot_ready(session), agent_on=bool(stored.get(AGENT_KEY)), standard_wording=BODY, won_rule_on=won_rule(stored)[0], won_days=won_rule(stored)[1])


async def save_settings(session: AsyncSession, change: ReviewAskSettingsChange) -> ReviewAskSettings:
    row = await load_settings(session)
    stored = dict(row.event_sweeps or {})  # a new dict: changing the JSONB value in place wouldn't be saved
    if change.monthly_on is not None:
        stored[MONTHLY_KEY] = change.monthly_on
    if change.send_on is not None:
        stored[SEND_KEY] = change.send_on
    if change.agent_on is not None:
        stored[AGENT_KEY] = change.agent_on
    if change.won_rule_on is not None:
        stored[WON_RULE_KEY] = change.won_rule_on
    if change.won_days is not None:
        stored[WON_DAYS_KEY] = change.won_days
    if change.links is not None:
        links = dict(stored.get(LINKS_KEY) or {})
        for site, url in change.links.items():
            url = url.strip()
            if url and urlparse(url).scheme not in ("http", "https"):
                raise Unprocessable(f"The {site} link must start with https://.")
            if url:
                links[site] = url
            else:
                links.pop(site, None)
        stored[LINKS_KEY] = links
    row.event_sweeps = stored
    await session.commit()
    return await settings_view(session)


def tracked_link(base: str, site: str, account_id: uuid.UUID) -> str:
    """The review page with its source on it: utm_source is the site, so a review that comes in can be traced to the ask (A6-4)."""
    parts = urlparse(base)
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.startswith("utm_")]
    query += [("utm_source", site), ("utm_medium", "review_ask"), ("utm_campaign", "review_ask"), ("utm_content", str(account_id)[:8])]
    return urlunparse(parts._replace(query=urlencode(query)))


def permission_reason(rows: list[Permission], today: date | None = None) -> str | None:
    """Why these permission rows (one customer) don't allow a review ask; None when they do. Only the review kinds count, the NEWEST row of a kind decides, and a withdrawn or declined one blocks."""
    latest: dict[str, Permission] = {}
    for row in sorted((r for r in rows if r.kind in REVIEW_KINDS), key=lambda r: (r.updated_at or datetime.min, r.created_at or datetime.min), reverse=True):
        latest.setdefault(row.kind, row)
    if not latest:
        return "No reference permission is on record for this customer."
    states = {kind: permissions.effective(row, today) for kind, row in latest.items()}
    blocked = next((state for state in states.values() if state in ("withdrawn", "declined")), None)
    if blocked:
        return f"Their permission was {blocked}."
    if "granted" not in states.values():
        return f"Their permission isn't granted ({next(iter(states.values()))})."
    return None


async def may_ask(session: AsyncSession, account_id: uuid.UUID, today: date | None = None) -> str | None:
    """THE check for a review ask, used by the monthly list, by the draft and again at send: the account exists and has an active owner, the review permission is granted, unexpired and not withdrawn,
    and the customer is outside the cool-down. Returns the reason in plain words, or None."""
    today = today or permissions.today()
    # TODO(Rakesh): open-deal / escalation hold. Should a customer with an open deal or an open escalation be skipped for a review ask? No behaviour yet: this is the one place to add it.
    row = (await session.execute(select(companies.c.assigned_to_id, companies.c.name).where(companies.c.id == account_id, companies.c.deleted_at.is_(None)))).first()
    if row is None:
        return "That customer doesn't exist."
    if test_lead_guard.marked_account(row.name):
        return "This is a test account: a test account never gets a review ask."
    owner = await session.get(UserRecord, row.assigned_to_id) if row.assigned_to_id else None
    if owner is None or not owner.is_active:
        return "This customer has no active account owner, so nobody can approve the ask. Give it an owner first."
    rows = list((await session.scalars(select(Permission).where(Permission.account_id == account_id))).all())
    if (why := permission_reason(rows, today)) is not None:
        return why
    on, days = won_rule(await _stored(session))
    if on and account_id not in await won_long_enough(session, [account_id], today, days):
        return f"This customer has no Closed Won deal that is at least {days} days old yet."
    check = await asks.eligibility(session, account_id, today)
    return None if check.ok else (check.reason or "This customer was asked too recently.")


async def _owners(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, UserRecord]:
    return {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}


async def eligible(session: AsyncSession, today: date | None = None, limit: int | None = None) -> list[ReviewAskCandidate]:
    """Customers who may be asked for a review today, in name order."""
    today = today or permissions.today()
    by_account: dict[uuid.UUID, list[Permission]] = {}
    for p in (await session.scalars(select(Permission))).all():
        by_account.setdefault(p.account_id, []).append(p)
    willing = [a for a, rows in by_account.items() if permission_reason(rows, today) is None]
    if not willing:
        return []
    on, days = won_rule(await _stored(session))
    if on:
        willing = list(await won_long_enough(session, willing, today, days))
        if not willing:
            return []
    rows = (await session.execute(select(companies.c.id, companies.c.name, companies.c.assigned_to_id).where(companies.c.id.in_(willing), companies.c.deleted_at.is_(None)).order_by(companies.c.name))).all()
    busy = set((await session.scalars(select(Piece.account_id).where(Piece.kind == "review_ask", Piece.status.in_(OPEN_PIECE), Piece.account_id.in_(willing)))).all())
    people = await _owners(session, {r.assigned_to_id for r in rows if r.assigned_to_id})
    out: list[ReviewAskCandidate] = []
    for row in rows:
        if row.assigned_to_id not in people or row.id in busy or not (await asks.eligibility(session, row.id, today)).ok:
            continue
        owner = people[row.assigned_to_id]
        out.append(ReviewAskCandidate(account=CustomerRef(id=row.id, name=row.name), owner=PersonRef(id=owner.id, name=owner.name), why=f"A permission is on record, a Closed Won deal is at least {days} days old, and no ask is within the cool-down." if on else "A permission is on record, and no ask is within the cool-down."))
        if limit and len(out) >= limit:
            break
    return out


async def draft(session: AsyncSession, account_id: uuid.UUID, site: Site, now: datetime, *, by: uuid.UUID | None = None) -> ReviewAskDraft:
    """One 'Review ask' in Review and send for the account owner, in standard wording. With the Studio slot on, a run is queued to write it better. Nothing is sent."""
    row = (await session.execute(select(companies.c.name, companies.c.assigned_to_id).where(companies.c.id == account_id, companies.c.deleted_at.is_(None)))).first()
    if row is None:
        raise Unprocessable("That customer doesn't exist.")
    if row.assigned_to_id is None:
        raise Unprocessable("This customer has no account owner, so nobody can approve the ask. Give it an owner first.")
    if await session.scalar(select(Piece.id).where(Piece.kind == "review_ask", Piece.account_id == account_id, Piece.status.in_(OPEN_PIECE))):
        raise Conflict("A review ask for this customer is already waiting.")
    if (why := await may_ask(session, account_id)) is not None:
        raise Conflict(why)
    base = (await _stored(session)).get(LINKS_KEY, {}).get(site)
    if not base:
        raise Unprocessable(f"Add the {site.upper() if site == 'g2' else site.title()} review link first (Review asks settings).")
    link = tracked_link(base, site, account_id)
    piece = Piece(
        id=uuid.uuid4(), kind="review_ask", title=f"Review ask: {row.name}"[:300], channel="email", program="advocacy", body=BODY.format(name="{name}", link=link), link=link, status="draft",
        author_id=by, owner_id=row.assigned_to_id, account_id=account_id, created_by_id=by, created_at=now, updated_at=now,
    )  # fmt: skip
    session.add(piece)
    await session.flush()
    session.add(PieceEvent(piece_id=piece.id, kind="created", by_id=by, body="Drafted by the monthly review-ask check" if by is None else "Drafted from the review asks list", created_at=now))
    queued = False
    slot = await session.get(StudioJobSlotRecord, SLOT)
    # The slot has its own builder and finisher (review_ask_slot, tags only) and its own switch, off by default: a ready slot alone never queues a run.
    if slot is not None and slot.ready and (await _stored(session)).get(AGENT_KEY):
        session.add(StudioRunRecord(
            id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, queued_at=now, counts={}, skipped=[],
            request={"run_type": "review_ask", "piece_id": str(piece.id), "account_id": str(account_id), "site": site, "link": link},
        ))  # fmt: skip
        queued = True
    return ReviewAskDraft(piece_id=piece.id, title=piece.title, link=link, queued_in_studio=queued)


async def monthly(session: AsyncSession, now: datetime) -> int:
    """The monthly check: with the switch on, up to MAX_PER_RUN drafts. Drafts only; it never sends. Returns how many it made."""
    if not (await _stored(session)).get(MONTHLY_KEY):
        return 0
    links = (await _stored(session)).get(LINKS_KEY) or {}
    site = next((s for s in SITES if links.get(s)), None)
    if site is None:
        return 0
    made = 0
    for candidate in await eligible(session, now.date(), MAX_PER_RUN):
        try:
            async with session.begin_nested():
                await draft(session, candidate.account.id, site, now)  # type: ignore[arg-type]
        except (Conflict, Unprocessable):
            continue  # one customer's problem (a race, a removed link) doesn't stop the rest
        made += 1
    await session.commit()
    return made


async def send(session: AsyncSession, actor: Actor, gmail: Gmail, piece_id: uuid.UUID, body: ReviewAskSendIn, now: datetime) -> ReviewAskSent:
    """Send an approved Review ask, one-to-one, from the account owner's own outreach inbox; log the ask so the cool-down starts. Refused while sending is off."""
    if not (await _stored(session)).get(SEND_KEY):
        raise Conflict(SENDING_OFF)
    if actor.impersonated_by:
        raise Conflict("Not while viewing as someone else.")
    piece = await session.get(Piece, piece_id, with_for_update=True)  # two sends of one piece wait here; the second sees it posted
    if piece is None or piece.kind != "review_ask" or piece.account_id is None:
        raise Unprocessable("That isn't a review ask.")
    if piece.status != "approved":
        raise Conflict("It can go once every approval step is done.")
    owner_id = (await session.execute(select(companies.c.assigned_to_id).where(companies.c.id == piece.account_id))).scalar()
    if owner_id != actor.user_id:
        raise Forbidden("Only the customer's account owner sends their review ask.")
    if (why := await may_ask(session, piece.account_id)) is not None:  # the permission may have been withdrawn or expired since the draft was approved
        raise Conflict(f"Not sent: {why}")
    to = body.to_email.strip()
    if "@" not in to or not may_reach(to):
        raise Unprocessable(f"Not sent: {BLOCKED_NOTE}" if "@" in to else "Not sent: that isn't an email address.")
    # the hard send guard: a test lead's person (or a ZZ TEST customer) never gets a review ask, whatever may_reach says
    prospect = await test_lead_guard.prospect_at(session, to)
    if is_test_lead(prospect) or test_lead_guard.marked_address(to) or await test_lead_guard.account_is_test(session, piece.account_id):
        raise Unprocessable(f"Not sent: {TEST_LEAD_NOTE}")
    inbox = (await session.scalars(select(OutreachInboxRecord).where(OutreachInboxRecord.user_id == actor.user_id, OutreachInboxRecord.status == INBOX_ACTIVE).with_for_update())).first()
    if inbox is None:
        raise Unprocessable("Not sent: you have no connected outreach inbox that can send today.")
    conf = await engine.settings(session)
    outreach, today = outreach_settings(conf), await limits.days_for(session, conf, now, [actor.user_id])
    limits.roll(inbox, today)
    mine = (await session.scalars(select(OutreachInboxRecord).where(OutreachInboxRecord.user_id == actor.user_id))).all()
    if limits.cap_today(inbox, outreach, now) <= 0 or limits.room_with_mailbox(inbox, mine, outreach, now, today) <= 0:
        raise Unprocessable("Not sent: today's limit on this inbox is used up.")
    from_email, person = inbox.send_as_address or inbox.email, await session.get(UserRecord, actor.user_id)
    words = "\n\n".join(part for part in (piece.body.replace("{name}", (body.contact_name or "there").strip()), inbox.signature) if part)
    try:
        token = await limits.access_token(session, gmail, inbox, now)
        await gmail.send(token, build_raw(from_email=from_email, from_name=inbox.from_name or (person.name if person else None), to=to, subject=body.subject.strip(), body=words), None)
    except GmailError as error:
        if error.reconnect:
            limits.lost_grant(inbox, str(error), now)
        else:
            inbox.last_error = str(error)
        await session.commit()
        raise Unprocessable(f"Not sent: {error}") from None
    inbox.sent_today_manual += 1
    inbox.next_send_at, inbox.last_error, inbox.updated_at = max(inbox.next_send_at or now, now + timedelta(minutes=random.randint(*SEND_GAP_MINUTES))), None, now
    ask = Ask(
        id=uuid.uuid4(), account_id=piece.account_id, kind="review", status="asked", asked_by_id=actor.user_id, asked_on=now.date(), contact_name=body.contact_name,
        note=f"Sent one-to-one from {from_email}. Piece {piece.id}.", created_at=now, updated_at=now,
    )  # fmt: skip
    session.add(ask)
    piece.status, piece.posted_at, piece.updated_at = "posted", now, now
    session.add(PieceEvent(piece_id=piece.id, kind="posted", by_id=actor.user_id, body=f"Sent to {to} from {from_email}", created_at=now))
    await session.commit()
    days = await asks.cooldown_days(session)
    return ReviewAskSent(ask_id=ask.id, from_email=from_email, next_ask_allowed_on=now.date() + timedelta(days=days) if days else None)


async def audit(session: AsyncSession, today: date | None = None) -> AskAudit:
    """The ask outcome audit (D40-4, R-134): asks nobody closed, agreed asks that never finished, asks inside another's cool-down, approved asks never sent. Read at view time."""
    today = today or permissions.today()
    days = await asks.cooldown_days(session)
    rows: list[ReviewAskAuditRow] = []
    names: dict[uuid.UUID, str] = {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name))).all()}
    ref = lambda a: CustomerRef(id=a, name=names.get(a, "An account"))  # noqa: E731
    every = (await session.scalars(select(Ask).order_by(Ask.account_id, Ask.asked_on))).all()
    for ask in every:
        age = (today - ask.asked_on).days
        if ask.kind == "review" and ask.status == "asked" and age >= STALE_DAYS:
            rows.append(ReviewAskAuditRow(issue="no_outcome", account=ref(ask.account_id), since=ask.asked_on, days=age, detail=f"Asked {age} days ago and nobody recorded how it ended.", ask_id=ask.id))
        if ask.kind == "review" and ask.status == "agreed" and age >= STALE_DAYS:
            rows.append(ReviewAskAuditRow(issue="agreed_not_done", account=ref(ask.account_id), since=ask.asked_on, days=age, detail=f"They agreed {age} days ago and no review is marked done.", ask_id=ask.id))
    previous: Ask | None = None
    for ask in every:
        if days and previous is not None and previous.account_id == ask.account_id and (ask.asked_on - previous.asked_on).days < days:
            rows.append(ReviewAskAuditRow(issue="cooldown_broken", account=ref(ask.account_id), since=ask.asked_on, days=(ask.asked_on - previous.asked_on).days,
                                 detail=f"Asked again {(ask.asked_on - previous.asked_on).days} days after the last ask ({days}-day rule).", ask_id=ask.id))  # fmt: skip
        previous = ask
    for piece in (await session.scalars(select(Piece).where(Piece.kind == "review_ask", Piece.status == "approved", Piece.account_id.is_not(None)))).all():
        age = (today - (piece.approved_at or piece.updated_at).date()).days
        if age >= 14:
            rows.append(ReviewAskAuditRow(issue="approved_not_sent", account=ref(piece.account_id), since=(piece.approved_at or piece.updated_at).date(), days=age, detail=f"Approved {age} days ago and not sent.", piece_id=piece.id))  # type: ignore[arg-type]
    rows.sort(key=lambda r: (-r.days, r.account.name))
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.issue] = counts.get(row.issue, 0) + 1
    return AskAudit(rows=rows, counts=counts)
