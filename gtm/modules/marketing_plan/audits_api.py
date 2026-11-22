"""The Control panel's audits: list, run one or all, read and dismiss findings. Marketing admins only; every run is behind an OFF switch and nothing is sent."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from gtm.modules.marketing_plan import audits_live_check, audits_assurance, audits_run, findings
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord, FindingRecord
from gtm.modules.marketing_plan.audits_callback import router as callback_router
from gtm.modules.marketing_plan.audits_schemas import AssuranceReport, AssuranceRow, AuditEdit, AuditList, AuditRow, AuditRunView, AuditSwitch, FindingRow, RunAllItem, RunAllResult
from gtm.modules.marketing_plan.models import MotionRecord
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound

router = APIRouter()
router.include_router(callback_router)


async def _audit(session: DbSession, key: str) -> AuditRecord:
    audit = await session.scalar(select(AuditRecord).where(AuditRecord.key == key))
    if audit is None:
        raise NotFound("That audit isn't in the plan.")
    return audit


def _run_view(run: AuditRunRecord) -> AuditRunView:
    return AuditRunView(id=run.id, status=run.status, started_at=run.started_at, ended_at=run.ended_at, summary=run.summary, error=run.error, found=run.found, new_found=run.new_found, fixed=run.fixed)  # type: ignore[arg-type]


async def _list(session: DbSession) -> AuditList:
    await audits_run.expire(session)
    on = await audits_run.enabled(session)
    motions = {m.id: m for m in await session.scalars(select(MotionRecord))}
    open_by = dict((await session.execute(select(FindingRecord.audit_id, func.count()).where(FindingRecord.status == "open").group_by(FindingRecord.audit_id))).all())
    flagged_by = dict((await session.execute(select(FindingRecord.audit_id, func.count()).where(FindingRecord.status == "fixed", FindingRecord.flagged.is_(True)).group_by(FindingRecord.audit_id))).all())
    last: dict[uuid.UUID, AuditRunRecord] = {}
    for run in await session.scalars(select(AuditRunRecord).order_by(AuditRunRecord.started_at.asc())):
        last[run.audit_id] = run
    from gtm.platform.identity import UserRecord

    names = {u.id: u.name for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_(select(AuditRecord.owner_user_id).where(AuditRecord.owner_user_id.is_not(None)))))}
    rows = []
    for a in await session.scalars(select(AuditRecord).order_by(AuditRecord.sort_order, AuditRecord.name)):
        why = audits_run.blocked(a, on)
        motion = motions.get(a.motion_id) if a.motion_id else None
        rows.append(AuditRow(slot=a.slot, schedule=a.schedule, schedule_day=a.schedule_day, owner_id=a.owner_user_id, owner_name=names.get(a.owner_user_id), watch=a.watch, key=a.key, name=a.name, kind=a.kind, motion_key=motion.key if motion else None, motion_name=motion.name if motion else None, mode=a.mode, agent_id=a.agent_id, channel=a.channel, enabled=a.enabled,  # type: ignore[arg-type]
                             can_run=why is None, blocked_reason=why, open_findings=open_by.get(a.id, 0), flagged=flagged_by.get(a.id, 0), last_run=_run_view(last[a.id]) if a.id in last else None))  # fmt: skip
    return AuditList(enabled=on, audits=rows)


@router.get("/audits", response_model=AuditList)
async def list_audits(session: DbSession, actor: MarketingAdmin) -> AuditList:
    """Every audit with whether it can run now (and why not), its open findings and its last run. A run Studio never answered is marked Failed after 30 minutes."""
    result = await _list(session)
    await session.commit()
    return result


@router.get("/audits/assurance", response_model=AssuranceReport)
async def assurance(session: DbSession, actor: MarketingAdmin, week: date | None = None) -> AssuranceReport:
    """The weekly assurance report: every audit that ran, when, findings new, still open and fixed, severity and the trend since last week."""
    from gtm.platform.identity import UserRecord

    data = await audits_assurance.report(session, week)
    ids = {r["owner_id"] for r in data["rows"] if r["owner_id"]}
    names = {u.id: u.name for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))} if ids else {}
    return AssuranceReport(week_start=data["week_start"], rows=[AssuranceRow(owner_name=names.get(r["owner_id"]), **{k: v for k, v in r.items() if k != "owner_id"}) for r in data["rows"]])  # type: ignore[arg-type]


@router.post("/audits/load", response_model=AuditList)
async def load_audits(session: DbSession, actor: MarketingAdmin) -> AuditList:
    """Add the audits the CRM knows (seven Studio agents, two CRM reports) that are not in the list yet. Never changes one already there."""
    await audits_run.load_known(session)
    await session.commit()
    return await _list(session)


@router.put("/audits/switch", response_model=AuditSwitch)
async def set_audit_switch(body: AuditSwitch, session: DbSession, actor: MarketingAdmin) -> AuditSwitch:
    """Turn audit runs on or off. They ship off: every Studio run costs money."""
    await audits_run.set_enabled(session, body.enabled)
    await session.commit()
    return AuditSwitch(enabled=body.enabled)


class SiteDefaultMeta(BaseModel):
    text: str = Field("", max_length=500, description="The meta description the site falls back to when a page has none. Empty clears it.")


@router.get("/audits/site-default-meta", response_model=SiteDefaultMeta)
async def get_site_default_meta(session: DbSession, actor: MarketingAdmin) -> SiteDefaultMeta:
    """The saved fallback meta description the Site audit is sent as ``site_default_meta`` (empty = none saved: the audit then refuses before any call, Needs input)."""
    from gtm.modules.marketing_plan import audits_in_site

    return SiteDefaultMeta(text=str(((await audits_run.load_settings(session)).intent or {}).get(audits_in_site.SETTING) or ""))


@router.put("/audits/site-default-meta", response_model=SiteDefaultMeta)
async def set_site_default_meta(body: SiteDefaultMeta, session: DbSession, actor: MarketingAdmin) -> SiteDefaultMeta:
    """Save (or clear) the site's fallback meta description, once, by a marketing admin. Only this one key of the settings is written."""
    from gtm.modules.marketing_plan import audits_in_site

    row = await audits_run.load_settings(session)
    text = " ".join(body.text.split())
    kept = {k: v for k, v in (row.intent or {}).items() if k != audits_in_site.SETTING}
    row.intent = {**kept, audits_in_site.SETTING: text} if text else kept
    await session.commit()
    return SiteDefaultMeta(text=text)


@router.post("/audits/run-all", response_model=RunAllResult)
async def run_all_audits(session: DbSession, actor: MarketingAdmin) -> RunAllResult:
    """Run every audit that can run; the rest are listed with the reason they were skipped."""
    items = [RunAllItem(**row) for row in await audits_run.run_all(session, actor.user_id)]
    started = sum(1 for i in items if i.started)
    return RunAllResult(items=items, started=started, skipped=len(items) - started)


async def _owner_choice(session: DbSession, raw: str | None) -> uuid.UUID | None:
    """Empty clears; otherwise an active user who works in Marketing, as with the content reply owner."""
    if not (raw or "").strip():
        return None
    from gtm.modules.intent.reply_tasks import in_marketing
    from gtm.platform.errors import Unprocessable

    try:
        user_id = uuid.UUID(raw.strip())
    except ValueError:
        raise Unprocessable("That is not a person.") from None
    if not await in_marketing(session, user_id):
        raise Unprocessable("Pick someone who is active and works in Marketing.")
    return user_id


@router.patch("/audits/{key}", response_model=AuditRow)
async def edit_audit(key: str, body: AuditEdit, session: DbSession, actor: MarketingAdmin) -> AuditRow:
    """Set what an audit runs with: the Studio agent id, mode, channel, and whether this one audit is on."""
    audit = await _audit(session, key)
    sent = body.model_dump(exclude_unset=True)
    if ("agent_id" in sent or "mode" in sent) and not actor.is_admin:  # the Studio agent id and the mode word are set up by an admin: the screen already hides them, and the server holds the same line
        raise Forbidden("Only an admin sets which Studio agent runs an audit and its mode. You can still change the channel, when it runs, who gets the findings and whether it is on.")
    if "agent_id" in sent:
        audit.agent_id = (sent["agent_id"] or "").strip() or None
    if "mode" in sent:
        audit.mode = (sent["mode"] or "").strip() or None
    if "channel" in sent:
        audit.channel = (sent["channel"] or "").strip() or None
    if sent.get("enabled") is not None:
        audit.enabled = bool(sent["enabled"])
    if sent.get("schedule") is not None:
        audit.schedule = sent["schedule"]
        audit.schedule_day = sent.get("schedule_day", audit.schedule_day) if sent["schedule"] == "weekly" else None
    elif "schedule_day" in sent and audit.schedule == "weekly":
        audit.schedule_day = sent["schedule_day"]
    if "watch" in sent:
        audit.watch = "\n".join(line.strip() for line in (sent["watch"] or "").splitlines() if line.strip()) or None
    if "owner_id" in sent:
        audit.owner_user_id = await _owner_choice(session, sent["owner_id"])
    await session.commit()
    return next(r for r in (await _list(session)).audits if r.key == key)


@router.post("/audits/{key}/run", response_model=AuditRunView, status_code=202)
async def run_audit(key: str, session: DbSession, actor: MarketingAdmin) -> AuditRunView:
    """Start one audit. A Studio audit answers later on the callback; a CRM report finishes here."""
    run = await audits_run.start(session, await _audit(session, key), actor.user_id)
    return _run_view(run)


@router.get("/audits/{key}/findings", response_model=list[FindingRow])
async def audit_findings(key: str, session: DbSession, actor: MarketingAdmin) -> list[FindingRow]:
    audit = await _audit(session, key)
    rows = (await session.scalars(select(FindingRecord).where(FindingRecord.audit_id == audit.id).order_by(FindingRecord.status.asc(), FindingRecord.last_seen_at.desc()))).all()
    return [FindingRow(id=f.id, title=f.title, detail=f.detail, channel=f.channel, severity=f.severity, status=f.status, flagged=f.flagged, task_id=f.task_id, asset_ref=f.asset_ref, screenshot_url=f.screenshot_url, **{k: (f.meta or {}).get(k) for k in findings.META_KEYS}, seen=(f.meta or {}).get("seen"), seen_label=audits_live_check.label(f.meta),  # type: ignore[arg-type]
                       first_seen_at=f.first_seen_at, last_seen_at=f.last_seen_at) for f in rows]  # fmt: skip


@router.post("/findings/{finding_id}/dismiss", status_code=204)
async def dismiss_finding(finding_id: uuid.UUID, session: DbSession, actor: MarketingAdmin) -> None:
    """Dismiss a finding. It is not raised again unless its detail changes."""
    finding = await session.get(FindingRecord, finding_id)
    if finding is None:
        raise NotFound("That finding isn't there.")
    await findings.dismiss(session, finding, actor.user_id)
    await session.commit()
