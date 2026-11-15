"""Helpers for the marketing backlog dry run: touch evidence, the sourcing.qualify payload, Studio's verdict file and the snapshot comparison. Pure, read-only."""
from __future__ import annotations

import csv
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.prospecting.sources import normalize_domain
from gtm.modules.sourcing import qualify

SYNCED = frozenset({"gmail_sync", "personal_email_sync"})


@dataclass
class Evidence:
    """An account's touches by type, before and after it was added: (count, latest); and the emails a mailbox sync filed."""
    before: dict[str, tuple[int, datetime]] = field(default_factory=dict)
    after: dict[str, tuple[int, datetime]] = field(default_factory=dict)
    synced: int = 0


def evidence_of(touches: list[tuple[uuid.UUID, str, datetime, str | None]], added: dict[uuid.UUID, datetime]) -> dict[uuid.UUID, Evidence]:
    """``touches``: (company id, type, when, source) of every touch on the accounts' people and deals; ``added``: when each account entered the cohort."""
    found: dict[uuid.UUID, Evidence] = {}
    for company_id, kind, at, source in touches:
        if company_id not in added or at is None:
            continue
        found_ = found.setdefault(company_id, Evidence())
        side = found_.after if at >= added[company_id] else found_.before
        count, latest = side.get(kind, (0, at))
        side[kind] = (count + 1, max(latest, at))
        if kind == "email" and (source or "").lower() in SYNCED:
            found_.synced += 1
    return found


def describe(side: dict[str, tuple[int, datetime]]) -> str:
    return "; ".join(f"{kind} {count} (latest {latest:%Y-%m-%d})" for kind, (count, latest) in sorted(side.items())) or "none"


def mailbox_state(row: Any | None, now: datetime | None = None) -> str:
    """Whether a user's connected Gmail syncs: from user_email_connections (is_active, last_error, last_sync_epoch). No row: no mailbox connected."""
    if row is None:
        return "none connected"
    if not row.is_active:
        return "connected but inactive"
    if row.last_error:
        return "connected, sync error"
    when = f", last sync {datetime.fromtimestamp(row.last_sync_epoch, UTC):%Y-%m-%d}" if row.last_sync_epoch else ", never synced"
    return "connected, syncing" + when


def qualifier_payload(rows: list[Any]) -> dict[str, Any]:
    """The sourcing.qualify slot's payload for the accounts in ``rows`` that have a real domain; the others are listed apart. Pure.
    signals: origin, channel and the titles of the people on it. past_context.lead: what is known of how it arrived."""
    accounts: dict[str, dict[str, Any]] = {}
    cannot: dict[str, dict[str, str]] = {}
    for row in rows:
        domain = normalize_domain(row.domain)
        if not domain or domain.endswith(UNRESOLVED_DOMAIN_SUFFIX):
            cannot.setdefault(row.account, {"company_name": row.account, "reason": "cannot be qualified: the account has no domain"})
            continue
        item = accounts.setdefault(domain, {"domain": domain, "company_name": row.account, "signals": ["origin: marketing"], "past_context": {
            "lead": {"source": "marketing", "channel": row.channel, "added_at": row.added_at, "sdr_or_owner": row.sdr_or_owner, "touches_before_added": row.touches_before_added}}})  # fmt: skip
        for signal in ([f"channel: {row.channel}"] if row.channel else []) + ([f"title: {row.title}"] if row.title else []):
            if signal not in item["signals"]:
                item["signals"].append(signal)
    return {"run_type": qualify.RUN_TYPE, "batch_size": qualify.BATCH, "accounts": list(accounts.values()), "cannot_be_qualified": list(cannot.values())}


def _canonical_verdict(value: Any) -> str:
    wanted = str(value or "").strip().lower().replace("_", " ").replace("-", " ")
    return next((name for name in ("Target", "Needs review", "Non-target") if name.lower().replace("-", " ") == wanted), str(value or "").strip())


def read_verdicts(path: str) -> dict[str, dict[str, str]]:
    """The Studio run's answers by domain, from JSON (a list, or {accounts, others}) or CSV with domain, verdict, reason, tier."""
    if path.lower().endswith(".csv"):
        with open(path, newline="") as handle:
            items: list[Any] = list(csv.DictReader(handle))
    else:
        with open(path) as handle:
            data = json.load(handle)
        items = data if isinstance(data, list) else [*(data.get("accounts") or []), *(data.get("others") or [])]
    found: dict[str, dict[str, str]] = {}
    for item in items:
        if domain := normalize_domain(str(item.get("domain") or "")):
            found[domain] = {"verdict": _canonical_verdict(item.get("verdict")), "reason": str(item.get("reason") or ""), "tier": str(item.get("tier") or "")}
    return found


def read_xlsx_accounts(path: str) -> list[str]:
    """The account names in the first sheet's "Account" column of Data's snapshot (read-only; the file is never changed)."""
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True)
    try:
        lines = book.worksheets[0].iter_rows(values_only=True)
        header = [str(cell or "").strip().lower() for cell in next(lines)]
        at = header.index("account")
        return [str(line[at]).strip() for line in lines if line and line[at]]
    finally:
        book.close()


def compare(rows: list[Any], expected: list[str]) -> dict[str, Any]:
    """Whether the accounts in ``rows`` are the same as ``expected`` (by name, case-insensitive: the snapshot has no ids)."""
    ours = {row.account.strip().lower(): row.account for row in rows}
    theirs = {name.strip().lower(): name for name in expected}
    return {
        "ours": len(ours), "expected": len(theirs), "matches": ours.keys() == theirs.keys(),
        "only_in_tool": sorted(ours[key] for key in ours.keys() - theirs.keys()), "only_in_xlsx": sorted(theirs[key] for key in theirs.keys() - ours.keys()),
    }  # fmt: skip
