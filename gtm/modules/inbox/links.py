"""Where an inbox item opens (R2.1: every bell kind opens something useful).

The order: the record the payload names (deal, prospect, account, meeting), a few kind-specific places (a brief's meeting,
MEDDPICC's tab, the people a pause was sent back for), a safe ``url`` / ``href`` the producer wrote, an id the payload carries
(an event), then, for rows written before a producer carried a link, a page or record worked out from the kind and the row's
dedupe key. Nothing here opens an address that leaves the CRM: only a path that starts with one slash, or an address on the
CRM's own host (reduced to its path).
"""
from __future__ import annotations

import re
import uuid
from collections import defaultdict
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import String, column, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import piece_link
from gtm.modules.dealcycle.vocabulary import BELL_BRIEF
from gtm.platform import workspace
from gtm.platform.config import get_settings

SUGGEST_DEAL = "meeting_booked_suggest_deal"
PAUSE_SENT_BACK = "pause_sent_back"
MOVED_SIDE = "account_moved_side"
REVIEW_SEND = "/review-send"
MAX_PEOPLE = 50  # a sent-back batch is a handful; the link stays short
# Ids a payload can carry that name a page of their own (the record keys are in service.RECORD_KEYS).
CYCLE_TAB = frozenset({"deal_cycle_reminder", "deal_notes_missing", "meeting_follow_up_missing"})
PATH_KEYS = (("event_id", "/events/"),)
# Rows written before the producer carried a link: the kind's own page.
KIND_PAGES: dict[str, str] = {
    "ownership_health": "/ownership-health",  # gtm/modules/ownershiphealth/job.py: the list the message names
    "outreach_inbox_resumed": "/settings/inboxes",  # gtm/modules/outreach/inbox_health.py
    "outreach_from_refused": "/settings/inboxes",  # gtm/modules/outreach/alias_send.py: the alias that was refused
    "watchtower_download": "/settings/agents",  # gtm/modules/linkedin_send/card.py: Settings → Agents & Workflows → LinkedIn sending
    "linkedin_not_found": REVIEW_SEND,  # gtm/modules/linkedin_send/verify.py: the step is back with the rep
    "sourcing_assigned": "/accounts",  # app/tasks/sourcing.py writes company_id + url; a row without either opens the Accounts list
    "review_action": "/my-day",  # the weekly review's action item is a task on its owner's My Day
}
# Marketing's bell kinds: the page, and the payload key that names the exact piece or task they open (_from_kind).
MARKETING_PAGES: dict[str, tuple[str, str, str]] = {
    "theme_needed": ("/marketing/my-day", "task_id", "task"),
}
# The same kind written in another workspace (a Marketing channel review's action items are on Marketing's My Day).
WORKSPACE_PAGES: dict[tuple[str, str], str] = {("review_action", "marketing"): "/marketing/my-day"}
# Counts of records added link to the list they were added to (the payload's ``kind``).
ADDED_LISTS = {"prospects": "/prospects", "accounts": "/accounts"}
# Old rows with no company in the payload still carry it in their dedupe key: prefix, then the company id.
DEDUPE_ACCOUNTS = {"account_moved_side": "account-left-partnerships:", "meeting_no_ae": "no-ae-post:"}
# The partner workspace's own versions of the Sales pages it mirrors (the frontend's MIRRORED list): a Partnerships row opens these, never the Sales route.
PARTNER_MIRRORED = ("/deals", "/meetings", "/prospects", "/review-send")
# Addresses old stored rows still carry, mapped to where the same thing lives now (the My Day frontend's bellTarget does the same).
UNASSIGNED_LEADS = "/accounts?origin=marketing&mine=0&ae=__unassigned__&sdr=__unassigned__"
OLD_URLS: dict[str, str] = {"/marketing-dashboard?view=unassigned": UNASSIGNED_LEADS, "/marketing-inbound/inbox": "/marketing-inbound"}
OLD_URLS_BY_KIND: dict[tuple[str, str], str] = {("lead_pickup_overdue", "/marketing-dashboard"): UNASSIGNED_LEADS}
_ADDED_TITLE = re.compile(r"^\d+ (prospects|accounts) added", re.I)
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)

_pauses = table("campaign_pause", column("id", UUID), column("batch_id", UUID), column("contact_id", UUID), column("review_status", String))


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


def safe_path(value: Any) -> str | None:
    """A path inside the CRM, or None. A path starts with one slash; the CRM's own address is cut down to its path."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.startswith(("http://", "https://")):
        mine, theirs = urlsplit(get_settings().frontend_url), urlsplit(text)
        if not mine.netloc or theirs.netloc.lower() != mine.netloc.lower():
            return None
        text = theirs.path + (f"?{theirs.query}" if theirs.query else "") + (f"#{theirs.fragment}" if theirs.fragment else "")
    if not text.startswith("/") or text.startswith("//") or "\\" in text or any(ord(c) < 32 for c in text):
        return None
    return text


def payload_path(payload: dict[str, Any]) -> str | None:
    return safe_path(payload.get("url")) or safe_path(payload.get("href"))


def people_in(payload: dict[str, Any]) -> list[str]:
    found = payload.get("contact_ids")
    return [str(one) for one in found if _uuid(one)][:MAX_PEOPLE] if isinstance(found, list) else []


async def sent_back_people(session: AsyncSession, rows: Iterable[Any]) -> dict[uuid.UUID, list[str]]:
    """Pause-sent-back rows written before they carried the people: who each batch held, found by its batch id. Row id to contact ids."""
    wanted: dict[uuid.UUID, uuid.UUID] = {}
    for row in rows:
        payload = row.action_payload if isinstance(row.action_payload, dict) else {}
        if row.type == PAUSE_SENT_BACK and not people_in(payload) and (batch := _uuid(payload.get("batch_id"))):
            wanted[row.id] = batch
    if not wanted:
        return {}
    found = (await session.execute(select(_pauses.c.batch_id, _pauses.c.id, _pauses.c.contact_id).where(or_(_pauses.c.batch_id.in_(set(wanted.values())), _pauses.c.id.in_(set(wanted.values())))))).all()
    by_batch: dict[uuid.UUID, list[str]] = defaultdict(list)
    for batch_id, pause_id, contact_id in found:
        by_batch[batch_id or pause_id].append(str(contact_id))
    return {row_id: list(dict.fromkeys(by_batch.get(batch, [])))[:MAX_PEOPLE] for row_id, batch in wanted.items()}


def _partnerships(side: Any) -> bool:
    return side in {workspace.PARTNER}


def moved_side_link(row: Any, payload: dict[str, Any]) -> str | None:
    """An account moved between Sales and Partnerships (sourcing/move_sides.py). Which door the recipient can use:

    - Moved to Sales (the only move that rings the bell today, the payload's ``to_side`` when a producer writes it, else read from the
      dedupe key): the partner row is closed ("Moved to Sales"), so /partners/accounts/<id> does not load for anyone. The recipient, in
      Partnerships or Sales, opens the Sales account page, which the record API and the /accounts/<id> route leave open to every signed-in user.
    - Moved to Partnerships: a recipient in Partnerships opens the partner account; a recipient in Sales opens the account page.
    """
    text = payload_path(payload) or ""
    key = getattr(row, "dedup_key", None) or ""
    found = _uuid(payload.get("company_id")) or (_UUID.search(text) if "/accounts/" in text else None) or (_UUID.match(key[len(DEDUPE_ACCOUNTS[MOVED_SIDE]):]) if key.startswith(DEDUPE_ACCOUNTS[MOVED_SIDE]) else None)
    if found is None:
        return None
    account = found if isinstance(found, uuid.UUID) else found.group(0)
    to_side = payload.get("to_side") or ("sales" if key.startswith(DEDUPE_ACCOUNTS[MOVED_SIDE]) or not payload.get("to_side") else None)
    if _partnerships(to_side) and _partnerships(getattr(row, "workspace", None)):
        return f"/partners/accounts/{account}"
    return f"/accounts/{account}"


def link_for(row: Any, ref: tuple[str, uuid.UUID, str] | None, people: list[str] | None = None) -> str | None:
    """The path the row opens, or None when there is nothing to open (the row then says so)."""
    path = _resolve(row, ref, people)
    if path is None:
        return None
    path = OLD_URLS_BY_KIND.get((row.type, path)) or OLD_URLS.get(path, path)
    # A Partnerships row (a partner deal's bell) opens the partner version of a mirrored page.
    if _partnerships(getattr(row, "workspace", None)) and any(path.split("?")[0] == root or path.startswith(f"{root}/") or path.startswith(f"{root}?") for root in PARTNER_MIRRORED):
        return f"/partners{path}"
    return path


def _resolve(row: Any, ref: tuple[str, uuid.UUID, str] | None, people: list[str] | None) -> str | None:
    payload = row.action_payload if isinstance(row.action_payload, dict) else {}
    if row.type == MOVED_SIDE and (moved := moved_side_link(row, payload)):
        return moved
    # A suggested deal opens the person who replied; its Create deal button is the action.
    if row.type == SUGGEST_DEAL:
        return f"/prospects/{contact}" if (contact := _uuid(payload.get("contact_id"))) else None
    # A brief is filed under its deal, and opens on the meeting it's for.
    if row.type == BELL_BRIEF and (meeting := _uuid(payload.get("meeting_id"))):
        return f"/meetings/{meeting}"
    if row.type == "meddpicc_pending" and ref is not None:
        return f"{ref[2]}{ref[1]}?tab=meddpicc&pending=1"
    if row.type in ("meddpicc_behind", "meddpicc_request", "meddpicc_request_answered") and ref is not None:
        return f"{ref[2]}{ref[1]}?tab=meddpicc"
    # Annie sent a pause back: Review & send, narrowed to the people it was for. A hold with no people opens its account (below).
    if row.type == PAUSE_SENT_BACK and ref is None:
        ids = people_in(payload) or people or []
        return f"{REVIEW_SEND}?people={','.join(ids)}" if ids else (payload_path(payload) or REVIEW_SEND)
    # The deal's cycle reminders open its Deal cycle tab, as My day's own deal rows do (R5.1).
    if row.type in CYCLE_TAB and ref is not None and ref[0] == "deal":
        return f"{ref[2]}{ref[1]}?tab=cycle"
    if ref is not None:
        return f"{ref[2]}{ref[1]}"
    if path := payload_path(payload):
        return path
    for key, prefix in PATH_KEYS:
        if record_id := _uuid(payload.get(key)):
            return f"{prefix}{record_id}"
    if row.type == "records_added":
        added = payload.get("kind") or (m.group(1).lower() if (m := _ADDED_TITLE.match(getattr(row, "title", None) or "")) else None)
        if added in ADDED_LISTS:
            return ADDED_LISTS[added]
    return _from_kind(row)


def _from_kind(row: Any) -> str | None:
    side = getattr(row, "workspace", None)
    if row.type in piece_link.BELL_STATUS:  # a piece's bell opens by what the piece is waiting for (content/piece_link.py, the one rule)
        payload = row.action_payload if isinstance(row.action_payload, dict) else {}
        return piece_link.bell_path(row.type, found) if (found := _uuid(payload.get("piece_id"))) else piece_link.PIECES + "?tab=review"
    if row.type in MARKETING_PAGES:
        page, key, param = MARKETING_PAGES[row.type]
        payload = row.action_payload if isinstance(row.action_payload, dict) else {}
        return f"{page}?{param}={found}" if (found := _uuid(payload.get(key))) else page
    if (row.type, side) in WORKSPACE_PAGES:
        return WORKSPACE_PAGES[(row.type, side)]
    if (prefix := DEDUPE_ACCOUNTS.get(row.type)) and (key := getattr(row, "dedup_key", None) or "").startswith(prefix):
        if found := _UUID.match(key[len(prefix):]):
            return f"/accounts/{found.group(0)}"
    return KIND_PAGES.get(row.type)
