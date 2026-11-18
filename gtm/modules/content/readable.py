"""Readable agent drafts: Preview and Edit tabs for a page, article, comparison page or case study in Review & send (Marketing only).

One admin switch, off by default (the Marketing settings map, no migration). Off: the draft box is the plain text box it always was. On: a JSON draft of any kind opens on a Preview (a page: headline, answer first,
sections, questions and answers, the search card; a case study: headline, snapshot, challenge, what Beacon did, results) with an Edit tab of plain fields. The text of the draft stays in ``piece.body`` as it was written; nothing is sent or posted either way."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sourcing.settings import load as load_settings

KEY = "content_readable_drafts"
KINDS = ("page", "article", "comparison_page", "case_study")  # the kinds with their own layout in the Preview; every other kind is read as titled parts (see applies)


async def switch_on(session: AsyncSession) -> bool:
    return bool((((await load_settings(session)).event_sweeps or {}).get(KEY) or {}).get("on"))


async def set_on(session: AsyncSession, on: bool) -> None:
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), KEY: {"on": on}}


def applies(kind: str) -> bool:
    """Every kind. A draft that is JSON opens on a Preview (any kind: the pipeline writes JSON for a video script or a listing too); a body that is plain text stays the plain text box it always was, so switching it on for every kind changes nothing for a plain draft."""
    return bool(kind)
