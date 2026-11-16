"""Import competitor claims from a CSV (ID, competitor, claim, source URL, date seen, expires): check first, then apply the same file. Never overwrites or changes a claim that exists; nothing is sent."""
from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.competitor_claims import service
from gtm.modules.competitor_claims.models import CompetitorClaimEventRecord as Event
from gtm.modules.competitor_claims.models import CompetitorClaimRecord as Claim
from gtm.modules.competitor_claims.schemas import SOURCE_LINK
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.types import utc_now_naive

MAX_BYTES = 1_000_000
MAX_ROWS = 500
# the heading each column may carry, compared in lower case without spaces or punctuation
HEADINGS = {
    "id": {"id", "claimid", "ref", "reference", "statementid"},
    "competitor": {"competitor", "competitorname", "company", "rival"},
    "claim": {"claim", "finalwording", "wording", "statement", "finalstatement"},
    "source": {"sourceurl", "source", "sourcelink", "url"},
    "seen": {"dateseen", "seen", "seenon", "datechecked", "checked"},
    "expires": {"expires", "expireson", "expiry", "enddate", "endson"},
    "evidence": {"evidence", "note", "notes", "whatthepageshowed"},
}
Action = Literal["create", "skip_exists", "skip_duplicate", "invalid"]


class ClaimImportRow(BaseModel):
    line: int = Field(description="The line in the file (the heading is line 1).")
    external_id: str | None
    competitor: str
    claim: str
    action: Action
    reason: str | None = None
    warning: str | None = None


class ClaimImportResult(BaseModel):
    file_sha: str = Field(description="Send this back with the apply call: it proves the check was run on this same file.")
    applied: bool
    total: int
    create: int
    skip_exists: int
    skip_duplicate: int
    invalid: int
    rows: list[ClaimImportRow]


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _read(data: bytes) -> list[tuple[int, dict[str, str]]]:
    if len(data) > MAX_BYTES:
        raise Unprocessable("That file is too big: keep it under 1 MB.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise Unprocessable("That file isn't UTF-8 text: save it as a CSV (UTF-8) and try again.") from error
    reader = csv.reader(io.StringIO(text))
    columns: dict[int, str] = {}
    for position, name in enumerate(next(reader, None) or []):
        for field, names in HEADINGS.items():
            if _key(name) in names and field not in columns.values():
                columns[position] = field
    missing = [label for field, label in (("competitor", "competitor"), ("claim", "claim")) if field not in columns.values()]
    if missing:
        raise Unprocessable("The file needs these columns: ID, competitor, claim, source URL, date seen, expires. Missing: " + ", ".join(missing) + ".")
    rows = [(line, {field: (cells[position].strip() if position < len(cells) else "") for position, field in columns.items()}) for line, cells in enumerate(reader, start=2) if any(c.strip() for c in cells)]
    if len(rows) > MAX_ROWS:
        raise Unprocessable(f"That file has {len(rows)} rows: import at most {MAX_ROWS} at a time.")
    if not rows:
        raise Unprocessable("That file has no rows under the heading.")
    return rows


def _day(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _words(text: str) -> str:
    return " ".join(text.lower().split())


async def plan(session: AsyncSession, data: bytes) -> tuple[list[ClaimImportRow], list[dict]]:
    """Every row of the file with what would happen to it; the second list is the claims to create. Reads only."""
    rows = _read(data)
    existing = (await session.execute(select(Claim.external_id, Claim.competitor, Claim.claim, Claim.status))).all()
    seen_ids = {r.external_id.lower() for r in existing if r.external_id}  # IDs are compared without regard to case
    seen_words = {(_words(r.competitor), _words(r.claim)) for r in existing if r.status != "retired"}  # a retired claim is replaced by a new one, so it does not block the same wording
    file_ids: set[str] = set()
    file_words: set[tuple[str, str]] = set()
    out: list[ClaimImportRow] = []
    to_create: list[dict] = []
    for line, row in rows:
        ext, competitor, claim = row.get("id") or None, row.get("competitor", ""), row.get("claim", "")
        base = {"line": line, "external_id": ext, "competitor": competitor, "claim": claim}
        seen, expires = (_day(row["seen"]) if row.get("seen") else service.today()), (_day(row["expires"]) if row.get("expires") else None)
        problem = (
            "No competitor." if not competitor else "The competitor name is longer than 200 characters." if len(competitor) > 200 else "No claim wording." if not claim
            else f"The claim is {len(claim)} characters: the limit is 500." if len(claim) > 500 else "The source must be a link (https://…)." if row.get("source") and not SOURCE_LINK.match(row["source"].strip())
            else "The date seen isn't a date: write it as 2026-11-17." if seen is None else "The expiry isn't a date: write it as 2027-05-17." if row.get("expires") and expires is None
            else "The end date is before the day it was seen." if expires and seen and expires < seen
            else "The ID is longer than 60 characters." if ext and len(ext) > 60 else None
        )  # fmt: skip
        if problem:
            out.append(ClaimImportRow(**base, action="invalid", reason=problem))
            continue
        words = (_words(competitor), _words(claim))
        if (ext and ext.lower() in seen_ids) or words in seen_words:
            out.append(ClaimImportRow(**base, action="skip_exists", reason=f"Left as it is: a claim with the same {'ID' if ext and ext.lower() in seen_ids else 'wording for this competitor'} is already recorded."))
            continue
        if (ext and ext.lower() in file_ids) or words in file_words:
            out.append(ClaimImportRow(**base, action="skip_duplicate", reason="Left out: an earlier row in this file has the same ID or the same wording for this competitor."))
            continue
        end = expires or service.six_months_after(seen)
        out.append(ClaimImportRow(**base, action="create", warning="The end date has already passed: change it before this can be approved." if end < service.today() else None))
        file_words.add(words)
        if ext:
            file_ids.add(ext.lower())
        to_create.append({"external_id": ext, "competitor": competitor, "claim": claim, "source_url": (row.get("source") or "").strip() or None, "evidence": row.get("evidence") or None, "seen_on": seen, "expires_on": end})
    return out, to_create


def result(rows: list[ClaimImportRow], sha: str, applied: bool) -> ClaimImportResult:
    count = lambda action: sum(1 for r in rows if r.action == action)  # noqa: E731
    return ClaimImportResult(file_sha=sha, applied=applied, total=len(rows), create=count("create"), skip_exists=count("skip_exists"), skip_duplicate=count("skip_duplicate"), invalid=count("invalid"), rows=rows)


async def check(session: AsyncSession, actor: Actor, data: bytes) -> ClaimImportResult:
    """The dry run: what would be created, left alone or refused. Nothing is written."""
    service.require_marketing(actor)
    rows, _ = await plan(session, data)
    return result(rows, hashlib.sha256(data).hexdigest(), False)


async def apply(session: AsyncSession, actor: Actor, data: bytes, confirm_sha: str) -> ClaimImportResult:
    """Create the new claims as drafts (the product reviewer or an admin approves them). Needs the file_sha from the check of this same file. A claim that exists is never changed."""
    service.require_marketing(actor)
    sha = hashlib.sha256(data).hexdigest()
    if confirm_sha != sha:
        raise Conflict("Check this file first: run the check on exactly this file and send back its file_sha.")
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('competitor_claims_import'))"))  # two submits of the same file run one after the other, so the second sees what the first made
    rows, to_create = await plan(session, data)
    now = utc_now_naive()
    for item in to_create:
        claim = Claim(id=uuid.uuid4(), status="draft", created_by_id=actor.user_id, created_at=now, updated_at=now, **item)
        session.add(claim)
        await session.flush()
        session.add(Event(claim_id=claim.id, kind="created", by_id=actor.user_id, body=f"imported from a CSV{f' (ID {claim.external_id})' if claim.external_id else ''}", created_at=now))
    await session.commit()
    return result(rows, sha, True)
