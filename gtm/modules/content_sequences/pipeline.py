"""The Marketing Content Pipeline workflow (S2), called like marketing.qualify: a Studio slot of kind workflow, started through its own webhook (the sealed address Rakesh pastes in Settings).

Studio's answer (it reaches the CRM only as the run's result, never by itself) is ONE JSON string: {workflow, crm_run_id, status succeeded|partial|failed, draft_agent, brief{}, draft{}, check{},
package{}, errors[]}; each part is the parsed JSON of that step's agent, or its raw text. Nothing here posts or sends.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy import permissions as permission_rules
from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.modules.client_facts import service as fact_rules
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing.tables import companies

PARTS = ("brief", "draft", "check", "package")
WRAPPERS = ("data", "output", "result", "text", "answer")


BRIEF_KEYS = ("request_id", "channel", "motion", "persona", "tier", "due_hint", "requested_by", "notes")  # what the Marketing Brief agent refuses to start without


async def payload(session: AsyncSession, piece: Piece | None, *, asset_type: str, channel: str | None, program: str | None, theme: str | None, request_id: str = "", due_hint: str = "", requested_by: str = "", notes: str | None = None) -> dict[str, Any]:
    """The flattened input the pipeline's Start step reads (crm_run_id is added by the sender, on every call). Only approved facts and permissions that are still in force go in.

    The brief agent's eight required inputs are always present, inside ``request`` and at the top level: an empty string where the CRM has no value (never left out). ``motion`` is the Marketing
    program, ``persona`` has no source in the CRM yet, and ``tier`` is the account's ABM tier when the account has one."""
    accounts: list[dict[str, Any]] = []
    facts: list[dict[str, Any]] = []
    permissions: list[dict[str, Any]] = []
    tier = ""
    if piece is not None and piece.account_id is not None:
        name = await session.scalar(select(companies.c.name).where(companies.c.id == piece.account_id))
        accounts = [{"id": str(piece.account_id), "name": name}]
        tier_column = companies.c.get("abm_tier")
        tier = str(await session.scalar(select(tier_column).where(companies.c.id == piece.account_id)) or "") if tier_column is not None else ""
        facts = [f.model_dump(mode="json") for f in await fact_rules.for_studio(session, piece.account_id, True)]
        found = (await session.scalars(select(Permission).where(Permission.account_id == piece.account_id))).all()
        permissions = [{"kind": p.kind, "status": permission_rules.effective(p), "scope": p.scope, "expires_on": p.expires_on.isoformat() if p.expires_on else None} for p in found]
    brief = {"request_id": request_id, "channel": channel or "", "motion": program or "", "persona": "", "tier": tier, "due_hint": due_hint, "requested_by": requested_by, "notes": notes or ""}
    return {
        "request": {"asset_type": asset_type, "channel": channel, "program": program, "theme": theme, "title": piece.title if piece else None, **brief}, **brief, "format": asset_type, "cluster": program,
        "accounts": accounts, "event": None, "source_library": [], "approved_facts": facts, "client_permissions": permissions, "registry_overlap": [], "brief_rework": None,
    }  # fmt: skip


def answer(output: Any) -> dict[str, Any] | None:
    """The pipeline's answer as a dict, whatever way it arrived (the JSON string itself, or wrapped in data/output/result); None when it can't be read."""
    for _ in range(3):
        if isinstance(output, str):
            try:
                output = json.loads(output)
            except ValueError:
                return None
        if isinstance(output, dict) and "status" not in output and not any(part in output for part in PARTS):
            wrapped = next((output[key] for key in WRAPPERS if key in output), None)
            if wrapped is None:
                return None
            output = wrapped
            continue
        break
    return output if isinstance(output, dict) else None


def _words(value: Any) -> str:
    return value.strip() if isinstance(value, str) else json.dumps(value, default=str) if value else ""


def failure(found: dict[str, Any] | None) -> str | None:
    """Why this answer is no draft, in plain words; None when it carries one. A failed or partial run is never taken as a draft."""
    if found is None:
        return "Studio's answer could not be read"
    status = str(found.get("status") or "").lower()
    errors = [_words(e) for e in found.get("errors") or [] if e] if isinstance(found.get("errors"), list) else []
    if status in ("failed", "partial"):
        return f"the pipeline {'only partly finished' if status == 'partial' else 'failed'}" + (f": {'; '.join(errors)[:300]}" if errors else "")
    return None


def draft_of(found: dict[str, Any]) -> tuple[list[dict[str, str]], str | None]:
    """The one draft (title, text, the pipeline's own check) and the brief as research notes."""
    part = found.get("draft")
    part = part if isinstance(part, dict) else {"body": part} if isinstance(part, str) else {}
    body = _words(part.get("body") or part.get("text") or part.get("draft") or part.get("content"))
    if not body:
        return [], None
    check = _words(found.get("check"))
    return [{"title": _words(part.get("title"))[:300], "body": body, "check": check}], _words(found.get("brief")) or None


def package_of(found: dict[str, Any] | None) -> dict[str, Any] | None:
    part = (found or {}).get("package")
    return part if isinstance(part, dict) and part else {"text": part} if isinstance(part, str) and part.strip() else None
