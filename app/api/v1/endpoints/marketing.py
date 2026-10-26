"""Marketing Inbound funnel.

Cohort funnel over accounts marketing added: MQLs added -> assigned -> demo
scheduled -> demo done -> closed won. "Added" is ``marketing_added_at`` (when
the account entered Marketing Inbound; falls back to created_at). The demo /
won steps use the same company stage milestones Sales Analytics uses, so a
marketing account's deal reaching Demo Scheduled counts the moment it does.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal, Optional

from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.orm import aliased

from app.core.dependencies import AdminUser, CurrentUser, DBSession
from app.models.company import Company
from app.models.company_stage_milestone import CompanyStageMilestone
from app.models.contact import Contact
from app.models.contact import ContactCreate, ContactRead
from app.models.deal import Deal
from app.models.sourcing_batch import SourcingBatch
from app.models.user import User
from app.repositories.contact import ContactRepository
from app.repositories.company import CompanyRepository
from app.services.marketing_origin import channel_label

router = APIRouter(prefix="/marketing", tags=["marketing"])

STEP_KEYS = ("added", "assigned", "demo_scheduled", "demo_done", "closed_won")
STEP_LABELS = {
    "added": "MQLs added",
    "assigned": "Assigned to SDR / AE",
    "demo_scheduled": "Demo scheduled",
    "demo_done": "Demo done",
    "closed_won": "Closed won",
}
MILESTONE_FOR_STEP = {
    "demo_scheduled": "demo_scheduled",
    "demo_done": "demo_done",
    "closed_won": "closed_won",
}


class FunnelStep(BaseModel):
    key: str
    label: str
    count: int
    # % of the previous step / of MQLs added. None for the first step.
    pct_of_previous: Optional[float] = None
    pct_of_added: Optional[float] = None


class ChannelRow(BaseModel):
    channel: str
    # Raw stored value, used to drill into the accounts behind a row.
    channel_key: str = ""
    added: int
    assigned: int
    demo_scheduled: int
    demo_done: int
    closed_won: int
    added_to_demo_pct: Optional[float] = None


class AgingRow(BaseModel):
    id: str
    name: str
    channel: Optional[str] = None
    added_at: str
    days_waiting: int
    sdr_name: Optional[str] = None
    ae_name: Optional[str] = None


class MarketingFunnelResponse(BaseModel):
    days: int
    steps: list[FunnelStep]
    prospects_added: int
    channels: list[ChannelRow]
    aging: list[AgingRow]


class FunnelAccountRow(BaseModel):
    id: str
    name: str
    channel: Optional[str] = None
    added_at: str
    sdr_name: Optional[str] = None
    ae_name: Optional[str] = None


def _added_at():
    return func.coalesce(Company.marketing_added_at, Company.created_at)


def _window(days: int):
    clauses = [Company.lead_origin == "marketing", Company.deleted_at.is_(None)]
    if days > 0:
        clauses.append(_added_at() >= datetime.utcnow() - timedelta(days=days))
    return clauses


def _reached_subq(milestone_key: str):
    return (
        select(CompanyStageMilestone.company_id)
        .where(CompanyStageMilestone.milestone_key == milestone_key)
        .scalar_subquery()
    )


def _step_clause(step: str):
    if step == "added":
        return None
    if step == "assigned":
        return or_(Company.sdr_id.is_not(None), Company.assigned_to_id.is_not(None))
    return Company.id.in_(_reached_subq(MILESTONE_FOR_STEP[step]))


def _pct(num: int, den: int) -> Optional[float]:
    return round(100.0 * num / den, 1) if den else None


@router.get("/funnel", response_model=MarketingFunnelResponse)
async def marketing_funnel(
    session: DBSession,
    _user: CurrentUser,
    days: int = Query(default=0, ge=0, le=3650, description="Only accounts added in the last N days; 0 = all time."),
):
    base = _window(days)

    counts: dict[str, int] = {}
    for step in STEP_KEYS:
        stmt = select(func.count(Company.id)).where(*base)
        clause = _step_clause(step)
        if clause is not None:
            stmt = stmt.where(clause)
        counts[step] = (await session.execute(stmt)).scalar_one()

    steps: list[FunnelStep] = []
    previous: Optional[int] = None
    for step in STEP_KEYS:
        count = counts[step]
        steps.append(
            FunnelStep(
                key=step,
                label=STEP_LABELS[step],
                count=count,
                pct_of_previous=_pct(count, previous) if previous is not None else None,
                pct_of_added=_pct(count, counts["added"]) if step != "added" else None,
            )
        )
        previous = count

    # Prospects marketing added in the same window.
    contact_added = func.coalesce(Contact.marketing_added_at, Contact.created_at)
    contact_stmt = select(func.count(Contact.id)).where(Contact.lead_origin == "marketing")
    if days > 0:
        contact_stmt = contact_stmt.where(contact_added >= datetime.utcnow() - timedelta(days=days))
    prospects_added = (await session.execute(contact_stmt)).scalar_one()

    # Breakdown by channel: group on the stored value, then label it (blank ->
    # "Unspecified"; "events:X" -> "Events — X").
    channel_expr = func.coalesce(func.nullif(func.trim(Company.marketing_channel), ""), "")
    channel_rows: dict[str, dict[str, int]] = {}
    for step in STEP_KEYS:
        stmt = select(channel_expr, func.count(Company.id)).where(*base).group_by(channel_expr)
        clause = _step_clause(step)
        if clause is not None:
            stmt = stmt.where(clause)
        for channel, count in (await session.execute(stmt)).all():
            channel_rows.setdefault(channel, {k: 0 for k in STEP_KEYS})[step] = count
    channels = sorted(
        (
            ChannelRow(
                channel=channel_label(channel),
                channel_key=channel,
                added=vals["added"],
                assigned=vals["assigned"],
                demo_scheduled=vals["demo_scheduled"],
                demo_done=vals["demo_done"],
                closed_won=vals["closed_won"],
                added_to_demo_pct=_pct(vals["demo_scheduled"], vals["added"]),
            )
            for channel, vals in channel_rows.items()
        ),
        key=lambda row: (-row.added, row.channel),
    )

    # Aging: marketing accounts with no demo yet, oldest first.
    aging_stmt = (
        CompanyRepository.visible_to(_user)
        .add_columns(_added_at().label("added_at"))
        .where(*base, Company.id.not_in(_reached_subq("demo_scheduled")))
        .order_by(_added_at().asc())
        .limit(50)
    )
    now = datetime.utcnow()
    aging = [
        AgingRow(
            id=str(company.id),
            name=company.name,
            channel=channel_label(company.marketing_channel) if company.marketing_channel else None,
            added_at=added.isoformat(),
            days_waiting=max((now - added).days, 0),
            sdr_name=company.sdr_name,
            ae_name=company.assigned_rep_name or company.assigned_rep,
        )
        for company, added in (await session.execute(aging_stmt)).all()
    ]

    return MarketingFunnelResponse(
        days=days, steps=steps, prospects_added=prospects_added, channels=channels, aging=aging
    )


@router.get("/funnel/accounts", response_model=list[FunnelAccountRow])
async def marketing_funnel_accounts(
    session: DBSession,
    _user: CurrentUser,
    step: Literal["added", "assigned", "demo_scheduled", "demo_done", "closed_won"] = Query(...),
    days: int = Query(default=0, ge=0, le=3650),
    channel: Optional[str] = Query(default=None, description="Raw stored channel (\"\" = unspecified); omit for all."),
):
    """The accounts behind one funnel step (drilldown)."""
    stmt = CompanyRepository.visible_to(_user).add_columns(_added_at().label("added_at")).where(*_window(days))
    clause = _step_clause(step)
    if clause is not None:
        stmt = stmt.where(clause)
    if channel is not None and channel != "__all__":
        if channel == "":
            stmt = stmt.where(func.coalesce(func.nullif(func.trim(Company.marketing_channel), ""), "") == "")
        else:
            stmt = stmt.where(Company.marketing_channel == channel)
    stmt = stmt.order_by(_added_at().desc()).limit(500)
    return [
        FunnelAccountRow(
            id=str(company.id),
            name=company.name,
            channel=channel_label(company.marketing_channel) if company.marketing_channel else None,
            added_at=added.isoformat(),
            sdr_name=company.sdr_name,
            ae_name=company.assigned_rep_name or company.assigned_rep,
        )
        for company, added in (await session.execute(stmt)).all()
    ]


# ── Move existing event-tagged records into Marketing Inbound ─────────────────
#
# An admin picks which event tags count as marketing; accounts carrying one of
# them (with all their prospects) and individually tagged prospects get the
# marketing mark and leave Prospecting / Account Sourcing. The move stamps
# marketing_moved_at so it can be undone.


class EventMoveOption(BaseModel):
    event: str
    accounts: int
    prospects: int


class EventMoveOptions(BaseModel):
    events: list[EventMoveOption]
    moved_accounts: int
    moved_prospects: int


class EventMovePayload(BaseModel):
    events: list[str]
    dry_run: bool = True


class EventMoveResult(BaseModel):
    dry_run: bool
    accounts: int
    prospects: int
    accounts_with_deals: int


class EventMoveUndoResult(BaseModel):
    accounts: int
    prospects: int


@router.get("/event-move/options", response_model=EventMoveOptions)
async def event_move_options(session: DBSession, _admin: AdminUser):
    rows = (
        await session.execute(
            text(
                """
                SELECT e AS event,
                       (SELECT count(DISTINCT c.id) FROM companies c
                         WHERE c.deleted_at IS NULL AND c.lead_origin IS NULL AND e = ANY(c.events)) AS accounts,
                       (SELECT count(DISTINCT k.id) FROM contacts k
                         WHERE k.lead_origin IS NULL AND e = ANY(k.events)) AS prospects
                FROM (
                    SELECT DISTINCT unnest(events) AS e FROM companies WHERE deleted_at IS NULL
                    UNION
                    SELECT DISTINCT unnest(events) AS e FROM contacts
                ) names
                ORDER BY 2 DESC, 1
                """
            )
        )
    ).all()
    moved_accounts = (
        await session.execute(select(func.count(Company.id)).where(Company.marketing_moved_at.is_not(None)))
    ).scalar_one()
    moved_prospects = (
        await session.execute(select(func.count(Contact.id)).where(Contact.marketing_moved_at.is_not(None)))
    ).scalar_one()
    return EventMoveOptions(
        events=[EventMoveOption(event=r.event, accounts=r.accounts, prospects=r.prospects) for r in rows if r.event],
        moved_accounts=moved_accounts,
        moved_prospects=moved_prospects,
    )


async def _event_move_ids(session, admin, events: list[str]):
    names = [e for e in (events or []) if (e or "").strip()]
    if not names:
        return [], [], 0
    company_ids = [
        row[0]
        for row in (
            await session.execute(
                CompanyRepository.visible_to(admin, include_disabled=True)
                .with_only_columns(Company.id)
                .where(Company.lead_origin.is_(None), Company.events.overlap(names))
            )
        ).all()
    ]
    contact_stmt = (await ContactRepository.visible_to(session, admin)).with_only_columns(Contact.id).where(
        Contact.lead_origin.is_(None)
    )
    tagged = Contact.events.overlap(names)
    contact_stmt = contact_stmt.where(or_(tagged, Contact.company_id.in_(company_ids)) if company_ids else tagged)
    contact_ids = [row[0] for row in (await session.execute(contact_stmt)).all()]
    with_deals = 0
    if company_ids:
        with_deals = (
            await session.execute(
                select(func.count(func.distinct(Deal.company_id))).where(
                    Deal.company_id.in_(company_ids), Deal.deleted_at.is_(None)
                )
            )
        ).scalar_one()
    return company_ids, contact_ids, with_deals


@router.post("/event-move", response_model=EventMoveResult)
async def event_move(payload: EventMovePayload, session: DBSession, admin: AdminUser):
    company_ids, contact_ids, with_deals = await _event_move_ids(session, admin, payload.events)
    if not payload.dry_run and (company_ids or contact_ids):
        now = datetime.utcnow()
        if company_ids:
            await session.execute(
                update(Company)
                .where(Company.id.in_(company_ids))
                .values(
                    lead_origin="marketing",
                    marketing_channel=func.coalesce(Company.marketing_channel, "Events"),
                    marketing_added_at=Company.created_at,
                    marketing_moved_at=now,
                )
            )
        if contact_ids:
            await session.execute(
                update(Contact)
                .where(Contact.id.in_(contact_ids))
                .values(
                    lead_origin="marketing",
                    marketing_channel=func.coalesce(Contact.marketing_channel, "Events"),
                    marketing_added_at=Contact.created_at,
                    marketing_moved_at=now,
                )
            )
        await session.commit()
    return EventMoveResult(
        dry_run=payload.dry_run,
        accounts=len(company_ids),
        prospects=len(contact_ids),
        accounts_with_deals=with_deals,
    )


@router.post("/event-move/undo", response_model=EventMoveUndoResult)
async def event_move_undo(session: DBSession, _admin: AdminUser):
    """Put every record moved by "Import from event tags" back where it was."""
    reset = dict(lead_origin=None, marketing_channel=None, marketing_added_at=None, marketing_moved_at=None)
    companies = await session.execute(
        update(Company).where(Company.marketing_moved_at.is_not(None)).values(**reset)
    )
    contacts = await session.execute(
        update(Contact).where(Contact.marketing_moved_at.is_not(None)).values(**reset)
    )
    await session.commit()
    return EventMoveUndoResult(accounts=companies.rowcount or 0, prospects=contacts.rowcount or 0)


# ── Overall performance — marketing deals only ────────────────────────────────
#
# Same logic as the Sales Analytics "Overall Performance" tiles (a deal counts
# the first time it reaches a stage inside the window, live "deal"-pipeline
# rows only) — restricted to deals that went through marketing: flagged as a
# marketing lead (MQL / event) or sitting on a Marketing Inbound account.

OVERALL_KEYS = (
    ("demo_scheduled", "Demo Scheduled"),
    ("demo_done", "Demo Done"),
    ("qualified_lead", "Qualified"),
    ("poc_agreed", "POC Agreed"),
    ("poc_wip", "POC WIP"),
    ("poc_done", "POC Done"),
    ("commercial_negotiation", "Commercial Negotiation"),
    ("workshop_msa", "Workshop / MSA"),
    ("closed_won", "Closed Won"),
)


class OverallTile(BaseModel):
    key: str
    label: str
    count: int


class MarketingOverall(BaseModel):
    days: int
    tiles: list[OverallTile]
    won_value: float


class OverallDealRow(BaseModel):
    deal_id: str
    deal_name: str
    account: Optional[str] = None
    ae_name: Optional[str] = None
    sdr_name: Optional[str] = None
    reached_on: str
    meeting_date: Optional[str] = None
    meeting_booked_with: Optional[str] = None
    value: Optional[float] = None
    events: list[str] = []


def _overall_stmt(days: int, keys: list[str]):
    ae = aliased(User)
    stmt = (
        select(
            CompanyStageMilestone.milestone_key,
            CompanyStageMilestone.first_reached_at,
            Deal.id.label("deal_id"),
            Deal.name.label("deal_name"),
            Deal.value.label("deal_value"),
            Deal.close_date_est.label("close_date_est"),
            Deal.meeting_booked_with.label("meeting_booked_with"),
            Company.name.label("company_name"),
            Company.events.label("company_events"),
            Company.sdr_name.label("sdr_name"),
            ae.name.label("ae_name"),
        )
        .select_from(CompanyStageMilestone)
        .join(Deal, CompanyStageMilestone.deal_id == Deal.id)
        .outerjoin(Company, Deal.company_id == Company.id)
        .outerjoin(ae, Deal.assigned_to_id == ae.id)
        .where(
            CompanyStageMilestone.milestone_key.in_(keys),
            Deal.pipeline_type == "deal",
            Deal.deleted_at.is_(None),
            or_(Deal.is_marketing_lead.is_(True), Company.lead_origin == "marketing"),
        )
    )
    if days > 0:
        stmt = stmt.where(CompanyStageMilestone.first_reached_at >= datetime.utcnow() - timedelta(days=days))
    return stmt


@router.get("/overall", response_model=MarketingOverall)
async def marketing_overall(
    session: DBSession,
    _user: CurrentUser,
    days: int = Query(default=30, ge=0, le=3650, description="Milestones first reached in the last N days; 0 = all time."),
):
    rows = (await session.execute(_overall_stmt(days, [k for k, _ in OVERALL_KEYS]))).all()
    # MQLs added: accounts marketing added inside the range (same rule as the
    # cohort funnel used: added date = marketing_added_at, else created_at).
    mqls_added = (await session.execute(select(func.count(Company.id)).where(*_window(days)))).scalar_one()
    counts = {k: 0 for k, _ in OVERALL_KEYS}
    won_value = 0.0
    for row in rows:
        counts[row.milestone_key] = counts.get(row.milestone_key, 0) + 1
        if row.milestone_key == "closed_won" and row.deal_value:
            won_value += float(row.deal_value)
    return MarketingOverall(
        days=days,
        tiles=[OverallTile(key="mql_added", label="MQLs Added", count=mqls_added)]
        + [OverallTile(key=k, label=label, count=counts[k]) for k, label in OVERALL_KEYS],
        won_value=round(won_value, 2),
    )


@router.get("/overall/deals", response_model=list[OverallDealRow])
async def marketing_overall_deals(
    session: DBSession,
    _user: CurrentUser,
    milestone: str = Query(...),
    days: int = Query(default=30, ge=0, le=3650),
):
    """The marketing deals behind one Overall Performance tile."""
    if milestone not in {k for k, _ in OVERALL_KEYS}:
        return []
    rows = (await session.execute(_overall_stmt(days, [milestone]).order_by(CompanyStageMilestone.first_reached_at.desc()))).all()
    return [
        OverallDealRow(
            deal_id=str(r.deal_id),
            deal_name=r.deal_name or "",
            account=r.company_name,
            ae_name=r.ae_name,
            sdr_name=r.sdr_name,
            reached_on=r.first_reached_at.strftime("%Y-%m-%d"),
            meeting_date=r.close_date_est.strftime("%Y-%m-%d") if r.close_date_est else None,
            meeting_booked_with=r.meeting_booked_with,
            value=float(r.deal_value) if r.deal_value else None,
            events=list(r.company_events or []),
        )
        for r in rows
    ]


# ── Add a prospect together with a brand-new account ──────────────────────────


class ProspectWithAccountPayload(BaseModel):
    account_name: str
    website: str
    marketing_channel: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    title: Optional[str] = None
    linkedin_url: Optional[str] = None
    additional_phones: Optional[Any] = None
    additional_notes: Optional[str] = None


@router.post("/prospects/with-account", response_model=ContactRead, status_code=201)
async def add_prospect_with_new_account(
    payload: ProspectWithAccountPayload,
    background_tasks: BackgroundTasks,
    session: DBSession,
    admin: AdminUser,
):
    """Marketing Inbound: the prospect's account isn't in the CRM yet.

    Creates the account as a Marketing Inbound account (website required),
    starts its enrichment exactly like a manually added account, then adds the
    prospect to it. A regular CRM account with the same name/domain is never
    taken over (the manual-account path answers 409 for that).
    """
    from app.api.v1.endpoints.account_sourcing import ManualCompanyCreate, create_manual_company
    from app.api.v1.endpoints.contacts import create_contact

    name = " ".join((payload.account_name or "").split())
    website = (payload.website or "").strip()
    host = website.lower().replace("https://", "").replace("http://", "").removeprefix("www.").split("/")[0]
    if not name:
        raise HTTPException(status_code=422, detail="Account name is required.")
    if not host or "." not in host:
        raise HTTPException(status_code=422, detail="A valid website is required (for example acme.com).")
    if not (payload.first_name or "").strip() or not (payload.last_name or "").strip():
        raise HTTPException(status_code=422, detail="First name and last name are required.")
    if not (payload.marketing_channel or "").strip():
        raise HTTPException(status_code=422, detail="Channel is required.")
    email = (payload.email or "").strip()
    if email:
        clash = (await session.execute(ContactRepository.email_uniqueness_conflict(email))).scalar_one_or_none()
        if clash:
            # Checked up front so a duplicate prospect doesn't leave a new account behind.
            raise HTTPException(status_code=409, detail="A contact with this email already exists.")

    account_existed = await CompanyRepository(session).get_by_domain(host) is not None
    batch_read = await create_manual_company(
        ManualCompanyCreate(name=name, domain=host, marketing_channel=payload.marketing_channel),
        admin,
        background_tasks,
        origin="marketing",
        skip_notify=True,
        session=session,
    )
    batch = await session.get(SourcingBatch, UUID(str(batch_read.id)))
    company_id = (batch.meta or {}).get("company_id") if batch else None
    if not company_id:
        raise HTTPException(status_code=500, detail="The account was created but could not be linked to the prospect.")

    created = await create_contact(
        ContactCreate(
            first_name=payload.first_name or "",
            last_name=payload.last_name or "",
            email=email or None,
            phone=payload.phone,
            title=payload.title,
            linkedin_url=payload.linkedin_url,
            additional_phones=payload.additional_phones,
            company_id=UUID(str(company_id)),
            marketing_channel=payload.marketing_channel,
            additional_notes=payload.additional_notes,
        ),
        session,
        admin,
        background_tasks,
        origin="marketing",
        skip_notify=True,
    )
    # One combined alert for the account + prospect, instead of two emails.
    from app.services.marketing_notify import notify_marketing_leads_added

    background_tasks.add_task(
        notify_marketing_leads_added,
        added_by=admin.name or admin.email,
        source="Add Prospect form (new account)",
        accounts=[] if account_existed else [{"name": name, "website": host, "channel": payload.marketing_channel}],
        prospects=[{
            "name": f"{payload.first_name or ''} {payload.last_name or ''}".strip(),
            "title": payload.title,
            "email": email or None,
            "account": name,
            "channel": payload.marketing_channel,
        }],
    )
    return created
