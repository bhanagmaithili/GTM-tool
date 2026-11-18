"""The existing page a refresh run is about. A theme ending "(refresh)" re-writes a page we already have; Studio's Brief step asks for that page's asset id or address when it isn't told, and ends the run.

So the pipeline call carries it (additive; nothing is sent or written here): ``refresh_url`` (the address), ``existing_asset`` {asset_id, url, title} (when the address, or the theme's exact words, is a marketing asset of ours), and ``asset_id`` of that asset, at the top level and inside ``request``.
The address comes from what the run already holds: its notes and references, then the backlog idea's evidence and notes. Never guessed: an address nobody wrote is not made up, and a theme's words only match an asset whose title is exactly those words.
A comparison page whose theme says "(refresh)" and has no address waits with a plain reason, like it waits for research; an article never waits."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets.metrics_parse import normalise_url
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Idea

KINDS = ("comparison_page", "article")  # the kinds whose refresh run sends the page it replaces
WAITS = ("comparison_page",)  # only a comparison page waits without one (an article has drafted without)
_REFRESH = re.compile(r"\(\s*refresh\s*\)\s*$", re.IGNORECASE)
_URL = re.compile(r"https?://[^\s<>\")\]]+", re.IGNORECASE)
MESSAGE = "Not started: add the address of the page to refresh. This theme says (refresh), so the agent needs the page it replaces: paste its web address (https://...) in this theme's notes, then press Draft now (or the daily check starts it)."


def is_refresh(theme: str | None) -> bool:
    """A theme that ends "(refresh)", in any case."""
    return bool(_REFRESH.search((theme or "").strip()))


def _core(theme: str | None) -> str:
    return " ".join(_REFRESH.sub("", (theme or "").strip()).split()).lower()


def _first_url(*texts: Any) -> str | None:
    for text in texts:
        found = _URL.search(str(text or ""))
        if found:
            return found.group(0).rstrip(".,;:")
    return None


def address_in(run: Any, idea: Idea | None) -> str | None:
    """The first web address the run's notes and references say, else the idea's evidence (a url, then its excerpt), why now, angle and notes."""
    said = _first_url(getattr(run, "notes", None), getattr(run, "references", None))
    if said or idea is None:
        return said
    for e in idea.evidence or []:
        e = e if isinstance(e, dict) else {"excerpt": str(e)}
        found = _first_url(e.get("url"), e.get("link"), e.get("excerpt"), e.get("source"))
        if found:
            return found
    return _first_url(*(getattr(idea, key, None) for key in ("why_now", "angle", "audience", "notes", "target_phrase")))


async def asset_for(session: AsyncSession, url: str | None, theme: str | None) -> AssetRecord | None:
    """The marketing asset with that address (once tidied), else the one asset with a live address whose title is exactly the theme's words."""
    rows = (await session.scalars(select(AssetRecord).where(AssetRecord.url.is_not(None)))).all()
    key = normalise_url(url) if url else None
    if key is not None:
        for a in rows:
            if normalise_url(a.url) == key:
                return a
        return None
    core = _core(theme)
    same = [a for a in rows if core and " ".join((a.title or "").split()).lower() == core and normalise_url(a.url)]
    return same[0] if len(same) == 1 else None


async def for_run(session: AsyncSession, run: Any, idea: Idea | None, kind: str) -> dict[str, Any]:
    """{refresh_url, existing_asset, asset_id} for a refresh run's call (an article or a comparison page); empty for every other run."""
    if kind not in KINDS or not is_refresh(getattr(run, "theme", None)):
        return {}
    url = address_in(run, idea)
    asset = await asset_for(session, url, run.theme)
    address = url or (asset.url.strip() if asset is not None and asset.url else None)
    if not address and asset is None:
        return {}
    out: dict[str, Any] = {"refresh_url": address}
    if asset is not None:
        out["existing_asset"] = {"asset_id": str(asset.id), "url": (asset.url or address or "").strip(), "title": (asset.title or "").strip()}
        out["asset_id"] = str(asset.id)
    else:
        out["existing_asset"] = {"asset_id": None, "url": address, "title": None}
    return out


async def gap(session: AsyncSession, run: Any, idea: Idea | None, kind: str) -> str | None:
    """Why a refresh run can't start yet: its theme says (refresh) and nothing gives the page's address."""
    if kind not in WAITS or not is_refresh(getattr(run, "theme", None)):
        return None
    return None if await for_run(session, run, idea, kind) else MESSAGE
