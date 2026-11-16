"""Import approved facts from a CSV (ID, customer, final wording, named/anonymised, source URL): check first, then apply the same file. Never overwrites or changes a fact that exists; nothing is sent."""
from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.client_facts import anonymise, service
from gtm.modules.client_facts.models import ClientFactEventRecord as Event
from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.client_facts.schemas import SOURCE_LINK
from gtm.modules.marketing.tables import companies
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.types import utc_now_naive

MAX_BYTES = 1_000_000
MAX_ROWS = 500
KINDS = {"number", "claim", "quote", "date", "other"}
# the heading each column may carry, compared in lower case without spaces or punctuation
HEADINGS = {
    "id": {"id", "factid", "ref", "reference", "statementid"},
    "customer": {"customer", "customername", "client", "account"},
    "claim": {"finalwording", "wording", "claim", "fact", "statement", "finalstatement"},
    "named": {"namedanonymised", "namedanonymized", "namedoranonymised", "named", "anonymised", "anonymized", "naming"},
    "source": {"sourceurl", "source", "sourcelink", "url"},
    "value": {"value", "figure", "number"},
    "kind": {"kind", "type"},
    "display": {"anonymisedname", "anonymizedname", "anonymiseddescription", "standsin", "displayname"},  # optional: what stands in for the customer when the row is anonymised
}
Action = Literal["create", "skip_exists", "skip_duplicate", "invalid"]


class FactImportRow(BaseModel):
    line: int = Field(description="The line in the file (the heading is line 1).")
    external_id: str | None
    customer: str
    resolved: Literal["account", "typed name", "unknown"] = Field(description="'account' when the name matches one account in the CRM, else it is kept as a typed name.")
    named: bool | None
    claim: str
    action: Action
    reason: str | None = None
    warning: str | None = None


class ImportResult(BaseModel):
    file_sha: str = Field(description="Send this back with the apply call: it proves the check was run on this same file.")
    applied: bool
    total: int
    create: int
    skip_exists: int
    skip_duplicate: int
    invalid: int
    rows: list[FactImportRow]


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
    header = next(reader, None) or []
    columns: dict[int, str] = {}
    for position, name in enumerate(header):
        for field, names in HEADINGS.items():
            if _key(name) in names and field not in columns.values():
                columns[position] = field
    missing = [label for field, label in (("customer", "customer"), ("claim", "final wording"), ("named", "named/anonymised")) if field not in columns.values()]
    if missing:
        raise Unprocessable("The file needs these columns: ID, customer, final wording, named/anonymised, source URL. Missing: " + ", ".join(missing) + ".")
    rows = [(line, {field: (cells[position].strip() if position < len(cells) else "") for position, field in columns.items()}) for line, cells in enumerate(reader, start=2) if any(c.strip() for c in cells)]
    if len(rows) > MAX_ROWS:
        raise Unprocessable(f"That file has {len(rows)} rows: import at most {MAX_ROWS} at a time.")
    if not rows:
        raise Unprocessable("That file has no rows under the heading.")
    return rows


def _named(text: str) -> bool | None:
    word = _key(text)
    if word in {"named", "yes", "true", "y"} or (word.startswith("named") and "anonym" not in word):
        return True
    if word.startswith("anonym") or word in {"no", "false", "n", "anon"}:
        return False
    return None


async def plan(session: AsyncSession, data: bytes) -> tuple[list[FactImportRow], list[dict]]:
    """Every row of the file with what would happen to it; the second list is the facts to create. Reads only."""
    rows = _read(data)
    existing = (await session.execute(select(Fact.external_id, Fact.claim, Fact.account_id, Fact.customer_name))).all()
    seen_ids = {r.external_id for r in existing if r.external_id}
    seen_words = {(" ".join(r.claim.lower().split()), str(r.account_id) if r.account_id else (r.customer_name or "").lower()) for r in existing}
    wanted = {r["customer"].lower() for _, r in rows if r.get("customer")}
    found: dict[str, list] = {}
    if wanted:
        for hit in (await session.execute(select(companies.c.id, companies.c.name).where(func.lower(companies.c.name).in_(wanted), companies.c.deleted_at.is_(None)))).all():
            found.setdefault(hit.name.lower(), []).append(hit)
    file_ids: set[str] = set()
    file_words: set[tuple[str, str]] = set()
    out: list[FactImportRow] = []
    to_create: list[dict] = []
    for line, row in rows:
        ext, customer, claim = row.get("id") or None, row.get("customer", ""), row.get("claim", "")
        base = {"line": line, "external_id": ext, "customer": customer, "claim": claim, "named": _named(row.get("named", ""))}
        hits = found.get(customer.lower(), [])
        resolved = "unknown" if not customer else "account" if len(hits) == 1 else "typed name"
        problem = (
            "No customer." if not customer else "No final wording." if not claim else f"The wording is {len(claim)} characters: the limit is 500." if len(claim) > 500
            else "Say named or anonymised." if base["named"] is None else f"More than one account is called “{customer}”: use the exact account name or ask for a typed name." if len(hits) > 1
            else "The source must be a link that starts with http:// or https://." if row.get("source") and not SOURCE_LINK.match(row["source"].strip()) else "The figure is longer than 200 characters." if len(row.get("value", "")) > 200
            else "The anonymised name still names the customer: describe them without the name." if base["named"] is False and anonymise.mentions(row.get("display", ""), anonymise.names_for(customer, *([hits[0].name] if hits else []))) else "The anonymised name is longer than 200 characters." if len(row.get("display", "")) > 200
            else f"“{row['kind']}” is not a kind (number, claim, quote, date, other)." if row.get("kind") and row["kind"].lower() not in KINDS else None
        )  # fmt: skip
        if problem or (ext and len(ext) > 60):
            out.append(FactImportRow(**base, resolved=resolved, action="invalid", reason=problem or "The ID is longer than 60 characters."))
            continue
        account = hits[0].id if len(hits) == 1 else None
        words = (" ".join(claim.lower().split()), str(account) if account else customer.lower())
        if (ext and ext in seen_ids) or words in seen_words:
            out.append(FactImportRow(**base, resolved=resolved, action="skip_exists", reason=f"Left as it is: a fact with the same {'ID' if ext and ext in seen_ids else 'wording for this customer'} is already recorded."))
            continue
        if (ext and ext in file_ids) or words in file_words:
            out.append(FactImportRow(**base, resolved=resolved, action="skip_duplicate", reason="Left out: an earlier row in this file has the same ID or the same wording for this customer."))
            continue
        warning = None
        if base["named"] is False and anonymise.mentions(claim + " " + row.get("value", ""), anonymise.names_for(customer, *([hits[0].name] if hits else []))):
            warning = "Anonymised, but the wording still names the customer: rewrite it before it can be approved."
        out.append(FactImportRow(**base, resolved=resolved, action="create", warning=warning))
        file_words.add(words)
        if ext:
            file_ids.add(ext)
        to_create.append({"_words": words, "external_id": ext, "account_id": account, "customer_name": None if account else customer, "named": base["named"], "anonymised_name": (row.get("display") or None) if base["named"] is False else None, "claim": claim, "value": row.get("value") or None, "source_url": (row.get("source") or "").strip() or None, "kind": (row.get("kind") or "claim").lower()})
    return out, to_create


def result(rows: list[FactImportRow], sha: str, applied: bool) -> ImportResult:
    count = lambda action: sum(1 for r in rows if r.action == action)  # noqa: E731
    return ImportResult(file_sha=sha, applied=applied, total=len(rows), create=count("create"), skip_exists=count("skip_exists"), skip_duplicate=count("skip_duplicate"), invalid=count("invalid"), rows=rows)


async def check(session: AsyncSession, actor: Actor, data: bytes) -> ImportResult:
    """The dry run: what would be created, left alone or refused. Nothing is written."""
    service.require_marketing(actor)
    rows, _ = await plan(session, data)
    return result(rows, hashlib.sha256(data).hexdigest(), False)


async def apply(session: AsyncSession, actor: Actor, data: bytes, confirm_sha: str) -> ImportResult:
    """Create the new facts as drafts (someone else approves them). Needs the file_sha from the check of this same file. A fact that exists is never changed."""
    service.require_marketing(actor)
    sha = hashlib.sha256(data).hexdigest()
    if confirm_sha != sha:
        raise Conflict("Check this file first: run the check on exactly this file and send back its file_sha.")
    rows, to_create = await plan(session, data)
    now = utc_now_naive()
    for item in to_create:
        fact = Fact(id=uuid.uuid4(), status="draft", created_by_id=actor.user_id, created_at=now, updated_at=now, **{k: v for k, v in item.items() if k != "_words"})
        session.add(fact)
        await session.flush()
        session.add(Event(fact_id=fact.id, kind="created", by_id=actor.user_id, body=f"imported from a CSV{f' (ID {fact.external_id})' if fact.external_id else ''}", created_at=now))
    await session.commit()
    return result(rows, sha, True)
