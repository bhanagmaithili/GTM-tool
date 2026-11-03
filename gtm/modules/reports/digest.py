"""The weekly CRM digest, rebuilt: what changed in the pipeline and the book of accounts last week.

- Stage moves: each live deal whose stage moved, net over the week (its first stage to its last).
  A deal being created isn't a move, a deal that went A → B → A didn't move, and deals in the
  prospect pipeline or deleted ones are left out. Won and lost deals are picked out.
- Accounts flagged DND, Not a Fit or Reach Out Later, once each, at their last change in the week,
  and only while still flagged that way; deleted and merged accounts are left out.
- Prospects marked DND, from the audit trail of prospect statuses. The classic digest read call
  dispositions for a "dnd" value no disposition has, so that section was always empty.
- Imports that added accounts, told apart: account uploads, prospect CSVs, marketing and Prospecting.
- The week runs Monday to Sunday in the digest's send time zone, as the classic digest's does.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import BigInteger, Float, String, Text, column, func, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import DateTime, Integer

from gtm.modules.analytics.vocabulary import WON, load_stages
from gtm.modules.reports.activity_report import bounds
from gtm.modules.reports.periods import Period
from gtm.modules.reports.pod_report import url
from gtm.modules.reports.schemas import DigestAccount, DigestImport, DigestMove, DigestProspect, DigestReport, ReportLink, ReportPeriod
from gtm.platform import picklists
from gtm.platform import workspace

FLAGGED = ("dnd", "not_a_fit", "reach_out_later")
DEFAULT_ZONE = "Asia/Kolkata"
BLOCK = "weekly_digest"
# Who moved a deal when no user is recorded on the move.
SOURCES = {"notification_accept": "From a notification", "zippy": "Zippy", "import": "An import"}

_workspace = table("workspace_settings", column("id"), column("sync_schedule_settings", JSONB))
_history = table(
    "deal_stage_history", column("deal_id", UUID), column("from_stage", String), column("to_stage", String), column("changed_by_id", UUID),
    column("changed_at", DateTime), column("source", String),
)  # fmt: skip
_deals = workspace.table("deals", column("id", UUID), column("name", String), column("company_id", UUID), column("value", Float), column("pipeline_type", String), column("deleted_at", DateTime))
_companies = table("companies", column("id", UUID), column("name", String), column("deleted_at", DateTime), column("merged_into_id", UUID))
_statuses = table("account_status_history", column("company_id", UUID), column("to_status", String), column("changed_by_id", UUID), column("changed_at", DateTime), column("reason", Text))
_audit = table(
    "audit_log", column("id", BigInteger), column("table_name", String), column("row_id", UUID), column("action", String), column("changes", JSONB),
    column("actor_id", UUID), column("occurred_at", DateTime(timezone=True)),
)  # fmt: skip
_contacts = table("contacts", column("id", UUID), column("first_name", String), column("last_name", String), column("company_id", UUID))
_batches = table(
    "sourcing_batches", column("filename", String), column("created_companies", Integer), column("created_at", DateTime), column("created_by_id", UUID),
    column("created_by_name", String), column("created_by_email", String), column("meta", JSONB),
)  # fmt: skip
_users = table("users", column("id", UUID), column("name", String), column("email", String))


async def zone(session: AsyncSession) -> ZoneInfo:
    raw = await session.scalar(select(_workspace.c.sync_schedule_settings).where(_workspace.c.id == 1))
    block = raw.get(BLOCK) if isinstance(raw, dict) else None
    name = block.get("send_timezone") if isinstance(block, dict) else None
    try:
        return ZoneInfo(str(name or DEFAULT_ZONE))
    except (KeyError, ValueError):
        return ZoneInfo(DEFAULT_ZONE)


async def _names(session: AsyncSession, ids: set) -> dict:
    ids = {i for i in ids if i}
    return {row.id: row.name or row.email for row in (await session.execute(select(_users).where(_users.c.id.in_(ids)))).all()} if ids else {}


async def _accounts(session: AsyncSession, ids: set) -> dict:
    ids = {i for i in ids if i}
    return {row.id: row for row in (await session.execute(select(_companies).where(_companies.c.id.in_(ids)))).all()} if ids else {}


def _account_link(row) -> ReportLink | None:
    return ReportLink(id=row.id, name=row.name or "Unnamed account", url=url("accounts", row.id)) if row is not None else None


async def moves(session: AsyncSession, lo: datetime, hi: datetime) -> list[DigestMove]:
    h, d = _history, _deals
    rows = (await session.execute(
        select(h, d.c.name, d.c.company_id, d.c.value).join(d, d.c.id == h.c.deal_id)
        .where(h.c.changed_at >= lo, h.c.changed_at < hi, func.coalesce(h.c.from_stage, "") != "", d.c.deleted_at.is_(None),
               func.coalesce(d.c.pipeline_type, "deal") == "deal")
        .order_by(h.c.changed_at)
    )).all()  # fmt: skip
    by_deal: dict = defaultdict(list)
    for row in rows:
        by_deal[row.deal_id].append(row)
    stages = await load_stages(session)
    names = await _names(session, {group[-1].changed_by_id for group in by_deal.values()})
    accounts = await _accounts(session, {group[-1].company_id for group in by_deal.values()})
    out = []
    for deal_id, group in by_deal.items():
        first, last = group[0], group[-1]
        if first.from_stage == last.to_stage:
            continue
        rank = stages.rank(last.to_stage)
        outcome = ("won" if last.to_stage == WON else "lost" if last.to_stage in stages.lost else "parked" if rank < 0
                   else "forward" if rank > stages.rank(first.from_stage) else "back")  # fmt: skip
        by = names.get(last.changed_by_id) or SOURCES.get(last.source or "", "Automatically")
        out.append(DigestMove(
            deal=ReportLink(id=deal_id, name=last.name or "Untitled deal", url=url("deals", deal_id)), account=_account_link(accounts.get(last.company_id)),
            from_stage=stages.label(first.from_stage), to_stage=stages.label(last.to_stage), outcome=outcome, by=by, at=last.changed_at,
            amount=float(last.value) if last.value else None,
        ))  # fmt: skip
    return sorted(out, key=lambda m: m.at)


async def flagged_accounts(session: AsyncSession, lo: datetime, hi: datetime) -> list[DigestAccount]:
    s, c = _statuses, _companies
    rows = (await session.execute(
        select(s, c.c.name).join(c, c.c.id == s.c.company_id)
        .where(s.c.changed_at >= lo, s.c.changed_at < hi, c.c.deleted_at.is_(None), c.c.merged_into_id.is_(None))
        .order_by(s.c.changed_at)
    )).all()  # fmt: skip
    last = {row.company_id: row for row in rows}  # each account's last change in the week
    kept = [row for row in last.values() if row.to_status in FLAGGED]
    labels = {o.value: o.label for o in await picklists.options(session, "account", "status")}
    names = await _names(session, {row.changed_by_id for row in kept})
    return sorted((DigestAccount(
        account=ReportLink(id=row.company_id, name=row.name or "Unnamed account", url=url("accounts", row.company_id)),
        status=labels.get(row.to_status, row.to_status), by=names.get(row.changed_by_id, "Not recorded"), at=row.changed_at, reason=row.reason or None,
    ) for row in kept), key=lambda a: a.at)  # fmt: skip


async def dnd_prospects(session: AsyncSession, lo: datetime, hi: datetime) -> list[DigestProspect]:
    a = _audit
    status = a.c.changes["account_status"]
    rows = (await session.execute(
        select(a.c.row_id, a.c.actor_id, a.c.occurred_at, status["to"].astext.label("to"))
        .where(a.c.table_name == "contacts", a.c.action == "update", a.c.changes.has_key("account_status"),
               a.c.occurred_at >= lo.replace(tzinfo=UTC), a.c.occurred_at < hi.replace(tzinfo=UTC))
        .order_by(a.c.occurred_at, a.c.id)
    )).all()  # fmt: skip
    last = {row.row_id: row for row in rows}  # each prospect's last status change in the week
    kept = [row for row in last.values() if row.to == "dnd"]
    if not kept:
        return []
    contacts = {row.id: row for row in (await session.execute(select(_contacts).where(_contacts.c.id.in_({r.row_id for r in kept})))).all()}
    accounts = await _accounts(session, {row.company_id for row in contacts.values()})
    names = await _names(session, {row.actor_id for row in kept})
    out = []
    for row in kept:
        contact = contacts.get(row.row_id)
        if contact is None:
            continue
        name = " ".join(p for p in ((contact.first_name or "").strip(), (contact.last_name or "").strip()) if p) or "Unnamed prospect"
        account = accounts.get(contact.company_id)
        out.append(DigestProspect(
            prospect=ReportLink(id=contact.id, name=name, url=url("prospects", contact.id)),
            account=_account_link(account) if account is not None and account.deleted_at is None else None,
            by=names.get(row.actor_id, "Not recorded"), at=row.occurred_at,
        ))  # fmt: skip
    return sorted(out, key=lambda p: p.at)


def import_kind(meta: object) -> str:
    data = meta if isinstance(meta, dict) else {}
    if data.get("origin") == "marketing":
        return "marketing"
    if data.get("created_from") == "prospect_csv_upload":
        return "prospects"
    return "prospecting" if data.get("source") == "prospecting" else "accounts"


async def imports(session: AsyncSession, lo: datetime, hi: datetime) -> list[DigestImport]:
    b = _batches
    rows = (await session.execute(
        select(b).where(b.c.created_at >= lo, b.c.created_at < hi, b.c.created_companies > 0).order_by(b.c.created_at)
    )).all()  # fmt: skip
    return [DigestImport(name=row.filename or "Untitled upload", kind=import_kind(row.meta), accounts=row.created_companies,
                         by=row.created_by_name or row.created_by_email or "Not recorded", at=row.created_at) for row in rows]  # fmt: skip


async def build(session: AsyncSession, start: date, end: date, tz: ZoneInfo) -> DigestReport:
    lo, hi = bounds(start, end, tz)
    span = Period("custom", start, end)
    return DigestReport(
        period=ReportPeriod(type="weekly" if (end - start).days == 6 and start.weekday() == 0 else "custom", start=start, end=end, label=span.label),
        timezone=tz.key, moves=await moves(session, lo, hi), accounts=await flagged_accounts(session, lo, hi),
        prospects=await dnd_prospects(session, lo, hi), imports=await imports(session, lo, hi),
    )  # fmt: skip

