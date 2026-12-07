"""Inbound leads: the endpoint senders post to, the lead inbox, list imports, and the senders' keys.

Posting a lead needs an integration key, not a person's sign-in. Working the inbox (deciding what
happens to a lead, importing a list) is for the approvers named in Settings → Lead routing and
anyone given "Approve inbound leads" (admins always have it); the inbox says which you are.
Routing settings are for admins and whoever can manage the team (the sales head); keys are for admins.
"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy import select

from gtm.modules.intake import activity, automation, by_page, data_health, keys, linkedin_csv, location, qualify_leads, routing, service, side as lead_side, tabs, website
from gtm.modules.intake import review as lead_review
from gtm.modules.intake.models import IntegrationKeyRecord
from gtm.modules.lead_scoring.access import MarketingReader
from gtm.modules.intake import tabs_activate
from gtm.modules.intake.review_schemas import NudgeList, ReviewSnapshot
from gtm.modules.intake.schemas import (
    ActivateResult, AddLeadResult, AutomationChange, AutomationView, Decision, ImportRequest, Inbox, IntakeResult, KeyCreate, KeyCreated, KeyRead, LeadBatch, LeadEvent, LeadIn, RoutingSettings, SideChange, RoutingSuggestion, RoutingView, SequenceRule, SequenceRules, WebsiteForms, WebsiteSecret, WebsiteSetup,
)  # fmt: skip
from gtm.platform import access_log
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.picklists import PicklistOption
from gtm.platform.workspace import acts_in_sales, reads_sales_view

router = APIRouter(prefix="/intake", tags=["intake"])


async def _triage(session: DbSession, actor: Actor) -> None:
    if not await routing.is_approver(session, actor):
        raise Forbidden("Only the lead approvers in Settings → Lead routing, and anyone with Approve inbound leads, work the lead inbox.")


def _admin_only(actor: Actor, verb: str) -> None:
    if not actor.is_admin:
        raise Forbidden(f"Only admins {verb} lead automation.")


def _admin(actor: Actor) -> None:
    if not actor.is_admin:
        raise Forbidden("Only admins manage integration keys.")


@router.post("/leads", response_model=IntakeResult, status_code=202)
async def receive_leads(body: LeadBatch | LeadIn, session: DbSession, key: keys.Sender) -> IntakeResult:
    """For senders, with an integration key in X-Beacon-Key: one lead, or {"leads": [...]} with up to 100.

    Leads wait in the lead inbox until marketing accepts them; nothing is added to the CRM before that.
    A retry with the same external_id is counted once, and leads from the workspace's own domains are kept aside as tests.
    """
    if isinstance(body, LeadIn) and "leads" in (body.model_extra or {}):
        raise Unprocessable("Send at most 100 leads at a time.")
    return await service.receive(session, body.leads if isinstance(body, LeadBatch) else [body], key=key)


@router.get("/leads", response_model=Inbox, dependencies=[Depends(reads_sales_view)])
async def get_lead_inbox(
    session: DbSession,
    actor: CurrentActor,
    status: Literal["pending", "marketing_lead", "converted", "not_a_fit", "accepted", "rejected", "duplicate", "test", "all"] = "pending",
    q: Annotated[str | None, Query(max_length=200)] = None,
    company: Annotated[str | None, Query(max_length=200, description="Part of the company name or domain.")] = None,
    designation: Annotated[str | None, Query(max_length=200, description="Part of the lead's title.")] = None,
    date_from: Annotated[date | None, Query(description="Arrived on or after this day.")] = None,
    date_to: Annotated[date | None, Query(description="Arrived on or before this day.")] = None,
    side: Annotated[Literal["sales", "partnership", "unclear"] | None, Query(description="sales also includes leads never asked about a side; partnership is the Partnerships inbox; unclear waits for Which side?")] = None,
    importance: Annotated[str | None, Query(max_length=16, description="Only leads with this importance (A, B or C), or none for leads without one.")] = None,
    sort: Annotated[Literal["newest", "importance"] | None, Query(description="importance puts A first, then B, C and the rest, newest first within each.")] = None,
    tab: Annotated[Literal["new", "assigned", "closed", "duplicates"] | None, Query(description="The inbox tab, derived from the stored statuses: new = pending, assigned = marketing_lead + accepted + converted, closed = not_a_fit + rejected, duplicates. Takes the place of status.")] = None,
    tests: Annotated[Literal["hide", "include", "only"], Query(description="With tab: hide test leads (default), include them, or show only them.")] = "hide",
    tag: Annotated[Literal["pending", "active"] | None, Query(description="With tab=assigned: only leads tagged Pending account activation (pending) or Active account / deal (active).")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Inbox:
    """The lead inbox, newest first (or most important first), with the account and prospect each lead matches, and whether you can work it."""
    page = await service.inbox(session, status, q, limit, offset, company=company, designation=designation, date_from=date_from, date_to=date_to, side=side, importance=importance, sort=sort, tab=tab, tests=tests, tag=tag)
    page.can_approve = not actor.impersonated_by and await routing.is_approver(session, actor)
    allowed = tabs.allowed_sections(actor) if not actor.impersonated_by else set()
    for item in page.items:  # who may approve a pending account from here: the Account Research review capability of its section
        item.can_activate = item.tag == "pending" and item.activation_section in allowed
    await lead_review.attach(session, page.items, approver=bool(page.can_approve))
    return page


@router.get("/leads/by-page", response_model=by_page.LeadsByPage, dependencies=[Depends(reads_sales_view)])
async def leads_by_page(session: DbSession, actor: CurrentActor) -> by_page.LeadsByPage:
    """Leads per landing page and per asset (Marketing side)."""
    await _triage(session, actor)
    return await by_page.count(session)


@router.get("/leads/data-health", response_model=data_health.DataHealth)
async def leads_data_health(session: DbSession, actor: MarketingReader) -> data_health.DataHealth:
    """Of the last week's leads, how many carry the click ID and UTMs their channel should send (everyone in the Marketing workspace reads; the fixes are made at the source)."""
    return await data_health.report(session)


@router.get("/leads/{lead_id}/review", response_model=ReviewSnapshot, dependencies=[Depends(reads_sales_view)])
async def get_lead_review(lead_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ReviewSnapshot:
    """What a lead that matches an existing account or person needs before someone decides: the account's status, its deals, whether the person is in a campaign, who the AE and SDR are, and what this lead says."""
    await _triage(session, actor)
    return await lead_review.snapshot(session, lead_id)


@router.get("/nudges", response_model=NudgeList)
async def my_nudges(session: DbSession, actor: CurrentActor) -> NudgeList:
    """The signed-in person's open "a marketing lead came in for someone you work" nudges: the top alerts on Review & send. They close by themselves once you act on the prospect."""
    from gtm.modules.intake import nudge

    return NudgeList(nudges=await nudge.open_for(session, actor.user_id))


@router.get("/leads/{lead_id}/history", response_model=list[LeadEvent], dependencies=[Depends(reads_sales_view)])
async def get_lead_history(lead_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> list[LeadEvent]:
    """What happened to a lead, oldest first: when it arrived, what qualified it, who it went to and how, and every decision."""
    if await session.get(service.Lead, lead_id) is None:
        raise NotFound("That lead isn't in the inbox.")
    return await activity.history(session, lead_id)


async def _automation_view(session: DbSession) -> AutomationView:
    from gtm.modules.sourcing.models import StudioJobSlotRecord
    from gtm.platform.types import utc_now_naive

    row = await automation.load(session)
    ready = {key: (slot := await session.get(StudioJobSlotRecord, key)) is not None and slot.ready for key in (qualify_leads.SLOT, location.SLOT)}
    return AutomationView(**automation.view(row), exa_today=await location.exa_today(session, utc_now_naive()), qualify_slot_ready=ready[qualify_leads.SLOT], location_slot_ready=ready[location.SLOT])


@router.get("/automation", response_model=AutomationView)
async def get_lead_automation(session: DbSession, actor: CurrentActor) -> AutomationView:
    """The lead automation switches (all off until an admin turns them on) and whether their agents are set up."""
    _admin_only(actor, "see")
    return await _automation_view(session)


@router.put("/automation", response_model=AutomationView, dependencies=[Depends(acts_in_sales)])
async def save_lead_automation(body: AutomationChange, session: DbSession, actor: CurrentActor) -> AutomationView:
    """Turn lead automation on or off, and set the Exa cap. Turning qualification on never touches leads that arrived before that moment."""
    _admin_only(actor, "change")
    await automation.save(session, actor, body)
    return await _automation_view(session)


def _rules_view(rows: list) -> SequenceRules:
    return SequenceRules(rules=[SequenceRule.model_validate({**{f: getattr(r, f) for f in SequenceRule.model_fields}}) for r in rows])


@router.get("/automation/sequence-rules", response_model=SequenceRules, dependencies=[Depends(reads_sales_view)])
async def get_sequence_rules(session: DbSession, actor: CurrentActor) -> SequenceRules:
    """Which sequence an assigned marketing lead joins: the first active rule, in this order, that matches. A blank field matches anything."""
    _admin_only(actor, "see")
    return _rules_view(await automation.sequence_rules(session))


@router.put("/automation/sequence-rules", response_model=SequenceRules, dependencies=[Depends(acts_in_sales)])
async def save_sequence_rules(body: SequenceRules, session: DbSession, actor: CurrentActor) -> SequenceRules:
    """Replace the rule list (order matters). Targets must be Review and send sequences; nothing is enrolled until the switch is on and the sequence is published."""
    _admin_only(actor, "change")
    return _rules_view(await automation.save_sequence_rules(session, actor, body))


@router.post("/leads/{lead_id}/overturn", status_code=200, dependencies=[Depends(acts_in_sales)])
async def overturn_not_a_fit(lead_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> dict[str, str]:
    """Overturn a Not a fit: the lead follows the fit path in full (territory, SDR), and its history says who did it."""
    from gtm.platform.types import utc_now_naive

    await _triage(session, actor)
    return {"result": await automation.overturn(session, actor, lead_id, utc_now_naive())}


@router.post("/leads/{lead_id}/activate", response_model=ActivateResult, dependencies=[Depends(acts_in_sales)])
async def activate_lead_account(lead_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ActivateResult:
    """Approve the account of a lead tagged Pending account activation: the Account Research approval (to the Account Backlog, where prospecting is queued), not a second flow."""
    from gtm.platform.types import utc_now_naive

    if actor.impersonated_by:
        raise Forbidden("Approving an account isn't done while viewing as someone.")
    return await tabs_activate.activate(session, actor, lead_id, utc_now_naive())


@router.post("/leads/{lead_id}/side", status_code=204, dependencies=[Depends(acts_in_sales)])
async def set_lead_side(lead_id: uuid.UUID, body: SideChange, session: DbSession, actor: CurrentActor) -> Response:
    """Which side a lead is on (Sales or Partnership, with its motion), until it is accepted. Every move is in its history."""
    await _triage(session, actor)
    await lead_side.set_by_person(session, actor, lead_id, body.side, body.motion)
    return Response(status_code=204)


@router.post("/leads/{lead_id}/decision", status_code=204, dependencies=[Depends(acts_in_sales)])
async def decide_inbound_lead(lead_id: uuid.UUID, body: Decision, session: DbSession, actor: CurrentActor) -> Response:
    """Record what happened to a lead: accepted (with the prospect it became), rejected with a reason, a duplicate, or back to pending."""
    await _triage(session, actor)
    await service.decide(session, actor, lead_id, body)
    return Response(status_code=204)


@router.post("/import", response_model=IntakeResult, dependencies=[Depends(acts_in_sales)])
async def import_leads(body: ImportRequest, session: DbSession, actor: CurrentActor) -> IntakeResult:
    """An event or webinar list, mapped to lead fields in the browser, into the inbox (up to 2,000 rows)."""
    await _triage(session, actor)
    return await service.import_rows(session, actor, body)


@router.post("/linkedin-form/upload", response_model=linkedin_csv.LinkedinCsvResult, dependencies=[Depends(acts_in_sales)])
async def upload_linkedin_form_csv(session: DbSession, actor: CurrentActor, form: str = Query(min_length=1, max_length=200, description="The form's name in Campaign Manager."),
                                   file: UploadFile = File(...), dry_run: bool = False) -> linkedin_csv.LinkedinCsvResult:  # fmt: skip
    """A LinkedIn lead form's CSV, downloaded from Campaign Manager, into the inbox: each row a lead under this form (also its campaign), once. Dry run first: nothing is written."""
    await _triage(session, actor)
    content = await file.read(linkedin_csv.MAX_BYTES + 1)
    if len(content) > linkedin_csv.MAX_BYTES:
        raise Unprocessable("That file is too large (2 MB at most).")
    try:
        result = await linkedin_csv.upload(session, actor, content, form, dry_run=dry_run)
    except ValueError as exc:
        raise Unprocessable(str(exc)) from exc
    await session.rollback() if dry_run else await session.commit()
    return result


@router.post("/leads/add", response_model=AddLeadResult, dependencies=[Depends(acts_in_sales)])
async def add_lead(body: LeadIn, session: DbSession, actor: CurrentActor) -> AddLeadResult:
    """One lead typed in by hand (source "Added by hand"). The same email, or LinkedIn profile, already in the inbox is returned instead of added again."""
    await _triage(session, actor)
    return await service.add_one(session, actor, body)


@router.get("/leads/{lead_id}/routing", response_model=RoutingSuggestion, dependencies=[Depends(reads_sales_view)])
async def get_lead_routing(lead_id: uuid.UUID, session: DbSession, actor: CurrentActor,
                           country: Annotated[str | None, Query(max_length=80, description="Where a new company is based.")] = None) -> RoutingSuggestion:  # fmt: skip
    """Who should get this lead and why: whoever already works its account, else the next rep in the rotation for where the account is based."""
    await _triage(session, actor)
    return await routing.suggest(session, lead_id, country)


@router.get("/routing", response_model=RoutingView, dependencies=[Depends(reads_sales_view)])
async def get_lead_routing_settings(session: DbSession, _actor: CurrentActor) -> RoutingView:
    """Who approves leads, the rotation and each rep's coverage and hours, and the pickup rule."""
    return await routing.view(session)


@router.put("/routing", response_model=RoutingView, dependencies=[Depends(acts_in_sales)])
async def save_lead_routing_settings(body: RoutingSettings, session: DbSession, actor: CurrentActor) -> RoutingView:
    """Save lead routing: admins and whoever can manage the team (the sales head)."""
    if not actor.can("manage_routing"):
        raise Forbidden("Lead routing is for admins and whoever can manage the team.")
    return await routing.save(session, actor, body)


@router.get("/sources", response_model=list[PicklistOption], dependencies=[Depends(reads_sales_view)])
async def get_lead_sources(session: DbSession, _actor: CurrentActor) -> list[PicklistOption]:
    """The marketing sources leads can be filed under."""
    return await service.sources(session)


@router.get("/keys", response_model=list[KeyRead])
async def list_integration_keys(session: DbSession, actor: CurrentActor) -> list[KeyRead]:
    _admin(actor)
    rows = (await session.scalars(select(IntegrationKeyRecord).order_by(IntegrationKeyRecord.revoked_at.is_not(None), IntegrationKeyRecord.created_at.desc()))).all()
    people = await service.names(session, {row.created_by_id for row in rows})
    options = await service.sources(session)
    return [KeyRead(**keys.view(row, people, options)) for row in rows]


@router.post("/keys", response_model=KeyCreated, status_code=201)
async def create_integration_key(body: KeyCreate, session: DbSession, actor: CurrentActor) -> KeyCreated:
    """A new key for a sender. The key is in this response only; keep it in the sender's settings."""
    _admin(actor)
    options = await service.sources(session)
    channel = service.serialize_channel(body.channel, options)
    if channel is None:
        raise Unprocessable("Pick one of the marketing channels (and its option, when it has some), or Other or Events with a name.")
    raw, prefix, digest = keys.new_key()
    key = IntegrationKeyRecord(id=uuid.uuid4(), name=" ".join(body.name.split()), channel=channel, prefix=prefix, key_hash=digest, created_by_id=actor.user_id,
                               created_at=datetime.now(UTC))  # fmt: skip
    session.add(key)
    await access_log.record(session, actor_id=actor.user_id, action="integration_key", summary=f"Created the integration key {key.name} ({prefix}…)",
                            target_type="integration_key", target_id=key.id)  # fmt: skip
    await session.commit()
    return KeyCreated(**keys.view(key, {actor.user_id: actor.name}, options), key=raw)


@router.delete("/keys/{key_id}", status_code=204)
async def revoke_integration_key(key_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    """Stop a key working at once. Its leads stay in the inbox."""
    _admin(actor)
    key = await session.get(IntegrationKeyRecord, key_id)
    if key is None:
        raise NotFound("That key doesn't exist.")
    key.revoked_at = key.revoked_at or datetime.now(UTC)
    await access_log.record(session, actor_id=actor.user_id, action="integration_key", summary=f"Revoked the integration key {key.name} ({key.prefix}…)",
                            target_type="integration_key", target_id=key.id)  # fmt: skip
    await session.commit()
    return Response(status_code=204)


# ---- website forms (Framer webhook) ------------------------------------------------------------------------------------------------------------


def _first(request: Request, names: tuple[str, ...]) -> str | None:
    return next((request.headers[n] for n in names if request.headers.get(n)), None)


@router.post("/webhooks/framer/{form_key}", status_code=202, include_in_schema=False)
async def framer_webhook(form_key: str, request: Request, session: DbSession) -> dict[str, str]:
    """A Framer form submission. No sign-in: the signature is the proof. Off (404) until the switch is on; a bad signature is a 401 and stores nothing;
    anything else is kept first (website_captures) and answered 202 even when the lead could not be made, so Framer never retries a lead we already hold."""
    now = datetime.now(UTC)
    cfg = await automation.load(session)
    if not cfg.website_webhook_on or not website.FORM_KEY.match(form_key):
        raise HTTPException(status_code=404, detail="Not found")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > website.MAX_BODY:
        raise HTTPException(status_code=413, detail="Too large")
    body = await request.body()
    if len(body) > website.MAX_BODY:
        raise HTTPException(status_code=413, detail="Too large")
    submission = _first(request, website.SUBMISSION_HEADERS)
    if not website.signature_ok(await website.secrets_in_force(session, now), body, submission, _first(request, website.SIGNATURE_HEADERS)) or not website.fresh(_first(request, website.TIMESTAMP_HEADERS), now):
        raise HTTPException(status_code=401, detail="Bad signature")  # nothing is stored for a request that can't prove who it is
    ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "unknown"))[:64]
    if website.over_rate(ip, form_key):
        raise HTTPException(status_code=429, detail="Slow down", headers={"Retry-After": "60"})
    row = await website.capture(session, form_key, body, submission, ip)
    capture_id = row.id
    hook = await session.get(website.WebsiteWebhookRecord, 1)
    if hook is not None:
        hook.last_delivery_at = now
    try:
        outcome = await website.process(session, row, cfg, now, page=_first(request, ("referer", "origin")))
        await session.commit()
    except Exception as error:  # noqa: BLE001 - the capture was committed first; say what went wrong on it
        await session.rollback()
        kept = await session.get(website.WebsiteCaptureRecord, capture_id)
        if kept is not None:
            kept.outcome, kept.error = "error", f"commit failed: {type(error).__name__}: {str(error)[:300]}"
            await session.commit()
        return {"outcome": "error"}
    if outcome == "lead" and row.lead_id is not None:
        try:
            lead = await session.get(website.Lead, row.lead_id)
            if lead is not None:
                await website.arrival_alert(session, lead, cfg, now)
            await session.commit()
        except Exception:  # noqa: BLE001 - an alert problem never touches the lead
            await session.rollback()
    return {"outcome": outcome}


@router.get("/website", response_model=WebsiteSetup)
async def get_website_setup(session: DbSession, actor: CurrentActor) -> WebsiteSetup:
    _admin_only(actor, "see")
    return await website.setup_view(session)


@router.put("/website/forms", response_model=WebsiteSetup)
async def put_website_forms(body: WebsiteForms, session: DbSession, actor: CurrentActor) -> WebsiteSetup:
    _admin_only(actor, "change")
    await website.save_forms(session, body)
    await access_log.record(session, actor_id=actor.user_id, action="website_forms", summary=f"Saved the website forms table ({len(body.forms)} forms)", target_type="website_forms", target_id=None)
    await session.commit()
    return await website.setup_view(session)


@router.put("/website/secret", response_model=WebsiteSetup)
async def put_website_secret(body: WebsiteSecret, session: DbSession, actor: CurrentActor) -> WebsiteSetup:
    _admin_only(actor, "change")
    await website.set_secret(session, body.secret.strip(), actor.user_id, datetime.now(UTC))
    await access_log.record(session, actor_id=actor.user_id, action="website_secret", summary="Set the website form signing secret", target_type="website_webhook", target_id=None)
    await session.commit()
    return await website.setup_view(session)
