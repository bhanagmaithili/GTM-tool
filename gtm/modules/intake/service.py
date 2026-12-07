"""The lead inbox: leads from senders and uploaded lists, matched to the CRM, and what marketing does with each.

Receiving never writes an account, prospect or deal. A person accepts a lead from the inbox, and the page
adds it through the same checks as adding a prospect by hand; this records the outcome.
"""
from __future__ import annotations

import re
import uuid
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import JSON, Integer, case, column, func, or_, select, table, true
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import motion as account_motion
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intake import activity, routing, side as lead_side, tabs, test_identity
from gtm.modules.intake import calculator, channel as touch_channel, first_touch, lead_source
from gtm.modules.intake.attribution import merge, normalise
from gtm.modules.marketing_assets.match import with_asset
from gtm.modules.marketing_briefs.lead_match import with_campaign
from gtm.modules.intake.models import InboundLeadRecord, IntegrationKeyRecord
from gtm.modules.intake.schemas import AddLeadResult, Attribution, Decision, ImportRequest, InboundLead, Inbox, IntakeError, IntakeResult, LeadIn, LeadMatch
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import picklists
from gtm.platform.auth import Actor
from gtm.platform.domains import is_test_prospect
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.picklists import PicklistOption
from gtm.platform.schemas import PersonRef

Lead = InboundLeadRecord
FREE_MAIL = frozenset({"gmail.com", "googlemail.com", "yahoo.com", "outlook.com", "hotmail.com", "live.com", "icloud.com", "me.com", "aol.com",
                       "proton.me", "protonmail.com", "yandex.com", "zoho.com", "gmx.com", "mail.com", "rediffmail.com"})  # fmt: skip
HAND = "Added by hand"
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CHOSEN_SIDE = {"demo_request": "sales", "contact_sales": "sales", "content_download": "sales", "event": "sales", "partnership": "partnership"}  # the side a chosen type means
REPEAT_WINDOW = timedelta(days=30)  # the same person still waiting from within this is a duplicate
_settings = table("workspace_settings", column("id", Integer), column("internal_domains", JSON))


def host(value: str | None) -> str | None:
    text = (value or "").strip().lower()
    text = re.sub(r"^[a-z]+://", "", text).split("/")[0].split("?")[0].split(":")[0].removeprefix("www.")
    return text if "." in text else None


def linkedin(value: str | None) -> str | None:
    """A LinkedIn profile as one comparable address (https://www.linkedin.com/in/name), or None when it isn't a profile link."""
    text = " ".join((value or "").split())
    match = re.search(r"linkedin\.com/(in|pub)/([^/?#\s]+)", text, re.I)
    return f"https://www.linkedin.com/in/{match.group(2).lower()}" if match else None


def clean(lead: LeadIn) -> dict[str, str | None] | str:
    """The lead's fields, tidied; or why it can't be taken."""
    tidy = {key: " ".join(value.split()) or None if isinstance(value, str) else None for key, value in lead.model_dump().items()}
    email = (tidy["email"] or "").lower() or None
    if email and not EMAIL.match(email):
        return f"{email} isn't an email address."
    first, last = tidy["first_name"], tidy["last_name"]
    if not (first or last) and tidy["name"]:
        first, _, rest = tidy["name"].partition(" ")
        last = rest or None
    domain = host(tidy["website"]) or (email.split("@")[1] if email and email.split("@")[1] not in FREE_MAIL else None)
    if not email and not ((first or last) and (tidy["company"] or domain)):
        return "A lead needs an email, or a name and a company."
    return {"email": email, "first_name": first and first[:120], "last_name": last and last[:120], "company_name": tidy["company"],
            "domain": domain and domain[:200], "title": tidy["title"], "phone": tidy["phone"], "country": tidy["country"],
            "message": (lead.message or "").strip() or None}  # fmt: skip


async def internal_domains(session: AsyncSession) -> set[str]:
    stored = await session.scalar(select(_settings.c.internal_domains).where(_settings.c.id == 1))
    found = {d for d in (host(str(item)) for item in stored or []) if d} if isinstance(stored, list) else set()
    return found or {"beacon.li"}


async def sources(session: AsyncSession) -> list[PicklistOption]:
    """The marketing channels leads are filed under (Settings → Fields & options → Marketing channels)."""
    return await picklists.options(session, "deal", "marketing_source")


def serialize_channel(value: str | None, options: list[PicklistOption]) -> str | None:
    """A channel as accounts and deals store it: a channel's value, "<value>:<one of its options>", "events:<name>" or
    "other:<text>". None when it isn't one, or when the channel has options and none is named: marketing leads need it."""
    text = " ".join((value or "").split())
    if text.startswith(("events:", "other:")) and text.split(":", 1)[1].strip():
        return text
    plain = {option.value: option for option in options if not option.flags.get("needs_detail") and not option.flags.get("needs_event")}
    by_label = {option.label.lower(): option.value for option in plain.values()}
    whole = text if text in plain else by_label.get(text.lower())
    if whole is not None:
        return None if plain[whole].items else whole
    head, sep, choice = text.partition(":")
    key = head if head in plain else by_label.get(head.strip().lower())
    if not sep or key is None:
        return None
    named = next((item for item in plain[key].items or [] if item.lower() == choice.strip().lower()), None)
    return f"{key}:{named}" if named else None


def channel_label(value: str | None, options: list[PicklistOption]) -> str | None:
    if not value:
        return None
    kind, _, detail = value.partition(":")
    labels = {option.value: option.label for option in options}
    return f"{labels.get(kind, kind.title())} · {detail}" if detail else labels.get(value, value)


def _card_label(record: Lead, options: list[PicklistOption]) -> str | None:
    """What a lead's card says it is: a lead added by hand names the type chosen ("Added by hand · Content download"), never the generic "Other"."""
    kind = (record.raw or {}).get("lead_type")
    if record.form == HAND and kind and kind != "other":
        return f"{HAND} · {kind.replace('_', ' ').capitalize()}"
    if source := lead_source.source_for(kind, (record.attribution or {}).get("landing_page_url")):
        return source
    return channel_label(record.channel, options)


def _origin(record: Lead, website: bool = False) -> str:
    """Where a lead came from, for its history line: never raises, whatever the lead is missing."""
    if record.form == HAND:
        return HAND
    base = (f"the list {record.form}" if record.form else "an imported list") if record.source == "import" and not website else (f"the form {record.form}" if record.form else "a sender")
    return base + (f" ({record.channel})" if record.channel else "")


async def receive(session: AsyncSession, leads: list[LeadIn], *, key: IntegrationKeyRecord | None = None, form: str | None = None,
                  channel: str | None = None, imported_by: uuid.UUID | None = None,
                  attribution: dict[str, str] | None = None, commit: bool = True, website: bool = False) -> IntakeResult:  # fmt: skip
    options, internal = await sources(session), await internal_domains(session)
    since = datetime.now(UTC) - REPEAT_WINDOW
    result = IntakeResult(received=len(leads), pending=0, duplicates=0, tests=0)
    for index, lead in enumerate(leads):
        fields = clean(lead)
        if isinstance(fields, str):
            result.errors.append(IntakeError(index=index, message=fields))
            continue
        if key and lead.external_id and await session.scalar(select(Lead.id).where(Lead.key_id == key.id, Lead.external_id == lead.external_id)):
            result.duplicates += 1
            continue
        domain = fields["email"].split("@")[1] if fields["email"] else fields["domain"]
        test = bool(domain) and not is_test_prospect(fields["email"]) and any(domain == own or domain.endswith(f".{own}") for own in internal)
        waiting = fields["email"] and await session.scalar(
            select(Lead.id).where(func.lower(Lead.email) == fields["email"], Lead.is_test.is_(False), Lead.status == "pending", Lead.received_at >= since)
        )  # fmt: skip
        if waiting and not test:
            result.duplicates += 1
            continue
        if test and fields["email"] and fields["domain"] == fields["email"].split("@")[1]:
            fields["domain"] = test_identity.stand_in(fields["company_name"])  # never our own domain: each test lead is the company typed on it
        raw = lead.model_dump(mode="json", exclude_none=True)
        tracked = merge(normalise(lead.model_dump()), attribution or {})
        if attribution:  # the list's defaults fill what the row lacks, and the filled fields are normalised with the landing page last
            tracked = normalise(tracked)
        tracked = await with_campaign(session, tracked)  # the campaign whose key is the lead's utm_campaign (B17-2)
        tracked = await with_asset(session, tracked)  # the marketing asset it came through, when one matches; never stops a lead
        tracked = {**tracked, **touch_channel.place(tracked, website=website)}  # the channel by the flow document's rules; a website form with nothing to go on is Direct
        if lead.linkedin_url:
            raw["linkedin_url"] = linkedin(lead.linkedin_url) or lead.linkedin_url.strip()
        record = Lead(
            id=uuid.uuid4(), source="api" if key else "import", channel=serialize_channel(lead.channel, options) or channel or (key.channel if key else None),
            form=" ".join((lead.form or "").split()) or form, external_id=lead.external_id if key else None, key_id=key.id if key else None,
            imported_by_id=imported_by, status="pending", is_test=test, raw=raw, attribution=tracked, **fields,
        )  # fmt: skip
        session.add(record)
        await session.flush()
        await activity.record(
            session, record.id, "arrived", lambda record=record, test=test: f"Arrived from {_origin(record, website)}" + (", a test lead: it runs the whole flow and nothing is ever sent outside" if test else ""),
            detail={"source": record.source, "channel": record.channel, "form": record.form, **({"attribution": tracked} if tracked else {})}, actor_id=imported_by,
        )  # fmt: skip
        result.ids.append(record.id)
        if test:
            result.tests += 1
        else:
            result.pending += 1
    if commit:  # a caller inside its own savepoint (the Zoom pull, whose dry run must undo everything) asks for no commit
        await session.commit()
    else:
        await session.flush()
    return result


async def import_rows(session: AsyncSession, actor: Actor, body: ImportRequest) -> IntakeResult:
    channel = serialize_channel(body.channel, await sources(session)) or f"events:{' '.join(body.form.split())}"
    return await receive(session, body.rows, form=" ".join(body.form.split()), channel=channel, imported_by=actor.user_id,
                         attribution=normalise(body.attribution.model_dump()) if body.attribution else None)


async def add_one(session: AsyncSession, actor: Actor, lead: LeadIn) -> AddLeadResult:
    """One lead typed in by a person, through the same path as an imported row. The same person already in the inbox is opened, not added twice."""
    tidy = clean(lead)
    if isinstance(tidy, str):
        raise Unprocessable(tidy)
    if not tidy["email"]:
        raise Unprocessable("An email is needed.")  # a name isn't: a content download often brings an email and nothing else
    address = linkedin(lead.linkedin_url)
    if lead.linkedin_url and lead.linkedin_url.strip() and not address:
        raise Unprocessable("That doesn't look like a LinkedIn profile link (linkedin.com/in/...).")
    found = await session.scalar(select(Lead).where(func.lower(Lead.email) == tidy["email"]).order_by(Lead.received_at.desc()).limit(1))
    if found is None and address:
        found = await session.scalar(select(Lead).where(Lead.raw["linkedin_url"].astext == address).order_by(Lead.received_at.desc()).limit(1))
    if found is not None:
        return AddLeadResult(id=found.id, existing=True, status=found.status)
    result = await receive(session, [lead.model_copy(update={"form": HAND, "channel": None, "external_id": None})], form=HAND, channel=f"other:{HAND}", imported_by=actor.user_id)
    if not result.ids:
        raise Unprocessable(result.errors[0].message if result.errors else "That lead wasn't added.")
    if lead.lead_type in CHOSEN_SIDE:  # the type a person chose decides the side, and the qualifier's answer never overrides it (a person can still move it)
        added = await session.get(Lead, result.ids[0])
        added.side, added.motion, added.side_set_by_id = CHOSEN_SIDE[lead.lead_type], lead_side.DEFAULT_MOTION[CHOSEN_SIDE[lead.lead_type]], actor.user_id
        activity.add(session, added.id, "side_set", f"Filed on the {lead_side.SIDE_LABEL[added.side]} side by {actor.name}: the type chosen was {lead.lead_type.replace('_', ' ')}.", actor_id=actor.user_id,
                     detail={"side": added.side, "motion": added.motion, "lead_type": lead.lead_type})  # fmt: skip
        await session.commit()
    return AddLeadResult(id=result.ids[0], existing=False, status=None)


async def names(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    return {row.id: row.name for row in await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))} if ids else {}


async def inbox(session: AsyncSession, status: str, q: str | None, limit: int, offset: int, *, company: str | None = None, designation: str | None = None,
                date_from: date | None = None, date_to: date | None = None, side: str | None = None, importance: str | None = None, sort: str | None = None,
                tab: str | None = None, tests: str = "hide", tag: str | None = None) -> Inbox:  # fmt: skip
    match = []
    if side == "sales":  # leads never asked about a side are sales
        match.append(or_(Lead.side.is_(None), Lead.side == "sales"))
    elif side in ("partnership", "unclear"):
        match.append(Lead.side == side)
    if importance:  # "A", "B", "C", or "none" for a lead with no importance
        match.append(Lead.importance.is_(None) if importance.lower() == "none" else func.upper(Lead.importance) == importance.strip().upper())
    if company and company.strip():
        like = f"%{company.strip()}%"
        match.append(or_(Lead.company_name.ilike(like), Lead.domain.ilike(like)))
    if designation and designation.strip():
        match.append(Lead.title.ilike(f"%{designation.strip()}%"))
    if date_from:
        match.append(Lead.received_at >= datetime.combine(date_from, time.min, tzinfo=UTC))
    if date_to:
        match.append(Lead.received_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=UTC))
    for word in (q or "").split()[:5]:
        like = f"%{word}%"
        match.append(or_(Lead.email.ilike(like), Lead.first_name.ilike(like), Lead.last_name.ilike(like), Lead.company_name.ilike(like), Lead.form.ilike(like)))
    shown = case((Lead.is_test.is_(True), "test"), else_=Lead.status)  # a test lead is only ever listed, and counted, under Tests
    counts = dict((await session.execute(select(shown, func.count()).where(*match).group_by(shown))).all())
    ordering = (*(lead_side.importance_order() if sort == "importance" else ()), Lead.received_at.desc())
    derived, tag_counts, tab_counts = {}, {}, tabs.counts((await session.execute(select(Lead.status, Lead.is_test, func.count()).where(*match).group_by(Lead.status, Lead.is_test))).all(), tests)
    if tab:  # the four tabs: derived from the stored statuses, Tests a filter over them
        visible = {"hide": Lead.is_test.is_(False), "only": Lead.is_test.is_(True), "include": true()}[tests]
        statement = select(Lead).where(*match, Lead.status.in_(tabs.STATUSES[tab]), visible)
    else:
        statement = select(Lead).where(*match, *([shown == status] if status != "all" else [Lead.is_test.is_(False)]))
    if tab == "assigned":  # each lead's tag is worked out for the whole tab, so the tag filter and its counts are exact
        pool = list((await session.scalars(statement.order_by(*ordering).limit(tabs.POOL))).all())
        derived = await tabs.derive(session, pool)
        tag_counts = dict(Counter(d.tag for d in derived.values()))
        pool = [r for r in pool if not tag or derived[r.id].tag == tag]
        total, rows = (len(pool), pool[offset : offset + limit])
    else:
        rows = (await session.scalars(statement.order_by(*ordering).limit(limit).offset(offset))).all()
        total = tab_counts[tab] if tab else counts.get(status, 0) if status != "all" else sum(n for k, n in counts.items() if k != "test")
    emails = {r.email for r in rows if r.email}
    domains = {r.domain for r in rows if r.domain}
    prospects = (await session.execute(select(ProspectRecord.id, ProspectRecord.first_name, ProspectRecord.last_name, ProspectRecord.email).where(
        or_(func.lower(ProspectRecord.email).in_(emails), ProspectRecord.id.in_({r.prospect_id for r in rows if r.prospect_id}))
    ))).all() if emails or any(r.prospect_id for r in rows) else []  # fmt: skip
    accounts = (await session.execute(select(AccountRecord.id, AccountRecord.name, AccountRecord.domain, AccountRecord.assigned_to_id, AccountRecord.lead_origin).where(
        or_(AccountRecord.domain.in_(domains), AccountRecord.id.in_({r.account_id for r in rows if r.account_id})),
        AccountRecord.deleted_at.is_(None), AccountRecord.merged_into_id.is_(None),
    ))).all() if domains or any(r.account_id for r in rows) else []  # fmt: skip
    from types import SimpleNamespace

    from gtm.modules.intake import domain_match

    known = {a.domain for a in accounts}
    for lead_domain, hit in (await domain_match.find(session, {d for d in domains if d not in known})).items():  # another domain of an account, or the main domain of a subdomain: not a new company
        accounts.append(SimpleNamespace(id=hit.id, name=hit.name, domain=lead_domain, assigned_to_id=hit.assigned_to_id, lead_origin=hit.lead_origin))
    keys = {k.id: k.name for k in (await session.scalars(select(IntegrationKeyRecord).where(IntegrationKeyRecord.id.in_({r.key_id for r in rows if r.key_id})))).all()}
    people = await names(session, {r.decided_by_id for r in rows} | {r.imported_by_id for r in rows} | {a.assigned_to_id for a in accounts})
    options = await sources(session)
    partner_ids = [r.id for r in rows if r.side == "partnership"]
    events = {}
    if partner_ids:
        from gtm.modules.intake.automation import events_of

        events = await events_of(session, partner_ids)
    now = datetime.now(UTC)
    people |= await names(session, {r.side_set_by_id for r in rows} | {r.assigned_to_id for r in rows} | {d.ae_id for d in derived.values()})

    def prospect_of(row: Lead) -> LeadMatch | None:
        found = next((p for p in prospects if p.id == row.prospect_id or (not row.prospect_id and row.email and (p.email or "").lower() == row.email)), None)
        return LeadMatch(id=found.id, name=" ".join(filter(None, [found.first_name, found.last_name])) or (found.email or "Prospect")) if found else None

    def account_of(row: Lead) -> LeadMatch | None:
        found = next((a for a in accounts if a.id == row.account_id or (not row.account_id and row.domain and a.domain == row.domain)), None)
        return LeadMatch(id=found.id, name=found.name, owner=people.get(found.assigned_to_id), marketing=found.lead_origin == "marketing") if found else None

    items = [InboundLead(
        id=r.id, received_at=r.received_at, source="website" if r.source == "import" and (r.raw or {}).get("website_capture") else r.source, sender=keys.get(r.key_id) if r.key_id else people.get(r.imported_by_id), channel=r.channel,
        channel_label=_card_label(r, options), form=r.form, email=r.email, first_name=r.first_name, last_name=r.last_name,
        company_name=r.company_name, domain=r.domain, title=r.title, phone=r.phone, country=r.country, linkedin_url=(r.raw or {}).get("linkedin_url"), attribution=Attribution(**r.attribution) if r.attribution else None, message=r.message, status=r.status, is_test=bool(r.is_test), reason=r.reason,
        account=account_of(r), prospect=prospect_of(r), decided_at=r.decided_at,
        decided_by=PersonRef(id=r.decided_by_id, name=people[r.decided_by_id]) if r.decided_by_id in people else None,
        side=r.side, motion=r.motion, also_partner=bool(r.also_partner), partner_fit=r.partner_fit, importance=r.importance, importance_reason=r.importance_reason, calculator=calculator.rows_for(r.raw, r.side), late=lead_side.is_late(r, events.get(r.id, []), now),
        side_set_by=PersonRef(id=r.side_set_by_id, name=people[r.side_set_by_id]) if r.side_set_by_id in people else None,
        assigned_to=PersonRef(id=r.assigned_to_id, name=people[r.assigned_to_id]) if r.assigned_to_id in people else None, closed_by=tabs.closed_by(r),
        **_tagged(derived.get(r.id), people),
    ) for r in rows]  # fmt: skip
    return Inbox(items=items, total=total, counts=counts, tab_counts=tab_counts, tag_counts=tag_counts)


def _tagged(found: tabs.Derived | None, people: dict[uuid.UUID, str]) -> dict:
    """The Assigned tab's tag, why, deal owner and the section an approval would move, for one lead (nothing for other tabs)."""
    if found is None:
        return {}
    return {"tag": found.tag, "tag_why": found.why, "activation_section": found.section, "ae": PersonRef(id=found.ae_id, name=people[found.ae_id]) if found.ae_id in people else None}


async def decide(session: AsyncSession, actor: Actor, lead_id: uuid.UUID, body: Decision) -> None:
    lead = await session.get(Lead, lead_id)
    if lead is None:
        raise NotFound("That lead isn't in the inbox.")
    before = lead.status
    lead.status, lead.reason = body.status, (body.reason or "").strip() or None
    lead.account_id, lead.prospect_id = body.account_id or lead.account_id, body.prospect_id or lead.prospect_id
    pending = body.status == "pending"
    lead.decided_by_id, lead.decided_at = (None, None) if pending else (actor.user_id, datetime.now(UTC))
    if body.status == "accepted" and body.assignee_id:
        lead.assigned_to_id, lead.routing_reason = body.assignee_id, body.routing_reason or "chosen"
        if body.territory:
            await routing.record_pick(session, body.assignee_id, body.territory)
    elif pending:
        lead.assigned_to_id = lead.routing_reason = None
    if body.status == "accepted" and lead.side == "partnership":
        await _accept_partner(session, lead, actor, datetime.now(UTC).replace(tzinfo=None))
    elif body.status == "accepted" and lead.account_id:
        await _fill_motion(session, lead, actor)
    if body.status == "accepted":  # first touch: campaign, asset and UTMs onto the account and prospect, never over one already there
        await first_touch.apply(session, lead, actor_id=actor.user_id)
    said = {"accepted": "Accepted by hand", "rejected": "Rejected", "duplicate": "Marked a duplicate", "pending": "Put back in the inbox"}[body.status]
    await activity.record(session, lead.id, {"accepted": "accepted_by_hand", "rejected": "rejected", "duplicate": "duplicate", "pending": "reopened"}[body.status],
                 f"{said}{': ' + lead.reason if lead.reason else ''}", actor_id=actor.user_id, detail={"from": before, "to": body.status})  # fmt: skip
    if body.nudge and body.status == "duplicate":
        from gtm.modules.intake import nudge

        try:
            async with session.begin_nested():
                done = await nudge.came_again(session, lead, actor.user_id, datetime.now(UTC).replace(tzinfo=None))
            await activity.record(session, lead.id, "duplicate", f"Told the team: {done['nudged']} nudge{'s' if done['nudged'] != 1 else ''} raised in My Day" + ("; noted on the prospect's timeline." if done["noted"] else "."), actor_id=actor.user_id, detail=done)
        except Exception as error:  # noqa: BLE001  a failed nudge never undoes the decision
            await activity.record(session, lead.id, "duplicate", f"The team could not be nudged: {str(error)[:200]}", actor_id=actor.user_id, detail={"nudged": 0})
    await session.commit()


async def _fill_motion(session: AsyncSession, lead: Lead, actor: Actor) -> None:
    """Annie accepts a marketing lead on the Sales side: its account, when it has no motion, gets the respective one (the lead's, the verdict's, else its numbers). Never over an existing motion; never blocks the decision."""
    company = await session.get(AccountRecord, lead.account_id)
    if company is None:
        return
    change, note = await account_motion.fill_if_empty(session, company, offered=lead.motion, by=actor.user_id, why="a marketing lead")
    text = f"Motion set to {account_motion.label(change.after)} on the account." if change is not None else note
    if text:
        activity.add(session, lead.id, "accepted_by_hand", text, actor_id=actor.user_id)


async def _accept_partner(session: AsyncSession, lead: Lead, actor: Actor, now: datetime) -> None:
    """A person accepts a partnership lead: the partner side only (company, Partnerships row, motion), never a Sales owner. A failure never blocks the decision."""
    sdr = lead.assigned_to_id
    if sdr is None:
        person = await lead_side.partner_sdr(session)
        sdr = person.id if person else None
        lead.assigned_to_id, lead.routing_reason = sdr, "partner_default" if sdr else None
    try:
        async with session.begin_nested():
            await lead_side.accept_partner(session, lead, sdr, actor.user_id, now)
    except Exception as error:  # noqa: BLE001
        activity.add(session, lead.id, "research_started", f"The partner account step failed and was skipped: {str(error)[:200]}", actor_id=actor.user_id)
