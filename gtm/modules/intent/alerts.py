"""High-intent alerts: what the owner sees at home and behind the badge, and what's left for Annie when nobody owns the deal."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import exists, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from gtm.modules.deals.models import DealRecord
from gtm.modules.intent.models import IntentAlertRecord
from gtm.modules.intent.people import who_to_contact
from gtm.modules.intent.schemas import AlertContact, AlertEvidence, AlertView
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord

_x = IntentAlertRecord


def _evidence(value: Any) -> list[AlertEvidence]:
    found = []
    for item in value if isinstance(value, list) else []:
        url = item.get("url") or item.get("source_url") if isinstance(item, dict) else item
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            found.append(AlertEvidence(url=url, label=(item.get("title") or item.get("detail")) if isinstance(item, dict) else None))
    return found


def _contacts(value: Any) -> list[AlertContact]:
    return [
        AlertContact(**{key: item.get(key) for key in AlertContact.model_fields})
        for item in (value if isinstance(value, list) else [])
        if isinstance(item, dict) and item.get("name")
    ]  # fmt: skip


def view(alert: IntentAlertRecord, deal_name: str | None = None) -> AlertView:
    payload = alert.payload if isinstance(alert.payload, dict) else {}
    return AlertView(
        id=alert.id, domain=alert.domain, deal_id=alert.deal_id, deal_name=deal_name, sourcing_account_id=alert.sourcing_account_id, kind=alert.kind, title=alert.title,
        deal_status=payload.get("deal_status"), why_now=payload.get("why_now"), past_context=payload.get("past_context"), suggested_next_step=payload.get("suggested_next_step"),
        evidence=_evidence(payload.get("evidence")), contacts=_contacts(payload.get("contacts")), notify=alert.notify, intent_score=alert.intent_score, trend=alert.trend, silent=alert.silent, created_at=alert.created_at,
    )  # fmt: skip


def _not_snoozed(today: date) -> Any:
    return or_(_x.snoozed_until.is_(None), _x.snoozed_until <= today)


async def mine(session: AsyncSession, user_id: uuid.UUID, today: date) -> list[AlertView]:
    """Open alerts on the deals this person owns: their home's High intent list."""
    rows = (await session.execute(
        select(_x, DealRecord.name).join(DealRecord, DealRecord.id == _x.deal_id).where(
            _x.status == "open", _not_snoozed(today), DealRecord.deleted_at.is_(None), or_(DealRecord.assigned_to_id == user_id, DealRecord.sdr_id == user_id),
        ).order_by(_x.created_at.desc())
    )).all()  # fmt: skip
    return [view(alert, name) for alert, name in rows]


async def blinking(session: AsyncSession, deal_ids: list[uuid.UUID], today: date) -> dict[uuid.UUID, IntentAlertRecord]:
    """Each deal's newest alert that's news: open, not snoozed, and raised with silent mode off, as a silent one is a baseline rather than something that just happened."""
    rows = await session.scalars(select(_x).where(_x.deal_id.in_(deal_ids), _x.status == "open", _x.silent.is_(False), _not_snoozed(today)).order_by(_x.created_at))
    return {row.deal_id: row for row in rows}


async def for_deal(session: AsyncSession, deal_id: uuid.UUID, today: date) -> AlertView:
    """The alert behind the deal's blinker. The one that's blinking comes first, then any other that's still open."""
    row = (await session.execute(select(_x, DealRecord.name, DealRecord.company_id).join(DealRecord, DealRecord.id == _x.deal_id).where(_x.deal_id == deal_id, _x.status == "open").order_by(_not_snoozed(today).desc(), _x.silent, _x.created_at.desc()).limit(1))).first()
    if row is None:
        raise NotFound("This deal has no open alert.")
    found = view(row[0], row[1])
    # An alert from before the CRM filled these in.
    if not found.contacts and row[2]:
        found.contacts = _contacts(await who_to_contact(session, row[2], deal_id))
    return found


async def newest_open(session: AsyncSession, deal_id: uuid.UUID, today: date) -> AlertView | None:
    """The alert Zippy reads on a deal: the newest open one, any snoozed or raised silently last. None rather than a 404, as most deals have none."""
    row = await session.scalar(select(_x).where(_x.deal_id == deal_id, _x.status == "open").order_by(_not_snoozed(today).desc(), _x.silent, _x.created_at.desc()).limit(1))
    return view(row) if row is not None else None


async def _alert(session: AsyncSession, alert_id: uuid.UUID) -> IntentAlertRecord:
    alert = await session.get(_x, alert_id)
    if alert is None:
        raise NotFound("That alert doesn't exist.")
    return alert


async def resolve(session: AsyncSession, alert_id: uuid.UUID, actor_id: uuid.UUID, note: str | None, now: datetime) -> None:
    """Dealt with. The badge goes once the record has no other open alert."""
    alert = await _alert(session, alert_id)
    alert.status, alert.resolved_by_id, alert.resolved_at, alert.resolved_note, alert.snoozed_until = "resolved", actor_id, now, (note or "").strip() or None, None
    await session.flush()
    if alert.deal_id and not await session.scalar(select(exists().where(_x.deal_id == alert.deal_id, _x.status == "open"))):
        await session.execute(update(DealRecord).where(DealRecord.id == alert.deal_id).values(high_intent=False, high_intent_payload=None))
    if alert.sourcing_account_id and not await session.scalar(select(exists().where(_x.sourcing_account_id == alert.sourcing_account_id, _x.status == "open"))):
        await session.execute(update(SourcingAccountRecord).where(SourcingAccountRecord.id == alert.sourcing_account_id).values(high_intent=False, high_intent_payload=None))
    await session.commit()


async def snooze(session: AsyncSession, alert_id: uuid.UUID, until: date, today: date) -> None:
    if until <= today:
        raise Unprocessable("Snooze until a day in the future.")
    alert = await _alert(session, alert_id)
    alert.snoozed_until = until
    await session.commit()


def _no_active_owner() -> Any:
    ae, sdr = aliased(UserRecord), aliased(UserRecord)
    return (
        ~exists().where(ae.id == DealRecord.assigned_to_id, ae.is_active.is_(True)),
        ~exists().where(sdr.id == DealRecord.sdr_id, sdr.is_active.is_(True)),
    )


async def unowned_deal_alerts(session: AsyncSession, today: date) -> list[tuple[IntentAlertRecord, DealRecord]]:
    """Hot deals with no active AE or SDR: nobody would hear otherwise, so they go on the backlog's action items card (spec 7.4)."""
    rows = await session.execute(
        select(_x, DealRecord).join(DealRecord, DealRecord.id == _x.deal_id).where(_x.status == "open", _not_snoozed(today), DealRecord.deleted_at.is_(None), *_no_active_owner()).order_by(_x.created_at.desc())
    )  # fmt: skip
    return [(alert, deal) for alert, deal in rows.all()]
