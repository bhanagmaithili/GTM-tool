"""One-off import of the live blog articles as marketing assets (A3-4). Reads a CSV, plans create / skip-existing / refuse per row, and (only when asked) creates the assets.

An existing asset is matched by its normalised address (metrics_parse.normalise_url: lower case, no www, no query, no fragment, no trailing slash) and is SKIPPED: never changed, never
deleted. Assets are made with service.create, so the kind list, key rules and the tracked link (links.tracked_link) are the ones the Assets screen uses. Nothing is sent.
"""
from __future__ import annotations

import csv
import io
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_ads.parse import decode, parse_date
from gtm.modules.marketing_assets import metrics_parse as mp
from gtm.modules.marketing_assets import service
from gtm.modules.marketing_assets.links import tracked_link
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_assets.schemas import MarketingAssetWrite
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Problem

KIND = "article"
CHANNEL = "Blog articles"
STATUS = "posted"
CREATE, SKIP, REFUSE = "create", "skip-existing", "refuse"
REPORT_COLUMNS = ["line", "action", "url", "normalised_url", "title", "posted_at", "author", "topic", "asset_key", "tracked_link", "existing_asset", "reason"]

# Header variants (compared with everything but letters and digits removed), as the Import-a-list mapping accepts them.
ALIASES: dict[str, tuple[str, ...]] = {
    "url": ("url", "link", "address", "articleurl", "pageurl", "weburl", "liveurl", "permalink", "href", "postlink", "articlelink"),
    "title": ("title", "articletitle", "posttitle", "name", "headline", "pagetitle", "articlename"),
    "published": ("published", "publisheddate", "publishdate", "date", "datepublished", "postedat", "posteddate", "postdate", "livedate", "publishedon", "publishedat", "goneliveon"),
    "author": ("author", "authorname", "writer", "by", "postedby", "createdby"),
    "topic": ("topic", "keyword", "targetkeyword", "primarykeyword", "keywords", "topickeyword", "theme", "category"),
}
_LOOKUP = {alias: field for field, aliases in ALIASES.items() for alias in aliases}


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


@dataclass
class Row:
    line: int
    url: str
    title: str = ""
    published: str = ""
    author: str = ""
    topic: str = ""


@dataclass
class Parsed:
    rows: list[Row] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # whole-file problems (no header, no url column)


@dataclass
class Line:
    row: Row
    action: str
    reason: str = ""
    norm: str | None = None
    title: str = ""
    posted_at: datetime | None = None
    asset_key: str = ""
    tracked: str = ""
    existing: list[uuid.UUID] = field(default_factory=list)

    def report(self) -> dict[str, Any]:
        r = self.row
        return {"line": r.line, "action": self.action, "url": r.url, "normalised_url": self.norm or "", "title": self.title or r.title, "posted_at": self.posted_at.date().isoformat() if self.posted_at else "",
                "author": r.author, "topic": r.topic, "asset_key": self.asset_key, "tracked_link": self.tracked, "existing_asset": " ".join(str(i) for i in self.existing), "reason": self.reason}  # fmt: skip


def parse(data: bytes) -> Parsed:
    """Rows with a url column: the header is found in the first 40 lines, any delimiter, header variants accepted. Blank lines are dropped."""
    text = decode(data)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=mp._delimiter(text))
    out, header = Parsed(), None
    for raw in reader:
        if header is None:
            if reader.line_num > 40:
                break
            found: dict[int, str] = {}
            for i, cell in enumerate(raw):
                name = _LOOKUP.get(_norm(cell))
                if name and name not in found.values():
                    found[i] = name
            if "url" in found.values():
                header = found
            continue
        if not any(cell.strip() for cell in raw):
            continue
        values = {name: (raw[i].strip() if i < len(raw) else "") for i, name in header.items()}
        out.rows.append(Row(line=reader.line_num, url=values.get("url", ""), title=" ".join(values.get("title", "").split()), published=values.get("published", ""), author=" ".join(values.get("author", "").split()), topic=values.get("topic", "")))
    if header is None:
        out.problems.append("No header row with a url column (url, link, address, article url ...) in the first 40 lines.")
    return out


def _title_from(url: str) -> str:
    last = [p for p in re.split(r"/+", (mp.normalise_url(url) or "").split("/", 1)[-1]) if p]
    words = re.sub(r"[-_]+", " ", last[-1] if last else "").strip()
    return words[:1].upper() + words[1:] if words else ""


def _next_key(base: str, taken: set[str]) -> str:
    key, n = base, 2
    while key in taken:
        key, n = f"{base[:110]}-{n}", n + 1
    return key


async def build_plan(session: AsyncSession, rows: list[Row]) -> list[Line]:
    """One Line per row. Reads only."""
    existing: dict[str, list[uuid.UUID]] = {}
    for asset_id, url in (await session.execute(select(AssetRecord.id, AssetRecord.url).where(AssetRecord.url.is_not(None)))).all():
        if key := mp.normalise_url(url):
            existing.setdefault(key, []).append(asset_id)
    taken = set((await session.scalars(select(AssetRecord.asset_key))).all())
    first_seen: dict[str, int] = {}
    lines: list[Line] = []
    for row in rows:
        line = Line(row=row, action=CREATE, norm=mp.normalise_url(row.url))
        lines.append(line)
        if not row.url.strip():
            line.action, line.reason = REFUSE, "No url."
            continue
        if not row.url.strip().lower().startswith(("http://", "https://")) or line.norm is None:
            line.action, line.reason = REFUSE, "This is not a web address (it needs http:// or https:// and a host)."
            continue
        if line.norm in first_seen:
            line.action, line.reason = REFUSE, f"Duplicate of line {first_seen[line.norm]} in this file (same address once tidied)."
            continue
        first_seen[line.norm] = row.line
        if row.published:
            try:
                line.posted_at = datetime.combine(parse_date(row.published), datetime.min.time(), tzinfo=UTC)
            except ValueError:
                line.action, line.reason = REFUSE, f"The published date '{row.published}' is not a date. Fix it in the file."
                continue
        if line.norm in existing:
            line.action, line.existing = SKIP, existing[line.norm]
            line.reason = "An asset with this address already exists; left as it is."
            continue
        line.title = row.title or _title_from(row.url)
        if not line.title:
            line.action, line.reason = REFUSE, "No title, and none can be made from the address."
            continue
        if len(line.title) > 300:
            line.action, line.reason = REFUSE, "The title is longer than 300 characters."
            continue
        if not row.title:
            line.reason = "Title made from the address."
        base = service.slug(line.title)
        if not base:
            line.action, line.reason = REFUSE, "The title has no letters or numbers to make an asset key from."
            continue
        line.asset_key = _next_key(base, taken)
        taken.add(line.asset_key)
        link, _ = tracked_link(AssetRecord(asset_key=line.asset_key, kind=KIND, channel=CHANNEL, url=row.url.strip()))
        line.tracked = link or ""
    return lines


def counts(lines: list[Line]) -> dict[str, int]:
    return {a: sum(1 for ln in lines if ln.action == a) for a in (CREATE, SKIP, REFUSE)}


async def apply(session: AsyncSession, actor: Actor, lines: list[Line], journal: Any = None) -> dict[str, int]:
    """Create the assets of the CREATE lines through service.create (one commit each, so a stop part way leaves whole assets and a re-run skips them). A row the service refuses is turned into a
    REFUSE line with the reason; nothing existing is touched. journal.add(kind, table, id, **extra) is called per asset made."""
    for line in lines:
        if line.action != CREATE:
            continue
        try:
            body = MarketingAssetWrite(title=line.title, kind=KIND, url=line.row.url.strip(), channel=CHANNEL, author_name=line.row.author or None, status=STATUS, posted_at=line.posted_at)
            made = await service.create(session, actor, body)
        except Forbidden:
            raise  # the person running this may not add assets: stop, don't report every row
        except (Problem, ValidationError) as error:
            await session.rollback()
            line.action, line.reason = REFUSE, f"Not created: {getattr(error, 'detail', None) or error}"
            continue
        line.asset_key, line.existing = made.asset_key, [made.id]
        line.tracked = tracked_link(await service.get(session, made.id))[0] or ""
        if journal:
            journal.add("created", "marketing_assets", made.id, url=line.row.url.strip(), asset_key=made.asset_key)
    return counts(lines)


def write_report(lines: list[Line], handle) -> None:
    writer = csv.DictWriter(handle, REPORT_COLUMNS)
    writer.writeheader()
    writer.writerows(ln.report() for ln in lines)
