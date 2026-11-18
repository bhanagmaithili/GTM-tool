"""Brevo's contact lists and configured senders, for Settings > Integrations > Brevo: a READ with the sealed key (never returned). Nothing is written, nothing is sent."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.brevo import ToolError
from gtm.modules.tool_sync import service
from gtm.modules.tool_sync.schemas import BrevoListRow, BrevoListsView, BrevoSenderRow


async def read(session: AsyncSession) -> BrevoListsView:
    spec = service.spec_of("brevo")
    row = await service.peek(session, "brevo")  # peek: a read never adds a row
    if not service._ready(spec, row):
        return BrevoListsView(ok=False, message="Save the Brevo key first.", lists=[], senders=[])
    try:
        client = spec.make_client(service._values(spec, row))
        lists, senders = await client.lists(), await client.senders()
    except ToolError as error:
        return BrevoListsView(ok=False, message=str(error), lists=[], senders=[])
    return BrevoListsView(
        ok=True,
        message=None,
        lists=[BrevoListRow(id=int(r["id"]), name=str(r.get("name") or ""), size=int(r.get("uniqueSubscribers") or 0)) for r in lists if r.get("id") is not None],
        senders=[BrevoSenderRow(id=int(r["id"]) if r.get("id") is not None else None, name=str(r.get("name") or ""), email=str(r.get("email") or ""), active=bool(r.get("active"))) for r in senders],
    )
