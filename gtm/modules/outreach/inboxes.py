"""Settings → My outreach inboxes (spec 22.1): connecting through Google, and what a rep or admin can see and change. Tokens never leave here."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import date, datetime, time, timedelta
from typing import Any
from urllib.parse import urlencode, urlparse

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import SCOPES, Gmail, GmailError, build_raw, with_signature
from gtm.modules.outreach import inbox_health, inbox_limits as limits, main_mailbox, own_mailbox
from gtm.modules.outreach.models import InboxConnectRecord, OutreachInboxRecord
from gtm.modules.outreach.schemas import InboxChange, InboxesOverview, InboxSignature, InboxView, TestMailSent
from gtm.modules.outreach.settings import PROTECTED_DOMAIN
from gtm.modules.outreach.vocabulary import INBOX_ACTIVE, INBOX_DISCONNECTED, INBOX_PAUSED, INBOX_WARMING
from gtm.modules.sequences import engine
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.modules.sourcing.names import root_domain
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.outbound import BLOCKED_NOTE, may_reach
from gtm.platform.schemas import PersonRef
from gtm.platform.secrets import seal, unseal

_i = OutreachInboxRecord
_c = InboxConnectRecord
CONNECT_COOKIE = "beacon_outreach_connect"
STATE_TTL = timedelta(minutes=15)
SETTINGS_PATH = "/settings/inboxes"


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _origin(url: str) -> tuple[str, str]:
    parsed = urlparse(url or "")
    return parsed.scheme.lower(), parsed.netloc.lower()


def bound_to_browser() -> bool:
    """A consent link is tied to the browser that asked for it, where the app and the API share an origin (as in production) so that cookie can be kept."""
    settings = get_settings()
    return _origin(settings.frontend_url) == _origin(settings.outreach_oauth_redirect_uri)


def callback_path() -> str:
    return urlparse(get_settings().outreach_oauth_redirect_uri).path or "/"


def cookie_secure() -> bool:
    return get_settings().outreach_oauth_redirect_uri.lower().startswith("https://")


def blocked_reason(actor: Actor, outreach: dict) -> str | None:
    """Why this person can't connect one now, or None."""
    settings = get_settings()
    if not (settings.gmail_client_id or settings.google_client_id):
        return "Google isn't set up on this server yet."
    if settings.is_production and not settings.token_encryption_key:
        return "An admin has to set TOKEN_ENCRYPTION_KEY first, so inbox tokens aren't stored in the clear."
    if actor.impersonated_by:
        return "Not while viewing as someone else."
    if not outreach["domains"]:
        return "An admin has to list the outreach domains in Settings → Outreach first."
    return None


def _view(inbox: OutreachInboxRecord, owner: str, actor: Actor, outreach: dict, now: datetime, today: "limits.Days | date", mains: dict[uuid.UUID, str | None]) -> InboxView:
    sent, manual = limits.sent_on(inbox, today)
    alias = limits.is_alias(inbox)
    return InboxView(
        id=inbox.id, email=inbox.email, owner=PersonRef(id=inbox.user_id, name=owner), status=inbox.status, warmup_started_at=inbox.warmup_started_at, can_send_from=limits.ready_from(inbox), warmup_waived=inbox.warmup_waived_at is not None, daily_cap=inbox.daily_cap, cap_today=limits.cap_today(inbox, outreach, now),
        sent_today=sent, sent_today_manual=manual, sent_7d=inbox.sent_7d, bounces_7d=inbox.bounces_7d, paused_reason=inbox.paused_reason, last_error=inbox.last_error, signature=inbox.signature, last_synced_at=inbox.last_synced_at, can_change=actor.user_id == inbox.user_id or actor.is_admin,
        kind="alias" if alias else "mailbox", sends_through=mains.get(inbox.id) if alias else None,
    )  # fmt: skip


async def overview(session: AsyncSession, actor: Actor, now: datetime) -> InboxesOverview:
    conf = await engine.settings(session)
    outreach = outreach_settings(conf)
    query = select(_i, UserRecord.name).join(UserRecord, UserRecord.id == _i.user_id).order_by(func.lower(UserRecord.name), func.lower(_i.email))
    if not actor.is_admin:
        query = query.where(_i.user_id == actor.user_id)
    rows = (await session.execute(query)).all()
    today = await limits.days_for(session, conf, now, {inbox.user_id for inbox, _ in rows})
    # An alias sends through the mailbox it was found in; one from before that was kept, through the first they connected.
    firsts = await own_mailbox.main_addresses(session, [inbox.user_id for inbox, _ in rows if limits.is_alias(inbox)])
    parents = await main_mailbox.addresses(session, [inbox.send_via_mailbox_id for inbox, _ in rows if limits.is_alias(inbox)])
    own = {inbox.id: inbox.email for inbox, _ in rows}
    mains = {inbox.id: own.get(inbox.send_via_inbox_id) if inbox.send_via_inbox_id else parents.get(inbox.send_via_mailbox_id) or firsts.get(inbox.user_id) for inbox, _ in rows if limits.is_alias(inbox)}
    return InboxesOverview(
        connect_blocked=blocked_reason(actor, outreach), default_cap=int(outreach["inbox_cap"]), domains=list(outreach["domains"]), warmed_domains=list(outreach.get("domains") or []), is_admin=actor.is_admin, inboxes=[_view(inbox, owner, actor, outreach, now, today, mains) for inbox, owner in rows],
    )  # fmt: skip


async def start_connect(session: AsyncSession, actor: Actor, gmail: Gmail, now: datetime) -> tuple[str, str | None]:
    """The consent link, and what to put in the browser's cookie. The state is random and kept only as a digest, so it can be used once and only by this click."""
    conf = await engine.settings(session)
    if reason := blocked_reason(actor, outreach_settings(conf)):
        raise Conflict(reason)
    await session.execute(delete(_c).where(_c.created_at < now - STATE_TTL))
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32) if bound_to_browser() else None
    session.add(_c(state_digest=_digest(state), user_id=actor.user_id, browser_digest=_digest(nonce) if nonce else None, created_at=now))
    await session.commit()
    return gmail.connect_url(state), nonce


def _back(**query: str) -> str:
    return f"{get_settings().frontend_url.rstrip('/')}{SETTINGS_PATH}?{urlencode(query)}"


async def finish_connect(session: AsyncSession, gmail: Gmail, code: str | None, state: str | None, browser_nonce: str | None, error: str | None, now: datetime) -> str:
    """Google's sent someone back. Whatever happens, they land on the settings page with a word on how it went."""
    if not state:
        return _back(outreach_inbox="expired")
    row = (await session.execute(delete(_c).where(_c.state_digest == _digest(state)).returning(_c.user_id, _c.browser_digest, _c.created_at))).first()
    await session.commit()
    if row is None or row.created_at < now - STATE_TTL:
        return _back(outreach_inbox="expired")
    if row.browser_digest and not (browser_nonce and hmac.compare_digest(row.browser_digest, _digest(browser_nonce))):
        return _back(outreach_inbox="expired")
    if error or not code:
        return _back(outreach_inbox="denied")
    try:
        tokens = await gmail.exchange_code(code, now)
        profile = await gmail.profile(tokens.access_token)
    except GmailError:
        return _back(outreach_inbox="google")
    email = str(profile.get("emailAddress") or "").strip().lower()
    domain = email.rpartition("@")[2]
    conf = await engine.settings(session)
    outreach = outreach_settings(conf)
    listed = {str(item).lower() for item in outreach["domains"]}
    if not email or root_domain(domain) == PROTECTED_DOMAIN or domain == PROTECTED_DOMAIN:
        return _back(outreach_inbox="protected")
    if domain not in listed and root_domain(domain) not in listed:
        return _back(outreach_inbox="domain")
    inbox = await session.scalar(select(_i).where(func.lower(_i.email) == email))
    if inbox is not None and inbox.user_id != row.user_id:
        return _back(outreach_inbox="taken")
    # Google only hands out a refresh token with fresh consent. Reconnecting without one keeps nothing working.
    if not tokens.refresh_token:
        return _back(outreach_inbox="google")
    if inbox is None:
        inbox = _i(id=uuid.uuid4(), user_id=row.user_id, email=email, domain=domain, status=INBOX_WARMING, warmup_started_at=now, created_at=now, updated_at=now)
        if already_warmed(domain, outreach):
            # Warmed elsewhere already (49.8): it sends from today, and still climbs the ramp to the cap.
            inbox.status, inbox.warmup_waived_at = INBOX_ACTIVE, now
        session.add(inbox)
    elif inbox.status == INBOX_DISCONNECTED:
        # A pause stays until an admin lifts it, so disconnecting and connecting again can't get round one.
        inbox.status = INBOX_PAUSED if inbox.paused_reason else INBOX_ACTIVE if now >= limits.ready_from(inbox) else INBOX_WARMING
    inbox.oauth_refresh_token, inbox.oauth_access_token, inbox.oauth_access_expires_at = seal(tokens.refresh_token), seal(tokens.access_token), tokens.expires_at
    inbox.scopes, inbox.last_error, inbox.history_id, inbox.updated_at = tokens.scopes or list(SCOPES), None, str(profile.get("historyId") or "") or None, now
    try:
        inbox.signature = await gmail.signature(tokens.access_token, email)
    except GmailError:
        inbox.last_error = "The signature couldn't be read. Try refreshing it."
    await session.commit()
    return _back(outreach_inbox="connected", email=email)


def already_warmed(domain: str, outreach: dict[str, Any]) -> bool:
    """Every outreach domain counts as warmed (Rakesh, 4 Nov: "assume all the outreach domains are already warmed"): a new inbox or
    alias on one sends from day one, and still climbs the ramp to its cap."""
    listed = {str(item).lower() for item in outreach.get("domains") or []}
    return domain.lower() in listed or (root_domain(domain) or "") in listed


async def _inbox(session: AsyncSession, actor: Actor, inbox_id: uuid.UUID) -> OutreachInboxRecord:
    inbox = await session.get(_i, inbox_id, with_for_update=True, populate_existing=True)
    if inbox is None or (inbox.user_id != actor.user_id and not actor.is_admin):
        raise NotFound("That inbox isn't there.")
    return inbox


def _admin(actor: Actor, what: str) -> None:
    if not actor.is_admin:
        raise Forbidden(f"Only an admin can {what}.")


# The furthest any time zone runs ahead of UTC.
AHEAD_OF_UTC = timedelta(hours=14)


async def change(session: AsyncSession, actor: Actor, inbox_id: uuid.UUID, body: InboxChange, now: datetime) -> InboxesOverview:
    """The warm-up date and the cap hold the limits, so only an admin moves them."""
    _admin(actor, "change an inbox's warm-up date or cap")
    inbox = await _inbox(session, actor, inbox_id)
    fields = body.model_fields_set
    if "warmup_started_on" in fields and body.warmup_started_on is not None:
        # The picked day is the admin's own, and theirs can be ahead of UTC (India is, by 5:30). Only a day that hasn't started anywhere yet is refused.
        if body.warmup_started_on > (now + AHEAD_OF_UTC).date():
            raise Unprocessable("Warm-up can't start in the future.")
        inbox.warmup_started_at = datetime.combine(body.warmup_started_on, time(0))
        if inbox.status == INBOX_WARMING and now >= limits.ready_from(inbox):
            inbox.status = INBOX_ACTIVE
        elif inbox.status == INBOX_ACTIVE and now < limits.ready_from(inbox):
            inbox.status = INBOX_WARMING
    if "daily_cap" in fields:
        inbox.daily_cap = body.daily_cap
    inbox.updated_at = now
    await session.commit()
    return await overview(session, actor, now)


async def waive_warmup(session: AsyncSession, actor: Actor, inbox_id: uuid.UUID, now: datetime) -> InboxesOverview:
    _admin(actor, "skip an inbox's warm-up")
    inbox = await _inbox(session, actor, inbox_id)
    inbox.warmup_waived_at, inbox.warmup_waived_by, inbox.updated_at = now, actor.user_id, now
    if inbox.status == INBOX_WARMING:
        inbox.status = INBOX_ACTIVE
    await session.commit()
    return await overview(session, actor, now)


async def resume(session: AsyncSession, actor: Actor, inbox_id: uuid.UUID, now: datetime) -> InboxesOverview:
    """Only an admin (spec 22.4). What came before doesn't count against it, or it would pause straight back."""
    _admin(actor, "resume a paused inbox")
    inbox = await _inbox(session, actor, inbox_id)
    if inbox.status != INBOX_PAUSED:
        raise Unprocessable("It isn't paused.")
    inbox.status = INBOX_ACTIVE if now >= limits.ready_from(inbox) else INBOX_WARMING
    inbox.paused_reason, inbox.last_error, inbox.health_from, inbox.sent_7d, inbox.bounces_7d, inbox.updated_at = None, None, now, 0, 0, now
    await inbox_health.resumed(session, inbox, actor.name or "an admin", now)
    await session.commit()
    return await overview(session, actor, now)


async def refresh_signature(session: AsyncSession, actor: Actor, gmail: Gmail, inbox_id: uuid.UUID, now: datetime) -> InboxesOverview:
    inbox = await _inbox(session, actor, inbox_id)
    if inbox.status == INBOX_DISCONNECTED or not (limits.is_alias(inbox) or unseal(inbox.oauth_refresh_token)):
        raise Unprocessable("Connect it again first.")
    try:
        token = await limits.access_token(session, gmail, inbox, now)
        inbox.signature, inbox.updated_at = await gmail.signature(token, inbox.email), now
    except GmailError as error:
        if error.reconnect:
            limits.lost_grant(inbox, str(error), now)
            await session.commit()
        raise Unprocessable(str(error)) from None
    await session.commit()
    return await overview(session, actor, now)


async def change_signature(session: AsyncSession, actor: Actor, inbox_id: uuid.UUID, body: InboxSignature, now: datetime) -> InboxesOverview:
    """Theirs to write. Refresh still takes what's in Gmail, when they ask for it."""
    inbox = await _inbox(session, actor, inbox_id)
    inbox.signature, inbox.updated_at = body.signature.strip() or None, now
    await session.commit()
    return await overview(session, actor, now)


def test_mail(sent_from: str, first_name: str | None, signature: str | None) -> tuple[str, str]:
    """(subject, body): marked as a test, and it shows what goes out, signature and all."""
    hello = f"Hi {first_name}," if first_name else "Hello,"
    note = "" if signature else "\n\nYou have no signature set for this address yet."
    return f"[Test] How your email looks from {sent_from}", with_signature(f"{hello}\n\nThis is a **test** from the CRM, to show how your email looks from {sent_from}. Only you got it.{note}", signature)


async def send_test(session: AsyncSession, actor: Actor, gmail: Gmail, inbox_id: uuid.UUID, now: datetime) -> TestMailSent:
    """Only to their own address, and none of an inbox's counts move: it's no draft and no campaign, and the sync only counts mail about someone in the CRM."""
    inbox = await _inbox(session, actor, inbox_id)
    if inbox.user_id != actor.user_id:
        raise Forbidden("A test goes to whoever's inbox it is, so only they can send one.")
    if inbox.status == INBOX_WARMING:
        ready = limits.ready_from(inbox)
        raise Unprocessable(f"It's warming up, so nothing goes from it through the CRM until {ready:%b} {ready.day}.")
    if inbox.status != INBOX_ACTIVE or not (limits.is_alias(inbox) or unseal(inbox.oauth_refresh_token)):
        raise Unprocessable("It can't send right now. Connect it again, or ask an admin to resume it.")
    owner = await session.get(UserRecord, inbox.user_id)
    to = owner.email if owner else actor.email
    if not may_reach(to):
        raise Unprocessable(BLOCKED_NOTE)
    subject, words = test_mail(inbox.email, (owner.name or "").split(" ")[0] if owner else None, inbox.signature)
    try:
        token = await limits.access_token(session, gmail, inbox, now)
        await gmail.send(token, build_raw(from_email=inbox.email, from_name=inbox.from_name or (owner.name if owner else None), to=to, subject=subject, body=words), None)
    except GmailError as error:
        if error.reconnect:
            limits.lost_grant(inbox, str(error), now)
            await session.commit()
        raise Unprocessable(str(error)) from None
    await session.commit()
    return TestMailSent(to=to, sent_from=inbox.email)


async def disconnect(session: AsyncSession, actor: Actor, inbox_id: uuid.UUID, now: datetime) -> InboxesOverview:
    """It stays on the list, because drafts and threads point at it. A paused one keeps its pause, so disconnecting can't get round an admin."""
    inbox = await _inbox(session, actor, inbox_id)
    limits.mark_disconnected(inbox, "Disconnected from the CRM.", now)
    await session.commit()
    return await overview(session, actor, now)
