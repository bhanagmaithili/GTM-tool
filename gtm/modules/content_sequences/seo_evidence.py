"""Technical SEO as research (B): what the CRM already knows about the page a piece is about, added to the research the Brief / Draft gets. Read only; nothing is sent, and the author's own notes are never replaced.

For the page(s) named in the run's backlog idea evidence (an A idea carries the page address): Search Console performance (impressions, clicks, position, change over 4 weeks), the open Website sanity / Site audit
findings on that page, and, for the piece's topic, the open AI answers audit findings that share words with its title. Page level only: query-level rows come with the CF-3 sync. A piece's author can turn it off
(``research_notes.set_evidence``); a piece or idea with nothing to say adds nothing. Customers are never named: page titles, addresses, counts and finding titles only.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_backlog import inputs
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Idea
from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord

SOURCE = "search evidence"
SANITY = ("website_sanity", "site")
PAGES = 3
LIST = 8
_STOP = {"with", "from", "that", "this", "what", "your", "best", "guide", "vs", "for", "and", "the", "how", "does", "are", "our", "refresh", "fix"}


def _words(text: str | None) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{4,}", (text or "").lower()) if w not in _STOP}


def _ref(url: str) -> str:
    from gtm.modules.marketing_plan import findings

    return findings.norm_ref(url) or url


def _item(title: str, summary: str, url: str | None = None) -> dict[str, Any]:
    return {"title": " ".join(title.split())[:200], "url": url, "summary": summary.strip()[:1500], "source": SOURCE}


async def items(session: AsyncSession, piece: Piece | None, idea: Idea | None) -> list[dict[str, Any]]:
    """Research items (title, url, summary, source) from the search evidence; [] when there is nothing to say."""
    urls: list[str] = []
    for e in (idea.evidence if idea else None) or []:
        ref = str(e.get("ref") or "") if isinstance(e, dict) else ""
        if ref.lower().startswith(("http://", "https://")) and ref not in urls:
            urls.append(ref)
    out: list[dict[str, Any]] = []
    if urls:
        rows = {_ref(str(r.get("url") or "")): r for r in await inputs.search_rows(session)}
        open_findings = list(await session.execute(select(FindingRecord.asset_ref, FindingRecord.title).join(AuditRecord, AuditRecord.id == FindingRecord.audit_id).where(AuditRecord.key.in_(SANITY), FindingRecord.status == "open", FindingRecord.asset_ref.is_not(None)).limit(1000)))
        for url in urls[:PAGES]:
            ref, row = _ref(url), rows.get(_ref(url))
            if row:
                change = row.get("change_pct")
                said = f"Last 4 weeks: {int(row.get('impressions') or 0)} impressions, {int(row.get('clicks') or 0)} clicks, average position {row.get('position')}" + (f"; clicks {change:+.0f}% against the 4 weeks before" if isinstance(change, (int, float)) else "") + "."
                out.append(_item(f"Search performance: {row.get('title') or url}", said, url))
            titles = [t for r, t in open_findings if _ref(r or "") == ref][:LIST]
            if titles:
                out.append(_item(f"Open website checks on {url}", "Fix or cover these when this page is rewritten:\n" + "\n".join(f"- {t}" for t in titles), url))
    topic = _words(piece.title if piece else None) | _words(idea.title if idea else None)
    if topic:
        gaps = [t for (t,) in await session.execute(select(FindingRecord.title).join(AuditRecord, AuditRecord.id == FindingRecord.audit_id).where(AuditRecord.key == "ai_answers", FindingRecord.status == "open").limit(200)) if len(_words(t) & topic) >= 2][:5]
        if gaps:
            out.append(_item("AI answers that do not name Beacon on this topic", "The AI answers audit found these open gaps; answer them clearly in the piece:\n" + "\n".join(f"- {t}" for t in gaps)))
    return out
