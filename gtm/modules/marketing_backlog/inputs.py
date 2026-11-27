"""What the CRM gives the Marketing agent's idea slot (X-8), read-only: the approved facts it may use, and the call mentions. An input the CRM has no source for yet is an empty list, never invented.

Privacy (Rakesh, 17 Nov): call mentions carry themes, the account, the competitor and the question that was asked; ``quote_excerpt`` is present and always empty until he asks for quotes, so
what prospects said stays in the CRM. Partner calls are read too: each mention says whether it was a ``sales`` or a ``partner`` call. An anonymised fact is only ever a stand-in name.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.client_facts import anonymise
from gtm.modules.client_facts import service as fact_rules
from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.marketing.tables import companies

MAX_FACTS = 40
# A call row says which kind of call it was; anything else counts as a sales call. A lookup, not a workspace test.
_CALL_KINDS: dict[str, Literal["sales", "partner"]] = {"sales": "sales", "partner": "partner"}
EMPTY_INPUTS = ("ai_answer_gaps", "deal_notes", "ad_performance", "social_trends", "community_threads", "competitor_claims")  # no CRM source yet: sent as empty lists


def mention(*, day: date, account: str | None, kind: Literal["sales", "partner"], topic: str | None, competitor: str | None, question: str | None) -> dict[str, Any]:
    """One call mention in the shape the slot reads. The quote is never sent: ``quote_excerpt`` stays an empty string."""
    return {"date": day.isoformat(), "account": account, "kind": kind, "topic": topic, "competitor": competitor, "question": question, "quote_excerpt": ""}


MENTION_DAYS = 90
_MENTION_MODULES = ("gtm.modules.call_mentions",)  # the Pipeline session's module (branch claude/call-mentions): ``from gtm.modules.call_mentions import mentions_for_window``


def _find_mentions_for_window():
    """The Pipeline session's reader, found by name so this file never fails to import without it: ``async def mentions_for_window(session, days) -> [{date, account, account_id, kind, topic, competitor,
    question, quote_excerpt}]``, one row per meeting. Only the account NAME is kept (no id), and the quote is dropped. None while the module does not exist."""
    import importlib

    for name in _MENTION_MODULES:
        try:
            reader = getattr(importlib.import_module(name), "mentions_for_window", None)
        except Exception:  # noqa: BLE001 - a missing or broken module means no mentions, never a failed request
            continue
        if callable(reader):
            return reader
    return None


async def call_mentions(session: AsyncSession, days: int = MENTION_DAYS) -> list[dict[str, Any]]:
    """Themes from sales AND partner calls, read-only, from the Pipeline session's ``mentions_for_window(session, days)`` when it exists; an empty list when it does not (or fails). Each row is shaped
    here with ``mention`` (kind sales unless the row says partner) and nowhere else, so ``quote_excerpt`` is always an empty string whatever the reader returns."""
    reader = _find_mentions_for_window()
    if reader is None:
        return []
    try:
        rows = await reader(session, days)
    except Exception:  # noqa: BLE001
        return []
    out: list[dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        when = row.get("date") or row.get("day")
        day = when if isinstance(when, date) else (date.fromisoformat(str(when)[:10]) if when else None)
        if day is None:
            continue
        kind = _CALL_KINDS.get(str(row.get("kind") or "").lower(), "sales")
        out.append(mention(day=day, account=row.get("account"), kind=kind, topic=row.get("topic"), competitor=row.get("competitor"), question=row.get("question")))
    return out


_SEARCH_MODULE = "gtm.modules.google_sync.search_rows"  # the Pipeline session's reader: ``search_rows(session, weeks, ...)`` and ``has_search_data(session)``


def _find_search(name: str):
    import importlib

    try:
        reader = getattr(importlib.import_module(_SEARCH_MODULE), name, None)
    except Exception:  # noqa: BLE001 - a missing or broken module means no rows, never a failed request
        return None
    return reader if callable(reader) else None


async def search_rows(session: AsyncSession) -> list[dict[str, Any]]:
    """Our own pages' Search Console clicks and impressions, the last 4 weeks against the 4 before. [] when there is no data or the reader is missing."""
    reader = _find_search("search_rows")
    if reader is None:
        return []
    try:
        rows = await reader(session)
    except Exception:  # noqa: BLE001
        return []
    return [r for r in rows or [] if isinstance(r, dict)]


async def has_search_data(session: AsyncSession) -> bool:
    reader = _find_search("has_search_data")
    if reader is None:
        return False
    try:
        return bool(await reader(session))
    except Exception:  # noqa: BLE001
        return False


async def approved_facts(session: AsyncSession, limit: int = MAX_FACTS) -> list[dict[str, Any]]:
    """Approved, unexpired facts, newest first, in Studio's shape ``{id, client, statement, anonymised}``. An anonymised fact shows the stand-in name and its statement is scrubbed of the customer's name."""
    rows = [f for f in (await session.scalars(select(Fact).where(Fact.status == "approved").order_by(Fact.updated_at.desc(), Fact.id).limit(limit * 2))).all() if fact_rules.usable(f)][:limit]
    ids = {f.account_id for f in rows if f.account_id}
    accounts = {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_(ids)))).all()} if ids else {}
    out = []
    for f in rows:
        shown = accounts.get(f.account_id) or f.customer_name or anonymise.GENERIC
        text = f.claim + (f" ({f.value})" if f.value else "")
        if f.named:
            out.append({"id": str(f.id), "client": shown, "statement": text, "anonymised": False})
        else:
            out.append({"id": str(f.id), "client": anonymise.GENERIC, "statement": anonymise.scrub(text, anonymise.names_for(accounts.get(f.account_id), f.customer_name)) or "", "anonymised": True})
    return out


async def hidden_names(session: AsyncSession) -> list[str]:
    """Every way of writing the name of a customer whose fact is anonymised (account name and customer name), so nothing sent to Studio can show one."""
    rows = (await session.scalars(select(Fact).where(Fact.named.is_(False)))).all()
    ids = {f.account_id for f in rows if f.account_id}
    accounts = {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_(ids)))).all()} if ids else {}
    return list(dict.fromkeys(n for f in rows for n in anonymise.names_for(accounts.get(f.account_id), f.customer_name)))


MAX_TITLES = 120
GAP_MIN_IMPRESSIONS, GAP_MIN_POSITION = 50, 5.0  # a page people see but that sits below the first five results


async def published_titles(session: AsyncSession, rows: list[dict[str, Any]] | None = None) -> list[str]:
    """The titles already live, as plain strings so the agent does not repeat them: posted pieces, the site's articles and pages the CRM knows by address (the whole blog, not only the few it links to), and the titles of pages that have search data. Newest first, at most 120."""
    from gtm.modules.content.models import ContentPieceRecord as Piece
    from gtm.modules.marketing_assets.models import AssetRecord

    titles = list((await session.scalars(select(Piece.title).where(Piece.status == "posted").order_by(Piece.updated_at.desc()).limit(MAX_TITLES))).all())
    titles += list((await session.scalars(select(AssetRecord.title).where(AssetRecord.kind.in_(("article", "page")), AssetRecord.url.is_not(None), AssetRecord.title.is_not(None)).order_by(func.coalesce(AssetRecord.posted_at, AssetRecord.created_at).desc()).limit(MAX_TITLES))).all())
    titles += [str(r["title"]) for r in rows or [] if r.get("title")]
    return list(dict.fromkeys(t.strip() for t in titles if t and t.strip()))[:MAX_TITLES]


def search_gaps(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pages with many impressions but a low position, as Studio's ``{query, impressions, position, url}``. ``query`` is the page title (the CRM has page rows, not search terms)."""
    out = []
    for r in rows:
        try:
            shown, position = float(r.get("impressions") or 0), float(r.get("position") or 0)
        except (TypeError, ValueError):
            continue
        if shown >= GAP_MIN_IMPRESSIONS and position > GAP_MIN_POSITION:
            out.append({"query": str(r.get("title") or r.get("url") or "")[:200], "impressions": int(shown), "position": round(position, 1), "url": r.get("url")})
    return sorted(out, key=lambda g: -g["impressions"])[:20]


async def claim_competitors(session: AsyncSession) -> list[str]:
    """The competitor names in the claims library (not retired), so a call that mentions one is matched. Registered with the call-mentions reader below when that module exists."""
    from gtm.modules.competitor_claims.models import CompetitorClaimRecord as Claim

    return [name for name in (await session.scalars(select(Claim.competitor).where(Claim.status != "retired").distinct())).all() if name]


def _register_competitors() -> None:
    try:
        from gtm.modules.call_mentions import competitors

        competitors.register(claim_competitors)
    except Exception:  # noqa: BLE001 - no call-mentions module yet: nothing to register
        return


_register_competitors()
