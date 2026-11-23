"""One deal in full: MEDDPICC with evidence, stakeholders, stage journey and history."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import meddpicc, owners, stage_notes
from gtm.modules.deals.board import Card, attach_engagement, load_cards, to_card
from gtm.platform import account_check
from gtm.modules.deals.models import DealContactRecord, DealRecord, StageHistoryRecord
from gtm.modules.marketing.tables import assets
from gtm.modules.deals.schemas import DealDetail, Meddpicc, MeddpiccDimension, StageNoteView, Stakeholder, StageVisit
from gtm.modules.deals.stages import PipelineSettings
from gtm.modules.deals.stages import load as load_settings
from gtm.modules.deals.vocabulary import ENTITY, GATED_FIELDS, MEDDPICC_FIELDS
from gtm.modules.meddpicc import readiness
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import picklists
from gtm.platform.audit import history as audit_history
from gtm.platform.errors import NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import HistoryEntry, PersonRef
from gtm.platform.types import utc_now_naive

PERSON_FIELDS = ("assigned_to_id", "sdr_id")
LEVELS = ("Not Started", "Identified", "Validated", "Confirmed")


def _meddpicc(qualification: Any) -> Meddpicc:
    now = utc_now_naive()
    matrix = meddpicc.flag_matrix(qualification, now=now)
    levels, notes = readiness.levels_of(qualification), readiness.notes_of(qualification)
    read_at, read = readiness.read_of(qualification)
    data = meddpicc.as_object(qualification)
    ai = (data.get("meddpicc_ai") or {}).get("dimensions") if isinstance(data.get("meddpicc_ai"), dict) else {}
    dimensions = []
    for key in GATED_FIELDS:
        detail, guess = notes.get(key) or {}, (ai or {}).get(key) if isinstance(ai, dict) else None
        contact = detail.get("contact") if isinstance(detail.get("contact"), dict) else {}
        written = meddpicc.evidence_updated_at(detail)
        backed = read.get(key) if read_at is not None and (written is None or written <= read_at) else None
        dimensions.append(MeddpiccDimension(
            key=key, label=readiness.LABELS[key], level=levels[key], flag=matrix["flags"].get(key) or meddpicc.flag(levels[key], detail, now), scored=key in MEDDPICC_FIELDS,
            supports=meddpicc.level(backed.get("supports")) if backed else None, supports_why=backed.get("why") if backed else None, read_at=read_at if backed else None,
            supports_sources=[str(source) for source in backed.get("sources") or []] if backed else [],
            notes=detail.get("notes") if isinstance(detail.get("notes"), str) else None,
            summary=detail.get("summary") if isinstance(detail.get("summary"), str) else None,
            updated_at=meddpicc.evidence_updated_at(detail),
            contact_name=contact.get("name") if isinstance(contact.get("name"), str) else None,
            ai_reason=guess.get("reason") if isinstance(guess, dict) else None,
            ai_confidence=guess.get("confidence") if isinstance(guess, dict) else None,
        ))  # fmt: skip
    return Meddpicc(
        score=meddpicc.score(qualification), forecast_category=matrix["forecast_category"], green=matrix["green"],
        yellow=matrix["yellow"], red=matrix["red"], blockers=matrix["blockers"], yellows=matrix["yellows"],
        dimensions=dimensions,
    )  # fmt: skip


async def _stakeholders(session: AsyncSession, deal_id: uuid.UUID) -> list[Stakeholder]:
    """The deal's people. A wrong one a sync added stays in the data and just doesn't show (``gtm.platform.account_check``)."""
    account = (await account_check.load(session, [deal_id]))[deal_id]
    rows = await session.execute(
        select(DealContactRecord.role, ProspectRecord)
        .join(ProspectRecord, ProspectRecord.id == DealContactRecord.contact_id)
        .where(DealContactRecord.deal_id == deal_id)
        .order_by(DealContactRecord.added_at.asc().nulls_last())
    )
    return [
        Stakeholder(id=p.id, name=p.name or p.email or "Unnamed", title=p.title, email=p.email, phone=p.phone, linkedin_url=p.linkedin_url, persona=p.persona, buying_role=p.buying_role, role=role)
        for role, p in rows.all()
        if account.person_belongs(p.email, p.company_id, p.id)
    ]


async def _journey(session: AsyncSession, card: Card, settings: PipelineSettings) -> list[StageVisit]:
    rows = (
        await session.execute(
            select(StageHistoryRecord, UserRecord)
            .outerjoin(UserRecord, UserRecord.id == StageHistoryRecord.changed_by_id)
            .where(StageHistoryRecord.deal_id == card.deal.id)
            .order_by(StageHistoryRecord.changed_at.asc())
        )
    ).all()
    if not rows:
        entered = card.deal.stage_entered_at or card.deal.created_at
        return [StageVisit(stage=card.deal.stage, label=settings.label(card.deal.stage), entered_at=entered, left_at=None, by=None, reason=None)]
    visits = []
    for index, (row, user) in enumerate(rows):
        left = rows[index + 1][0].changed_at if index + 1 < len(rows) else None
        visits.append(StageVisit(
            stage=row.to_stage, label=settings.label(row.to_stage), entered_at=row.changed_at, left_at=left,
            by=PersonRef(id=user.id, name=user.name) if user else None, reason=row.reason,
        ))  # fmt: skip
    return visits


async def require_deal(session: AsyncSession, deal_id: uuid.UUID) -> None:
    live = (DealRecord.id == deal_id, DealRecord.pipeline_type == "deal", DealRecord.deleted_at.is_(None))
    if not await session.scalar(select(DealRecord.id).where(*live)):
        raise NotFound("This deal doesn't exist or was deleted.")


async def get_deal(session: AsyncSession, deal_id: uuid.UUID) -> DealDetail:
    settings = await load_settings(session)
    cards = await load_cards(session, settings, deal_id=deal_id)
    if not cards:
        raise NotFound("This deal doesn't exist or was deleted.")
    card = cards[0]
    await attach_engagement(session, [card])
    d = card.deal
    qualification = meddpicc.as_object(d.qualification)
    return DealDetail(
        **to_card(card),
        description=d.description, qualification_reason=d.qualification_reason,
        first_year_acv=float(d.first_year_acv) if d.first_year_acv is not None else None,
        founder_role=d.founder_role if d.founder_role in ("sourced", "closed") else None,  # type: ignore[arg-type]
        meeting_booked_with=d.meeting_booked_with, meeting_booked_from=d.meeting_booked_from,
        external_source=d.external_source,
        close_reason=qualification.get("close_reason"), close_reason_detail=qualification.get("close_reason_detail"),
        isv=str(qualification.get("isv") or "").strip() or None,
        meddpicc=_meddpicc(qualification), stakeholders=await _stakeholders(session, d.id),
        journey=await _journey(session, card, settings), **await _owner_sync(session, d), partner=await _partner_name(session, d), **await _first_touch_asset(session, d),
    )  # fmt: skip


async def _first_touch_asset(session: AsyncSession, deal: DealRecord) -> dict[str, str | None]:
    """The asset the deal's first marketing touch came through, by id or by key; its title when the register has it."""
    data = deal.marketing_attribution if isinstance(deal.marketing_attribution, dict) else {}
    key, asset_id = str(data.get("asset") or "").strip(), str(data.get("asset_id") or "").strip()
    if not key and not asset_id:
        return {"first_touch_asset": None, "first_touch_asset_title": None}
    rows = (await session.execute(select(assets.c.id, assets.c.asset_key, assets.c.title))).all()
    found = next((r for r in rows if str(r.id) == asset_id), None) or next((r for r in rows if key and r.asset_key.lower() == key.lower()), None)
    return {"first_touch_asset": key or (found.asset_key if found else None), "first_touch_asset_title": found.title if found else None}


async def _partner_name(session: AsyncSession, deal: DealRecord) -> str | None:
    """The partner named on a sales deal: only its name shows in Sales (46.4)."""
    if deal.source_partner_company_id is None:
        return None
    return await session.scalar(select(AccountRecord.name).where(AccountRecord.id == deal.source_partner_company_id))


async def _owner_sync(session: AsyncSession, deal: DealRecord) -> dict[str, Any]:
    """Whether a new AE or SDR here goes on the account, and to how many other live deals (spec 45.5)."""
    if deal.company_id is None or deal.pipeline_type != "deal" or not owners.live(deal.stage):
        return {"owner_follows_account": False, "other_live_deals": 0}
    others = await session.scalar(
        select(func.count()).select_from(DealRecord)
        .where(DealRecord.company_id == deal.company_id, DealRecord.id != deal.id, DealRecord.deleted_at.is_(None), DealRecord.pipeline_type == "deal", DealRecord.stage.not_in(owners.NOT_OPEN))
    )  # fmt: skip
    return {"owner_follows_account": True, "other_live_deals": int(others or 0)}


def qualification_changes(before: Any, after: Any) -> dict[str, dict[str, object]]:
    """A qualification JSON edit as readable changes: MEDDPICC levels, evidence, close reason."""
    old, new = readiness.levels_of(before), readiness.levels_of(after)
    old_notes, new_notes = readiness.notes_of(before), readiness.notes_of(after)
    changes: dict[str, dict[str, object]] = {}
    for key in GATED_FIELDS:
        label = f"MEDDPICC {readiness.LABELS[key]}"
        if old[key] != new[key]:
            changes[label] = {"from": LEVELS[old[key]], "to": LEVELS[new[key]]}
        if (old_notes.get(key) or {}).get("notes") != (new_notes.get(key) or {}).get("notes"):
            changes[f"{label} evidence"] = {"from": (old_notes.get(key) or {}).get("notes"), "to": (new_notes.get(key) or {}).get("notes")}
    for key in ("close_reason", "close_reason_detail", "isv"):
        was = before.get(key) if isinstance(before, dict) else None
        now = after.get(key) if isinstance(after, dict) else None
        if was != now:
            changes[key] = {"from": was, "to": now}
    return changes


async def get_history(session: AsyncSession, deal_id: uuid.UUID, *, limit: int = 50) -> list[HistoryEntry]:
    rows = await audit_history(session, "deals", deal_id, limit=limit)
    people = {row.actor_id for row in rows if row.actor_id}
    for row in rows:
        for field in PERSON_FIELDS:
            for value in ((row.changes or {}).get(field) or {}).values():
                if value:
                    people.add(uuid.UUID(str(value)))
    users = {u.id: u for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_(people)))} if people else {}
    name = lambda value: users[uuid.UUID(str(value))].name if value and uuid.UUID(str(value)) in users else None  # noqa: E731
    reasons = {option.value: option.label for option in await picklists.options(session, ENTITY, "close_reason")}

    entries = []
    for row in rows:
        actor = PersonRef(id=row.actor_id, name=users[row.actor_id].name) if row.actor_id in users else None
        if row.action != "update":
            entries.append(HistoryEntry(occurred_at=row.occurred_at, actor=actor, kind="created" if row.action == "insert" else "deleted"))
            continue
        changes = dict(row.changes or {})
        # Studio's whole alert. The alert itself is the readable version of this.
        changes.pop("high_intent_payload", None)
        if "qualification" in changes:
            q = changes.pop("qualification") or {}
            changes.update(qualification_changes(q.get("from"), q.get("to")))
        for field in PERSON_FIELDS:
            if field in changes:
                changes[field] = {side: name(value) for side, value in changes[field].items()}
        code = (changes.pop("close_reason", None) or {}).get("to")
        detail = (changes.pop("close_reason_detail", None) or {}).get("to")
        reason = " — ".join(str(part) for part in (reasons.get(str(code), code), detail) if part) or None
        if "stage" in changes:
            entries.append(HistoryEntry(occurred_at=row.occurred_at, actor=actor, kind="status", changes={"stage": changes.pop("stage")}, reason=reason))
        if changes:
            entries.append(HistoryEntry(occurred_at=row.occurred_at, actor=actor, kind="changed", changes=changes))
    return entries


async def stage_note_views(session: AsyncSession, deal_id: uuid.UUID) -> list[StageNoteView]:
    notes = await stage_notes.for_deal(session, deal_id)
    authors = {note.author_id for note in notes if note.author_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(authors)))).tuples().all()) if authors else {}
    return [
        StageNoteView(
            id=note.id, from_stage=note.from_stage, to_stage=note.to_stage, author=PersonRef(id=note.author_id, name=names.get(note.author_id, "Someone")) if note.author_id else None, note=note.note, has_audio=note.audio_id is not None,
            transcript_status=note.transcript_status, transcript_error=note.transcript_error, reason_category=note.reason_category, competitor=note.competitor, keep_watching=note.keep_watching, watch_until=note.watch_until,
            reengage_trigger=note.reengage_trigger, created_at=note.created_at,
        )
        for note in notes
    ]  # fmt: skip
