"""Website forms into the CRM (M1, 16 Nov 2026): a Framer form webhook becomes an inbound lead.

Order of events, and why a lead is never lost:
  1. The signature is checked against the raw body (constant-time). A bad or missing one is a 401 and NOTHING is stored.
  2. The delivery is written to ``website_captures`` and committed before anything else is looked at.
  3. The form key maps it to a lead type, channel and side; an unknown or switched-off key still makes a lead (type "other") and a note.
  4. The lead goes through the same ``service.receive`` as every other sender, so duplicates, test domains and attribution work as they do there.
  5. Whatever step 3 or 4 does wrong, the capture stays, the answer to Framer is still 2xx, and the capture says what failed.
The whole route is OFF (404) until ``website_webhook_on``. Nothing here sends anything outward except the arrival chat post, which has its own switch.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake import activity, service
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadAutomationRecord, WebsiteCaptureRecord, WebsiteFormRecord, WebsiteWebhookRecord
from gtm.modules.intake.schemas import LeadIn
from gtm.platform import secrets as sealed

MAX_BODY = 64 * 1024
REPLAY_WINDOW = timedelta(minutes=5)
PREVIOUS_FOR = timedelta(hours=24)
RATE_PER_MINUTE = 30
SIGNATURE_HEADERS = ("framer-signature", "x-framer-signature", "x-signature")
SUBMISSION_HEADERS = ("framer-webhook-submission-id", "x-framer-submission-id")
TIMESTAMP_HEADERS = ("framer-webhook-timestamp", "x-framer-timestamp")
HONEYPOT_KEYS = ("hp", "honeypot", "website_hp", "_hp", "bot_field", "botfield")
LEAD_TYPES = ("demo_request", "contact_sales", "content_download", "event", "partnership", "other")
BRIDGE_TYPES = ("demo_request", "contact_sales")  # accepted without the qualifier, when the bridge switch is on
FORM_KEY = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")
# Framer sends the field labels the form's designer typed, so every spelling of a field we know is accepted (lower-case, spaces and punctuation removed).
ALIASES: dict[str, tuple[str, ...]] = {
    "email": ("email", "emailaddress", "workemail", "businessemail", "youremail"),
    "first_name": ("firstname", "first", "fname", "givenname"),
    "last_name": ("lastname", "last", "lname", "surname", "familyname"),
    "name": ("name", "fullname", "yourname"),
    "company": ("company", "companyname", "organization", "organisation", "employer", "account"),
    "website": ("website", "companywebsite", "companyurl", "domain", "url", "site"),
    "title": ("title", "jobtitle", "role", "designation", "position"),
    "phone": ("phone", "phonenumber", "mobile", "telephone", "tel"),
    "country": ("country", "region", "location"),
    "linkedin_url": ("linkedin", "linkedinurl", "linkedinprofile"),
    "message": ("message", "comments", "comment", "notes", "howcanwehelp", "whatareyoulookingfor", "anythingelse", "details", "yourmessage"),
    "utm_source": ("utmsource",), "utm_medium": ("utmmedium",), "utm_campaign": ("utmcampaign",), "utm_content": ("utmcontent",), "utm_term": ("utmterm",),
    "landing_page_url": ("landingpageurl", "landingpage", "pageurl", "page", "referrer", "sourceurl", "pagepath"),
}  # fmt: skip
_BY_ALIAS = {alias: field for field, names in ALIASES.items() for alias in names}
_rate: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def _squash(label: str) -> str:
    return re.sub(r"[^a-z0-9]", "", label.lower())


def over_rate(ip: str, form_key: str, now: float | None = None) -> bool:
    """More than RATE_PER_MINUTE deliveries a minute from one address to one form: the caller answers 429 and Framer retries, so nothing is lost."""
    at = time.monotonic() if now is None else now
    window = _rate[(ip, form_key)]
    while window and at - window[0] > 60:
        window.popleft()
    if len(window) >= RATE_PER_MINUTE:
        return True
    window.append(at)
    return False


# ---- the signature ---------------------------------------------------------------------------------------------------------------------------


def candidates(secret: str, body: bytes, submission_id: str | None) -> list[str]:
    """What a correct signature would be. Framer signs the body followed by the submission id with HMAC-SHA256; a plain body signature is accepted too.
    The scheme is confirmed against the first real delivery (the capture keeps what was sent) before the switch goes on."""
    key = secret.encode()
    out = [hmac.new(key, body + (submission_id or "").encode(), hashlib.sha256).hexdigest()] if submission_id else []
    out.append(hmac.new(key, body, hashlib.sha256).hexdigest())
    return out


def signature_ok(secrets: list[str], body: bytes, submission_id: str | None, header: str | None) -> bool:
    """Constant-time. Every candidate for every secret is compared, with no early exit on the first match, so timing says nothing about which part was right."""
    sent = (header or "").strip().lower().removeprefix("sha256=")
    if not sent or not secrets:
        return False
    ok = False
    for secret in secrets:
        for want in candidates(secret, body, submission_id):
            ok |= hmac.compare_digest(want.encode(), sent.encode())
    return ok


def fresh(timestamp: str | None, now: datetime) -> bool:
    """No timestamp sent: nothing to check (a repeat is caught by the submission id). A timestamp, in seconds or milliseconds, must be within the window."""
    if not timestamp:
        return True
    try:
        value = float(timestamp)
    except ValueError:
        return False
    value = value / 1000 if value > 10**11 else value
    return abs(now.timestamp() - value) <= REPLAY_WINDOW.total_seconds()


async def secrets_in_force(session: AsyncSession, now: datetime) -> list[str]:
    row = await session.get(WebsiteWebhookRecord, 1)
    if row is None:
        return []
    found = [sealed.unseal(row.secret)] if row.secret else []
    if row.previous_secret and row.previous_until and row.previous_until > now:
        found.append(sealed.unseal(row.previous_secret))
    return [one for one in found if one]


async def set_secret(session: AsyncSession, value: str, by: uuid.UUID | None, now: datetime) -> WebsiteWebhookRecord:
    """Replace the signing secret. The one before stays valid for 24 hours so Framer can be changed second. Never returned, never logged."""
    row = await session.get(WebsiteWebhookRecord, 1)
    if row is None:
        row = WebsiteWebhookRecord(id=1)
        session.add(row)
    elif row.secret:
        row.previous_secret, row.previous_until = row.secret, now + PREVIOUS_FOR
    row.secret, row.secret_hint, row.updated_by_id, row.updated_at = sealed.seal(value), value[-4:], by, now
    await session.commit()
    return row


# ---- the payload -----------------------------------------------------------------------------------------------------------------------------


def flatten(payload: Any) -> dict[str, Any]:
    """Framer posts the field labels and values as one JSON object; a nested "fields" or "data" object is read the same way."""
    if not isinstance(payload, dict):
        return {}
    flat = {str(k): v for k, v in payload.items() if not isinstance(v, (dict, list))}
    for inner in ("fields", "data", "form", "submission"):
        if isinstance(payload.get(inner), dict):
            flat.update({str(k): v for k, v in payload[inner].items() if not isinstance(v, (dict, list))})
    return flat


def honeypot_filled(flat: dict[str, Any]) -> bool:
    return any(_squash(k) in HONEYPOT_KEYS and str(v).strip() for k, v in flat.items())


def to_lead(flat: dict[str, Any], form: WebsiteFormRecord | None, form_key: str, submission_id: str | None) -> LeadIn:
    """The lead from the form's fields. Fields we know are mapped by alias; everything else rides along in raw (the drafter reads an allowlist of it)."""
    known: dict[str, str] = {}
    extra: dict[str, Any] = {}
    for label, value in flat.items():
        text = str(value).strip() if value is not None and not isinstance(value, bool) else ""
        field = _BY_ALIAS.get(_squash(label))
        if _squash(label) in HONEYPOT_KEYS:
            continue
        if field and text and field not in known:
            known[field] = text
        elif text:
            extra[label[:80]] = text[:1000]
    kind = form.lead_type if form else "other"
    return LeadIn(**known, form=(form.label if form else form_key)[:200], external_id=submission_id, **{"lead_type": kind, "form_key": form_key, **extra})


# ---- the delivery ----------------------------------------------------------------------------------------------------------------------------


async def capture(session: AsyncSession, form_key: str, body: bytes, submission_id: str | None, ip: str | None) -> WebsiteCaptureRecord:
    """Step 2: the delivery, as it came, committed on its own. If this fails the route answers 5xx and Framer retries."""
    row = WebsiteCaptureRecord(id=uuid.uuid4(), form_key=form_key, submission_id=(submission_id or None) and submission_id[:200], body=body.decode("utf-8", "replace"), ip=ip)
    session.add(row)
    await session.commit()
    return row


async def repeat_of(session: AsyncSession, form_key: str, submission_id: str | None, this: uuid.UUID) -> WebsiteCaptureRecord | None:
    if not submission_id:
        return None
    return await session.scalar(select(WebsiteCaptureRecord).where(WebsiteCaptureRecord.form_key == form_key, WebsiteCaptureRecord.submission_id == submission_id,
                                                                  WebsiteCaptureRecord.id != this, WebsiteCaptureRecord.outcome.in_(("lead", "duplicate", "spam"))).limit(1))  # fmt: skip


async def make_lead(session: AsyncSession, row: WebsiteCaptureRecord, cfg: LeadAutomationRecord, now: datetime) -> str:
    """Steps 3 and 4. Returns the capture's outcome. Raises nothing the route needs to handle: a failure is written on the capture by ``process``."""
    try:
        payload = json.loads(row.body)
    except ValueError:
        row.outcome, row.error = "error", "The body wasn't JSON; it is kept here."
        return row.outcome
    flat = flatten(payload)
    form = await session.scalar(select(WebsiteFormRecord).where(WebsiteFormRecord.form_key == row.form_key, WebsiteFormRecord.active.is_(True)))
    lead_in = to_lead(flat, form, row.form_key, row.submission_id)
    channel = form.channel if form else None
    result = await service.receive(session, [lead_in], form=lead_in.form, channel=channel, key=None)
    if result.ids:
        lead = await session.get(Lead, result.ids[0])
    elif result.errors:
        lead = await _keep_anyway(session, lead_in, channel, result.errors[0].message)  # a form with no usable contact detail is still a lead, waiting for a person
    else:
        row.outcome = "duplicate"  # the same person was already waiting; receive() counted it
        return row.outcome
    row.lead_id = lead.id
    lead.raw = {**(lead.raw or {}), "lead_type": lead_in.model_extra.get("lead_type"), "form_key": row.form_key, "website_capture": str(row.id)}
    if form is None:
        activity.add(session, lead.id, "arrived", f"The form key '{row.form_key}' isn't in the website forms table (or is switched off), so this is filed as type other. An admin can add it in Settings, Lead automation.", agent="Website form")
    if form is not None and form.side == "partnership":
        lead.side = "partnership"
    if honeypot_filled(flat):
        lead.status, lead.reason = "test", "A hidden field of the form was filled, which people don't do: kept aside, not deleted."
        row.outcome = "spam"
    else:
        row.outcome = "lead"
    return row.outcome


async def _keep_anyway(session: AsyncSession, lead_in: LeadIn, channel: str | None, why: str) -> Lead:
    first, _, rest = (lead_in.name or "").partition(" ")
    lead = Lead(id=uuid.uuid4(), source="api", channel=channel, form=lead_in.form, email=None, first_name=(lead_in.first_name or first or None), last_name=(lead_in.last_name or rest or None),
                company_name=lead_in.company, message=lead_in.message, raw=lead_in.model_dump(mode="json", exclude_none=True), attribution={}, status="pending", reason=why)  # fmt: skip
    session.add(lead)
    await session.flush()
    activity.add(session, lead.id, "arrived", f"Arrived from the website form with no usable contact detail ({why}): kept for a person.", agent="Website form")
    return lead


async def process(session: AsyncSession, row: WebsiteCaptureRecord, cfg: LeadAutomationRecord, now: datetime) -> str:
    """Make the lead. Anything that goes wrong leaves the capture, says what, and is still a success to Framer."""
    if (earlier := await repeat_of(session, row.form_key, row.submission_id, row.id)) is not None:
        row.outcome, row.lead_id = "duplicate", earlier.lead_id
        return row.outcome
    capture_id = row.id
    try:
        outcome = await make_lead(session, row, cfg, now)  # receive() commits the lead itself, so no savepoint here
        await session.commit()
        return outcome
    except Exception as error:  # noqa: BLE001 - the capture was committed first and is the safety net
        await session.rollback()
        kept = await session.get(WebsiteCaptureRecord, capture_id)
        if kept is not None:
            kept.outcome, kept.error = "error", f"{type(error).__name__}: {str(error)[:300]}"
            await session.commit()
        return "error"


# ---- the alert on arrival and the demo bridge --------------------------------------------------------------------------------------------------


async def arrival_alert(session: AsyncSession, lead: Lead, cfg: LeadAutomationRecord, now: datetime) -> str:
    """One chat post when a website lead arrives (its own switch, off): "New website lead: name (company), form, waiting for an SDR". A failed post never touches the lead."""
    from gtm.modules.intake import follow_up, side

    if not cfg.arrival_alert_on or lead.status != "pending":
        return "off"
    space = side.PARTNER_SPACE if lead.side == "partnership" else follow_up.SPACE_KEY
    try:
        async with session.begin_nested():
            return await side._post(session, space, lead, f"New website lead: {side._who(lead)}, {lead.form or 'a website form'}. It is in the lead inbox waiting for an SDR.", now, "chat_posted", "new-lead alert", "the approvers")
    except Exception as error:  # noqa: BLE001
        activity.add(session, lead.id, "chat_posted", f"The new-lead alert failed: {str(error)[:200]}", agent="Website form")
        return "failed"


def bridge_type(lead: Lead) -> str | None:
    from gtm.modules.intake.sequence_start import lead_type

    raw = lead.raw or {}
    return raw.get("lead_type") if raw.get("lead_type") in LEAD_TYPES else lead_type(lead.channel, lead.form)


async def bridge(session: AsyncSession, now: datetime, cfg: LeadAutomationRecord) -> int:
    """Demo-request and contact-sales leads with a company address are taken as fit without the qualifier (its own switch, off) and go to the rotation.
    A lead with no company address, from free mail, from a partnership form or that arrived before the switch went on is left for a person."""
    from gtm.modules.intake import automation
    from gtm.modules.intake.models import LeadActivityRecord as Event

    if cfg.bridge_since is None:
        return 0
    decided = select(Event.lead_id).where(Event.kind.in_(("fit", "not_a_fit", "assigned")))
    leads = (await session.scalars(select(Lead).where(Lead.status == "pending", Lead.domain.is_not(None), Lead.received_at >= cfg.bridge_since,
                                                      Lead.id.not_in(decided)).order_by(Lead.received_at).limit(automation.BATCH).with_for_update(skip_locked=True))).all()  # fmt: skip
    moved = 0
    for lead in leads:
        if lead.side == "partnership" or bridge_type(lead) not in BRIDGE_TYPES or (lead.domain or "").lower() in service.FREE_MAIL:
            continue
        activity.add(session, lead.id, "fit", f"Fit by rule: a {bridge_type(lead).replace('_', ' ')} from {lead.domain} is accepted without the qualifier (the bridge switch is on).", agent=automation.AGENT, detail={"rule": "bridge"})
        events = await automation._events(session, lead.id)
        try:
            async with session.begin_nested():
                await automation.settle(session, lead, events, cfg, now)
            moved += 1
        except Exception as error:  # noqa: BLE001 - the lead stays pending and visible
            activity.add(session, lead.id, "assigned", f"The bridge could not assign this lead and left it for a person: {str(error)[:200]}", agent=automation.AGENT)
    await session.commit()
    return moved


# ---- Settings --------------------------------------------------------------------------------------------------------------------------------

WEBHOOK_PATH = "/api/v2/intake/webhooks/framer/"


async def save_forms(session: AsyncSession, body: Any) -> None:
    """Replace the table. A form key can't repeat; a partnership form is the partnership side. Forms are switched off, never deleted, by their active flag."""
    from gtm.platform.errors import Unprocessable

    seen: set[str] = set()
    for one in body.forms:
        if not FORM_KEY.match(one.form_key) or one.form_key in seen:
            raise Unprocessable(f"'{one.form_key}': the form key must be lower-case letters, digits, - or _, and used once.")
        seen.add(one.form_key)
    existing = {row.form_key: row for row in (await session.scalars(select(WebsiteFormRecord))).all()}
    for one in body.forms:
        row = existing.pop(one.form_key, None) or WebsiteFormRecord(id=uuid.uuid4(), form_key=one.form_key)
        row.label, row.lead_type, row.channel, row.active = one.label.strip(), one.lead_type, one.channel, one.active
        row.side = "partnership" if one.lead_type == "partnership" else one.side
        session.add(row)
    for gone in existing.values():  # left out of the list: switched off, kept (leads and captures point at its key)
        gone.active = False


async def setup_view(session: AsyncSession) -> Any:
    from sqlalchemy import func

    from gtm.modules.intake.schemas import WebsiteFormIn, WebsiteSetup

    hook = await session.get(WebsiteWebhookRecord, 1)
    forms = (await session.scalars(select(WebsiteFormRecord).order_by(WebsiteFormRecord.form_key))).all()
    unmade = await session.scalar(select(func.count()).select_from(WebsiteCaptureRecord).where(WebsiteCaptureRecord.outcome == "error")) or 0
    return WebsiteSetup(secret_set=bool(hook and hook.secret), secret_hint=hook.secret_hint if hook else None, last_delivery_at=hook.last_delivery_at if hook else None,
                        webhook_path=WEBHOOK_PATH, forms=[WebsiteFormIn(form_key=f.form_key, label=f.label, lead_type=f.lead_type, channel=f.channel, side=f.side, active=f.active) for f in forms],
                        captures_unmade=unmade)  # fmt: skip
