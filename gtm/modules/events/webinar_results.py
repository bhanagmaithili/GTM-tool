"""The webinar results tile (E50-2): registered, attended, attendance rate, meetings from attendees and cost per attendee for a webinar event.

The people come from the Zoom sync (E50-1): event leads whose sidecar source is ``zoom``. Read only; "as of" is the last time the Zoom connection synced. With no
Zoom lead yet the tile says "No source yet" instead of showing zeros. Money stays in its own currency and is never converted."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events.during_models import EventLeadDetailRecord as D
from gtm.modules.events.models import EventRecord
from gtm.modules.events.results_schemas import WebinarResults
from gtm.modules.events.spend_schemas import SpendAmount
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.tool_sync.models import ToolConnection

SOURCE = "zoom"
NO_SOURCE = "No source yet"


async def figures(session: AsyncSession, event: EventRecord, cost: list[SpendAmount], meetings: list[tuple[object, object]]) -> WebinarResults | None:
    """None unless the event is a webinar. ``cost`` is the event's cost per currency; ``meetings`` its (meeting id, company id) rows."""
    if event.type != "webinar":
        return None
    rows = (await session.execute(select(D.attended, Lead.account_id).join(Lead, Lead.id == D.lead_id).where(D.event_id == event.id, D.source == SOURCE))).all()
    synced = await session.scalar(select(ToolConnection.last_synced_at).where(ToolConnection.tool == SOURCE))
    if not rows:
        return WebinarResults(has_source=False, note=NO_SOURCE, as_of=synced)
    registered, attended = len(rows), sum(1 for r in rows if r.attended)
    accounts = {r.account_id for r in rows if r.attended and r.account_id}
    from_attendees = len({mid for mid, company in meetings if company in accounts})
    per: dict[str, int] = defaultdict(int)
    if attended:
        for c in cost:
            per[c.currency] = round(c.amount_cents / attended)
    return WebinarResults(
        has_source=True, registered=registered, attended=attended, attendance_rate_pct=round(100 * attended / registered), meetings_from_attendees=from_attendees,
        cost_per_attendee=[SpendAmount(currency=k, amount_cents=n) for k, n in sorted(per.items()) if n], as_of=synced,
    )
