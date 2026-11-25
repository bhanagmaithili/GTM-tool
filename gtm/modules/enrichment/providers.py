"""One provider order per contact field, and the Apollo step that every enrich and re-enrich path shares.

MoltSets runs inside Studio's agents (the Contact Fixer and prospecting), so "MoltSets first" means a Studio run, and Apollo is what the CRM calls itself: after
the Studio run when it found nothing or failed, and straight away when Studio can't be asked. Phone comes from Apollo only. FullEnrich is not in any order.
Apollo is not limited here (Rakesh, 10 Nov): what it spends is recorded for him to read, and a person is only looked up again after RECHECK.
"""
from __future__ import annotations

import dataclasses
import hashlib
import hmac
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.enrichment import identity
from gtm.modules.enrichment.models import EnrichmentSettingsRecord, PhoneRevealRecord, ProviderCallRecord
from gtm.modules.prospecting.people_sources import ApolloPeople, PeopleSource
from gtm.modules.prospecting.sources import ProviderUnavailable
from gtm.modules.prospects import commands
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.config import get_settings
from gtm.platform.errors import Unprocessable

FIELDS = ("phone", "email", "linkedin_url")
PROVIDERS = ("moltsets", "apollo", "crustdata")  # Crustdata is always the third step: it fills only while its own switch (crustdata_fill_on) is on, whatever the order says
# One rule for all three fields (Rakesh, 10 Nov): MoltSets first (Studio fetches), then the CRM fills what is still blank from Apollo.
DEFAULT_ORDER: dict[str, list[str]] = {field: ["moltsets", "apollo"] for field in FIELDS}
# Apollo's own prices as read from the account on 10 Nov: 1 credit a net-new verified email, 5 a verified phone. Estimates, as the API doesn't report what a call cost.
CREDITS = {"email": 1, "phone": 5, "linkedin_url": 0}
# A person Apollo has already been asked about isn't asked again for this long, so a field it can't find doesn't cost a credit on every run.
RECHECK = timedelta(days=30)
# How long Studio isn't asked for a field after MoltSets said it couldn't serve it.
# Whether Apollo fills what a Studio run left blank (kept in the settings row's ``blocked`` map; off until an admin turns it on, 10 Nov).
FILL_KEY = "apollo_fill_on"
ALERT_KEY = "apollo_daily_alert"
CRUSTDATA_FILL_KEY = "crustdata_fill_on"  # Crustdata asks for what MoltSets and Apollo left blank; off until an admin turns it on
PROSPEO_FILL_KEY = "prospeo_fill_on"  # Prospeo, the fourth step: it asks for what MoltSets, Apollo and Crustdata left blank; off until an admin turns it on
CRUSTDATA_CAP_KEY = "crustdata_daily_cap"  # credits in any rolling 24 hours before Crustdata stops asking; 0 = no cap
BLOCK_PHONE, BLOCK_LOOKUP = timedelta(hours=6), timedelta(hours=1)
_LIMIT_WORDS = ("token", "credit", "quota", "rate limit", "rate-limit", "too many requests", "429", "limit reached", "out of")


@dataclasses.dataclass(frozen=True)
class Settings:
    order: dict[str, list[str]]
    phone_token_floor: int
    records_per_hour: int
    alert_emails: list[str]
    blocked: dict[str, Any]
    apollo_fill_on: bool = False
    crustdata_fill_on: bool = False
    crustdata_daily_cap: int = 0
    prospeo_fill_on: bool = False
    tokens_stale_hours: int = 24
    tokens_override: int | None = None
    tokens_override_at: datetime | None = None
    tokens_override_by_id: uuid.UUID | None = None


@dataclasses.dataclass(frozen=True)
class Tokens:
    """The phone-token count the CRM goes by. ``value`` None means unknown: no recent report, so phone is served and the failure switch is what guards against a real shortage."""

    value: int | None
    at: datetime | None
    source: str | None  # "studio", "admin", or None when there is no count at all
    by_id: uuid.UUID | None = None
    stale: bool = False  # a count exists but is too old to trust
    last: int | None = None  # the count as last given, even when too old to go by


def _cap(blocked: dict[str, Any] | None) -> int:
    value = (blocked or {}).get(CRUSTDATA_CAP_KEY)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


async def load_settings(session: AsyncSession) -> Settings:
    row = await session.get(EnrichmentSettingsRecord, 1)
    stored = row.provider_order if row is not None and isinstance(row.provider_order, dict) else {}
    order = {field: [name for name in stored.get(field, DEFAULT_ORDER[field]) if name in PROVIDERS] or list(DEFAULT_ORDER[field]) for field in FIELDS}
    return Settings(
        order=order, phone_token_floor=row.phone_token_floor if row is not None else 10, records_per_hour=row.records_per_hour if row is not None else 1000,
        alert_emails=[str(email) for email in (row.alert_emails if row is not None and isinstance(row.alert_emails, list) else [])], blocked=dict(row.blocked or {}) if row is not None else {},
        apollo_fill_on=bool((row.blocked or {}).get(FILL_KEY)) if row is not None else False, crustdata_fill_on=bool((row.blocked or {}).get(CRUSTDATA_FILL_KEY)) if row is not None else False,
        crustdata_daily_cap=_cap(row.blocked if row is not None else None),
        prospeo_fill_on=bool((row.blocked or {}).get(PROSPEO_FILL_KEY)) if row is not None else False, tokens_stale_hours=row.tokens_stale_hours if row is not None else 24, tokens_override=row.tokens_override if row is not None else None,
        tokens_override_at=row.tokens_override_at if row is not None else None, tokens_override_by_id=row.tokens_override_by_id if row is not None else None,
    )  # fmt: skip


async def load_order(session: AsyncSession) -> dict[str, list[str]]:
    return (await load_settings(session)).order


async def save_settings(session: AsyncSession, order: dict[str, list[str]], phone_token_floor: int, records_per_hour: int, alert_emails: list[str], by: uuid.UUID | None, now: datetime, *, tokens_stale_hours: int | None = None, tokens_now: int | None = None, apollo_fill_on: bool | None = None, apollo_daily_alert: int | None = None, crustdata_fill_on: bool | None = None, crustdata_daily_cap: int | None = None, prospeo_fill_on: bool | None = None, alerts: dict[str, Any] | None = None) -> Settings:
    clean: dict[str, list[str]] = {}
    for field in FIELDS:
        names = order.get(field)
        if not isinstance(names, list) or not names or any(name not in PROVIDERS for name in names) or len(set(names)) != len(names):
            raise Unprocessable(f"{field} needs one to three of {', '.join(PROVIDERS)}, each once.")
        clean[field] = names
    if phone_token_floor < 0 or records_per_hour < 1:
        raise Unprocessable("The phone-token floor can't be negative and the hourly limit needs at least 1.")
    row = await session.get(EnrichmentSettingsRecord, 1)
    if row is None:
        row = EnrichmentSettingsRecord(id=1, blocked={})
        session.add(row)
    row.provider_order, row.phone_token_floor, row.records_per_hour, row.alert_emails = clean, phone_token_floor, records_per_hour, sorted({email.strip().lower() for email in alert_emails if email.strip()})
    row.updated_at, row.updated_by_id = now, by
    if apollo_fill_on is not None:
        row.blocked = {**(row.blocked or {}), FILL_KEY: bool(apollo_fill_on)}
    if crustdata_fill_on is not None:
        row.blocked = {**(row.blocked or {}), CRUSTDATA_FILL_KEY: bool(crustdata_fill_on)}
    if crustdata_daily_cap is not None:
        if crustdata_daily_cap < 0:
            raise Unprocessable("The Crustdata daily cap can't be negative (0 means no cap).")
        row.blocked = {**(row.blocked or {}), CRUSTDATA_CAP_KEY: int(crustdata_daily_cap)}
    if prospeo_fill_on is not None:
        row.blocked = {**(row.blocked or {}), PROSPEO_FILL_KEY: bool(prospeo_fill_on)}
    if apollo_daily_alert is not None:
        if apollo_daily_alert < 1:
            raise Unprocessable("The Apollo daily alert level needs at least 1 credit.")
        row.blocked = {**(row.blocked or {}), ALERT_KEY: int(apollo_daily_alert)}
    if alerts:
        # The provider-alert switch and levels (enrichment/alerts.py) live in the same map, so no migration.
        for name, value in alerts.items():
            if value is None:
                continue
            if name == "provider_alerts_on":
                value = bool(value)
            elif not isinstance(value, int) or isinstance(value, bool) or value < (1 if name == "no_success_runs" else 0):
                raise Unprocessable("The alert levels need whole numbers, and the number of runs needs at least 1.")
            row.blocked = {**(row.blocked or {}), name: value}
    if tokens_stale_hours is not None:
        if tokens_stale_hours < 1:
            raise Unprocessable("A phone-token count can't be trusted for less than an hour.")
        row.tokens_stale_hours = tokens_stale_hours
    if tokens_now is not None:
        if tokens_now < 0:
            raise Unprocessable("A token count can't be negative.")
        if tokens_now != row.tokens_override or row.tokens_override_at is None:
            row.tokens_override, row.tokens_override_at, row.tokens_override_by_id = tokens_now, now, by
    await session.flush()
    return await load_settings(session)


def apollo_may_fill(order: dict[str, list[str]], field: str) -> bool:
    return "apollo" in order.get(field, [])


def moltsets_first(order: dict[str, list[str]], field: str) -> bool:
    return order.get(field, [None])[0] == "moltsets"


async def phone_tokens(session: AsyncSession, now: datetime) -> Tokens:
    """Studio's last report, or the count an admin typed after it, whichever is newer, and unknown once it is older than the settings say."""
    from gtm.modules.migration import guards

    settings = await load_settings(session)
    value, at = await guards.reported_tokens(session)
    chosen = Tokens(value, at, "studio" if value is not None else None, None, False, value)
    if settings.tokens_override is not None and settings.tokens_override_at is not None and (at is None or value is None or settings.tokens_override_at >= at):
        chosen = Tokens(settings.tokens_override, settings.tokens_override_at, "admin", settings.tokens_override_by_id, False, settings.tokens_override)
    if chosen.value is None or chosen.at is None:
        return Tokens(None, chosen.at, chosen.source, chosen.by_id)
    if chosen.at < now - timedelta(hours=settings.tokens_stale_hours):
        return dataclasses.replace(chosen, value=None, stale=True)
    return chosen


async def availability(session: AsyncSession, now: datetime) -> dict[str, bool]:
    """Whether Studio is asked for each field: MoltSets can serve a phone while its phone tokens are above the floor, and email or LinkedIn while under the hourly limit.

    A field MoltSets recently said it couldn't serve (a token or rate-limit error) stays off until its block runs out. A shortage can't fail a run, because the field isn't asked for.
    """
    from gtm.modules.migration import guards

    settings = await load_settings(session)
    left = (await phone_tokens(session, now)).value
    used = await guards.records_since(session, now - timedelta(hours=1))
    phone = (left is None or left > settings.phone_token_floor) and moltsets_first(settings.order, "phone")
    lookup = used < settings.records_per_hour
    found: dict[str, bool] = {}
    for field, ok in (("phone", phone), ("email", lookup and moltsets_first(settings.order, "email")), ("linkedin_url", lookup and moltsets_first(settings.order, "linkedin_url"))):
        until = settings.blocked.get(field)
        blocked = isinstance(until, str) and until > now.isoformat()
        found[field] = ok and not blocked
    return found


async def note_moltsets_error(session: AsyncSession, error: str | None, now: datetime) -> list[str]:
    """A failed run whose error says MoltSets ran out of tokens or hit a limit: Studio isn't asked for the fields it can't serve for a while. Returns the fields."""
    text = (error or "").lower()
    if not text or not any(word in text for word in _LIMIT_WORDS):
        return []
    fields = ["phone"] if "token" in text else ["email", "linkedin_url"]
    row = await session.get(EnrichmentSettingsRecord, 1)
    if row is None:
        row = EnrichmentSettingsRecord(id=1, provider_order={}, blocked={})
        session.add(row)
    blocked = dict(row.blocked or {})
    for field in fields:
        blocked[field] = (now + (BLOCK_PHONE if field == "phone" else BLOCK_LOOKUP)).isoformat()
    row.blocked = blocked
    return fields


def blank_fields(contact: Any, *, phone: bool = False) -> set[str]:
    """What a lookup would fill for this person: an email (or a bounced one), a LinkedIn address, and a phone where asked (none, or one known to be wrong)."""
    missing = set()
    if not (contact.email or "").strip() or contact.email_status == "bounced":
        missing.add("email")
    if not (contact.linkedin_url or "").strip():
        missing.add("linkedin_url")
    if phone and (not (contact.phone or "").strip() or contact.phone_status == "invalid"):
        missing.add("phone")
    return missing


def _restrict(facts: commands.PersonFacts, fields: set[str]) -> commands.PersonFacts:
    keep = {"provider_id": facts.provider_id}
    for field in fields:
        keep[field] = getattr(facts, field)
        if field == "email":
            keep["email_verified"] = facts.email_verified
    return dataclasses.replace(commands.PersonFacts(), **keep)


async def asked_recently(session: AsyncSession, contact_id: uuid.UUID, field: str, now: datetime, provider: str = "apollo") -> bool:
    if provider == "apollo" and field == "phone" and await session.scalar(select(PhoneRevealRecord.id).where(PhoneRevealRecord.contact_id == contact_id, PhoneRevealRecord.requested_at >= now - RECHECK).limit(1)) is not None:
        return True
    found = await session.scalar(
        select(ProviderCallRecord.id).where(
            ProviderCallRecord.contact_id == contact_id, ProviderCallRecord.provider == provider, ProviderCallRecord.field == field,
            ProviderCallRecord.outcome.in_(("found", "none", "mismatch", "kept")), ProviderCallRecord.at >= now - RECHECK,
        ).limit(1)
    )  # fmt: skip
    return found is not None


def record(session: AsyncSession, provider: str, field: str, contact_id: uuid.UUID | None, outcome: str, now: datetime, *, run_id: uuid.UUID | None = None, credits: int = 0, reason: str | None = None, by: uuid.UUID | None = None, estimated: bool = True) -> None:
    session.add(ProviderCallRecord(id=uuid.uuid4(), at=now, provider=provider, field=field, contact_id=contact_id, run_id=run_id, outcome=outcome, credits=credits, estimated=estimated, reason=reason, triggered_by_id=by))


def webhook_token() -> str:
    """The secret in the address Apollo posts a phone number to: derived from the app's signing secret, so there's nothing more to store or rotate by hand."""
    return hmac.new(get_settings().jwt_secret.encode(), b"apollo-phone-webhook", hashlib.sha256).hexdigest()


def webhook_ok(presented: str) -> bool:
    return hmac.compare_digest(webhook_token().encode(), (presented or "").encode())


def webhook_url() -> str:
    return f"{get_settings().frontend_url.rstrip('/')}/api/v1/enrichment/apollo-phone/{webhook_token()}"


async def pending_reveal(session: AsyncSession, contact_id: uuid.UUID) -> PhoneRevealRecord | None:
    return await session.scalar(select(PhoneRevealRecord).where(PhoneRevealRecord.contact_id == contact_id, PhoneRevealRecord.status == "pending").order_by(PhoneRevealRecord.requested_at.desc()).limit(1))


async def apollo_fill(session: AsyncSession, contact_id: uuid.UUID, fields: set[str], now: datetime, *, run_id: uuid.UUID | None = None, by: uuid.UUID | None = None, reason: str | None = None, force: bool = False, rest: bool = False, source: PeopleSource | None = None) -> list[str]:
    """Ask Apollo for these fields of one person and write what it returns by the usual rule: blanks filled, a person's own edit never overwritten.

    ``rest`` also lets Apollo refresh the person's title, seniority and zone (a rep's own re-enrich click). Returns the fields that changed; never raises for a provider error.
    """
    asked = {field for field in fields if force or not await asked_recently(session, contact_id, field, now)}
    if not asked and not rest:
        return []
    key = get_settings().apollo_api_key
    source = source or (ApolloPeople(key) if key else None)
    contact = await session.get(ProspectRecord, contact_id)
    if source is None or contact is None:
        for field in sorted(asked):
            record(session, "apollo", field, contact_id, "error", now, run_id=run_id, reason="Apollo isn't connected." if source is None else "The person is gone.", by=by)
        return []
    name = source.name
    from gtm.modules.accounts.models import AccountRecord
    from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX

    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    domain = account.domain if account is not None and not account.domain.endswith(UNRESOLVED_DOMAIN_SUFFIX) else None
    who = dict(first_name=contact.first_name, last_name=contact.last_name, domain=domain, email=contact.email, linkedin_url=contact.linkedin_url)
    try:
        # The first look never asks for a phone: a reveal is only requested once Apollo's match is known to be this person.
        facts = await source.enrich_person(**who, phone_webhook_url=None)
    except ProviderUnavailable as error:
        for field in sorted(asked):
            record(session, name, field, contact_id, "error", now, run_id=run_id, reason=str(error)[:300], by=by)
        return []
    if facts is None:
        for field in sorted(asked):
            record(session, name, field, contact_id, "none", now, run_id=run_id, reason=reason, by=by)
        return []
    level = identity.assess(contact.first_name, contact.last_name, facts.first_name, facts.last_name)
    if level == identity.MISMATCH:
        # Apollo matched someone else (another surname, another first name): nothing from that match is used.
        for field in sorted(asked):
            record(session, name, field, contact_id, "mismatch", now, run_id=run_id, reason=f"Apollo matched {facts.first_name or ''} {facts.last_name or ''}".strip()[:200] + f", not {contact.first_name} {contact.last_name}", by=by)
        return []
    keep = set(asked)
    flags: list[str] = []
    if "email" in keep and facts.email:
        at_account = _email_at_account(facts.email, account)
        kind = identity.email_kind(facts.email, (contact.first_name, contact.last_name), (facts.first_name, facts.last_name))
        if kind == "role":
            keep.discard("email")
            record(session, name, "email", contact_id, "mismatch", now, run_id=run_id, reason="A role address (info@, sales@ and the like) is never written", by=by)
        elif level == identity.WEAK and not at_account:
            keep.discard("email")
            record(session, name, "email", contact_id, "mismatch", now, run_id=run_id, reason=f"Only a weak name match, and the email is at {facts.email.rsplit('@', 1)[-1]}, not the account's domain"[:200], by=by)
        else:
            # A sister or parent company's domain is fine when the name matches: written, and flagged so it can be looked at. Nothing is added to the account's aliases.
            if not at_account:
                flags.append("other-domain")
            if kind == "unusual":
                flags.append("unusual-address")
    notes = "; ".join(item for item in (reason, *flags) if item) or None
    if "email" in keep and facts.email and contact.email and contact.email_status == "bounced":
        if facts.email.strip().lower() == contact.email.strip().lower():
            keep.discard("email")
            record(session, name, "email", contact_id, "none", now, run_id=run_id, reason="The same address as the one that bounced", by=by)
        else:
            # The old address bounced: Apollo's replaces it, and the old one is kept in the contact's data.
            data = dict(contact.enrichment_data or {})
            contact.enrichment_data = {**data, "previous_emails": [*(data.get("previous_emails") or []), contact.email]}
            contact.email, contact.email_status, contact.email_verified = None, "unknown", False
            await session.flush()
    waiting = False
    if "phone" in keep and not facts.phone and facts.provider_id and name == "apollo":
        # Now it is this person: ask Apollo to look up their mobile. It arrives by webhook (receive_phone), so nothing is spent or recorded for it until then.
        try:
            again = await source.enrich_person(**who, phone_webhook_url=webhook_url())
        except ProviderUnavailable as error:
            keep.discard("phone")
            record(session, name, "phone", contact_id, "error", now, run_id=run_id, reason=str(error)[:300], by=by)
            again = None
        if again is not None and again.provider_id == facts.provider_id and identity.assess(contact.first_name, contact.last_name, again.first_name, again.last_name) != identity.MISMATCH:
            waiting = True
            session.add(PhoneRevealRecord(id=uuid.uuid4(), contact_id=contact_id, apollo_person_id=str(facts.provider_id), status="pending", requested_at=now, run_id=run_id, triggered_by_id=by))
    allowed = keep | ({"title", "seniority", "timezone"} if rest else set())
    changed = await commands.apply_enrichment(session, contact_id, _restrict(facts, allowed), source=name, raw={"provider_id": facts.provider_id} if facts.provider_id else {})
    if "phone" in changed:
        # Where the number came from and what kind it is, as the other paths set them.
        mine = await session.get(ProspectRecord, contact_id)
        if mine is not None:
            mine.phone_source, mine.phone_type = name, facts.phone_type
    for field in sorted(keep - ({"phone"} if waiting else set())):
        got = bool(getattr(facts, field))
        # Apollo had a value but it wasn't written (the person already has one of their own, or the address belongs to another contact): still a credit spent, and said so.
        outcome, why = ("found", notes if field == "email" else reason) if got and field in changed else (("kept", await _why_kept(session, contact, field, getattr(facts, field))) if got else ("none", reason))
        record(session, name, field, contact_id, outcome, now, run_id=run_id, credits=CREDITS[field] if got else 0, reason=why, by=by)
    if flags and "email" in changed:
        # For a person to review: where this email's flags are kept on the contact.
        mine = await session.get(ProspectRecord, contact_id)
        if mine is not None:
            data = dict(mine.enrichment_data or {})
            mine.enrichment_data = {**data, "review_flags": {**(data.get("review_flags") or {}), "email": flags}}
    return changed


def _email_at_account(email: str, account: Any) -> bool:
    """An email Apollo gives is kept only if it is at the account's own domain (or one of its aliases): a match now at another company is not this person's work address here."""
    from gtm.modules.sourcing.names import root_domain

    if account is None:
        return True
    own = {root_domain(account.domain), *(root_domain(alias) for alias in (account.additional_domains if isinstance(account.additional_domains, list) else []))} - {""}
    return not own or root_domain(email.rsplit("@", 1)[-1]) in own


async def _why_kept(session: AsyncSession, contact: Any, field: str, value: str | None) -> str:
    if field == "email" and value and await commands.email_taken(session, value, except_id=contact.id):
        return "Not written: that address is on another contact"
    return f"Not written: they already have a {field.replace('_url', '').replace('_', ' ')} of their own"
