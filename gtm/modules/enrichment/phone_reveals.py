"""Apollo's answer to a phone-reveal request: taken once, late ones tolerated, the ones never answered closed (split out of providers.py)."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.enrichment.models import PhoneRevealRecord
from gtm.modules.enrichment.providers import CREDITS, record
from gtm.modules.prospects import commands
from gtm.modules.prospects.models import ProspectRecord


def _best_number(numbers: Any) -> tuple[str | None, str | None]:
    """The number to keep from what Apollo sent: a mobile first, else the first one with a number."""
    found = [item for item in (numbers if isinstance(numbers, list) else []) if isinstance(item, dict) and (item.get("sanitized_number") or item.get("raw_number"))]
    found.sort(key=lambda item: 0 if "mobile" in str(item.get("type_cd") or item.get("type") or "").lower() else 1)
    if not found:
        return None, None
    best = found[0]
    kind = str(best.get("type_cd") or best.get("type") or "").lower()
    return str(best.get("sanitized_number") or best.get("raw_number")), "mobile" if "mobile" in kind else "direct" if "direct" in kind else "hq" if "hq" in kind else None


async def _close_run(session: AsyncSession, reveal: PhoneRevealRecord, changed: list[str], now: datetime) -> None:
    """The re-enrich that was waiting on this number is done: found, or not found."""
    from gtm.modules.prospecting.models import EnrichmentRun

    run = await session.get(EnrichmentRun, reveal.enrichment_run_id) if reveal.enrichment_run_id else None
    if run is not None and run.status == "running":
        from datetime import timezone

        run.status, run.fields_updated, run.finished_at = "succeeded", sorted({*(run.fields_updated or []), *changed}), datetime.now(timezone.utc)


async def _resolve(session: AsyncSession, reveal: PhoneRevealRecord, number: str | None, kind: str | None, now: datetime, *, why: str | None = None) -> list[str]:
    changed: list[str] = []
    if number:
        changed = await commands.apply_enrichment(session, reveal.contact_id, commands.PersonFacts(phone=number, provider_id=reveal.apollo_person_id), source="apollo", raw={"provider_id": reveal.apollo_person_id})
        if "phone" in changed:
            contact = await session.get(ProspectRecord, reveal.contact_id)
            if contact is not None:
                contact.phone_source, contact.phone_type = "apollo", kind
    reveal.status, reveal.resolved_at = ("received" if number else ("expired" if why else "none")), now
    record(session, "apollo", "phone", reveal.contact_id, "found" if number else "none", now, run_id=reveal.run_id, credits=CREDITS["phone"] if number else 0, reason=why, by=reveal.triggered_by_id)
    await _close_run(session, reveal, changed, now)
    return changed


async def receive_phone(session: AsyncSession, body: dict[str, Any], now: datetime) -> int:
    """What Apollo posts when it has looked up mobile numbers. Each person's pending request takes the number once; a repeat, an unknown person or a late one after the wait ran out does no harm."""
    people = body.get("people") if isinstance(body.get("people"), list) else [body["person"]] if isinstance(body.get("person"), dict) else []
    handled = 0
    for person in people:
        if not isinstance(person, dict) or not person.get("id"):
            continue
        reveal = await session.scalar(
            select(PhoneRevealRecord).where(PhoneRevealRecord.apollo_person_id == str(person["id"]), or_(PhoneRevealRecord.status == "pending", (PhoneRevealRecord.status == "expired") & PhoneRevealRecord.resolved_at.is_not(None)))
            .order_by(PhoneRevealRecord.requested_at.desc()).limit(1).with_for_update()
        )  # fmt: skip
        if reveal is None:
            continue
        number, kind = _best_number(person.get("phone_numbers"))
        if reveal.status == "expired" and not number:
            continue
        await _resolve(session, reveal, number, kind, now)
        handled += 1
    return handled


EXPIRE_AFTER = timedelta(hours=2)


async def expire_stale(session: AsyncSession, now: datetime) -> int:
    """A request Apollo never answered: the person is not found, and the re-enrich stops saying it is looking. A number that comes after all is still taken."""
    stale = (await session.scalars(select(PhoneRevealRecord).where(PhoneRevealRecord.status == "pending", PhoneRevealRecord.requested_at < now - EXPIRE_AFTER).with_for_update(skip_locked=True).limit(50))).all()
    for reveal in stale:
        await _resolve(session, reveal, None, None, now, why="Apollo sent no number in time")
    return len(stale)
