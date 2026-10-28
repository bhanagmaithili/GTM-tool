"""Prospect activity log: records every create, edit and delete of a prospect.

The writes hang off SQLAlchemy mapper events on ``Contact`` instead of being
added to each endpoint, so every path is covered the same way (the forms, CSV
uploads, bulk assign, background jobs) and a new write path cannot forget to log.
Rows are written with Core inserts on the flush's own connection, so they commit
or roll back together with the change they describe.

Who did it comes from a ContextVar that ``get_current_user`` fills in for the
request; changes made outside a request (Celery, scripts) show as "System".
Bulk Core ``UPDATE``/``DELETE`` statements bypass mapper events by design, so
deletes are logged explicitly in ``ContactRepository.delete_many``.
"""
from __future__ import annotations

import logging
from contextvars import ContextVar
from datetime import datetime
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import event, insert, inspect, select
from sqlalchemy.orm.attributes import get_history

from app.models.company import Company
from app.models.contact import Contact
from app.models.contact_audit import ContactAuditLog
from app.models.user import User

logger = logging.getLogger(__name__)

# (actor id, actor name, via) for the request being handled; None outside one.
audit_actor_var: ContextVar[Optional[tuple[Optional[UUID], Optional[str], str]]] = ContextVar(
    "contact_audit_actor", default=None
)

# field -> (label, action group). Everything not listed here is not logged
# (enrichment blobs, tracking counters, timestamps and other automation noise).
TRACKED_FIELDS: dict[str, tuple[str, str]] = {
    "first_name": ("First name", "edited"),
    "last_name": ("Last name", "edited"),
    "title": ("Job title", "edited"),
    "email": ("Email", "edited"),
    "phone": ("Phone", "edited"),
    "linkedin_url": ("LinkedIn", "edited"),
    "timezone": ("Timezone", "edited"),
    "persona_type": ("Persona", "edited"),
    "company_id": ("Company", "edited"),
    "assigned_to_id": ("AE", "assigned"),
    "sdr_id": ("SDR", "assigned"),
    "account_status": ("Status", "status"),
    "account_status_reason": ("Status reason", "status"),
    "call_disposition": ("Call outcome", "status"),
    "linkedin_status": ("LinkedIn status", "status"),
    "events": ("Event tags", "tags"),
    "lead_origin": ("Origin", "marketing"),
    "marketing_channel": ("Marketing channel", "marketing"),
}
_ID_FIELDS = {"assigned_to_id", "sdr_id", "company_id"}
_ACTION_PRIORITY = ["assigned", "status", "marketing", "tags", "edited"]


def set_audit_actor(user: Any, via: str) -> None:
    """Called once per request by ``get_current_user``."""
    audit_actor_var.set((getattr(user, "id", None), getattr(user, "name", None), via))


def via_from_path(method: str, path: str) -> str:
    p = (path or "").lower()
    if "bulk" in p or "by-filter" in p:
        return "bulk"
    if "import" in p or "upload" in p:
        return "upload"
    if "assign" in p:
        return "assignment"
    if "marketing" in p:
        return "marketing"
    return "app"


def _name(c: Contact) -> Optional[str]:
    n = " ".join(x for x in [c.first_name, c.last_name] if x).strip()
    return n or None


def _show(v: Any) -> str:
    if v is None or v == "" or v == []:
        return "empty"
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v)
    return str(v)


def _resolve_names(connection, field: str, ids: set) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    table = Company if field == "company_id" else User
    rows = connection.execute(select(table.id, table.name).where(table.id.in_(ids))).all()
    return {r[0]: r[1] for r in rows}


def _row(contact: Contact, action: str, summary: str, changes=None, created_at: Optional[datetime] = None) -> dict:
    actor = audit_actor_var.get()
    actor_id, actor_name, via = actor if actor else (None, "System", "system")
    return {
        "id": uuid4(),
        "contact_id": contact.id,
        "contact_name": _name(contact),
        "company_id": contact.company_id,
        "actor_id": actor_id,
        "actor_name": actor_name or "Unknown user",
        "action": action,
        "summary": summary[:2000],
        "changes": changes,
        "via": via,
        "created_at": created_at or datetime.utcnow(),
    }


def _on_insert(mapper, connection, target: Contact) -> None:
    try:
        actor = audit_actor_var.get()
        who = (actor[1] if actor else None) or "System"
        how = {"upload": " via upload", "bulk": " via a bulk action", "marketing": " via Marketing Inbound"}.get(
            actor[2] if actor else "", ""
        )
        connection.execute(insert(ContactAuditLog.__table__).values(**_row(target, "added", f"Added by {who}{how}")))
    except Exception:  # the log must never break the write it describes
        logger.exception("contact audit: could not record an insert")


def _on_update(mapper, connection, target: Contact) -> None:
    try:
        changes = []
        for field, (label, group) in TRACKED_FIELDS.items():
            hist = get_history(target, field)
            if not hist.has_changes():
                continue
            old = hist.deleted[0] if hist.deleted else None
            new = hist.added[0] if hist.added else getattr(target, field, None)
            if old == new or (not old and not new):
                continue
            changes.append({"field": field, "label": label, "from": old, "to": new, "group": group})
        if not changes:
            return
        for field in _ID_FIELDS:
            names = _resolve_names(
                connection,
                field,
                {c[k] for c in changes if c["field"] == field for k in ("from", "to")},
            )
            for c in changes:
                if c["field"] == field:
                    c["from"], c["to"] = names.get(c["from"]), names.get(c["to"])
        groups = {c.pop("group") for c in changes}
        action = next(g for g in _ACTION_PRIORITY if g in groups)
        summary = "; ".join(f"{c['label']}: {_show(c['from'])} → {_show(c['to'])}" for c in changes)
        safe = [{**c, "from": _jsonable(c["from"]), "to": _jsonable(c["to"])} for c in changes]
        connection.execute(insert(ContactAuditLog.__table__).values(**_row(target, action, summary, safe)))
    except Exception:
        logger.exception("contact audit: could not record an update")


def _jsonable(v: Any) -> Any:
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v]
    if v is None or isinstance(v, (int, float, bool, str)):
        return v
    return str(v)


event.listen(Contact, "after_insert", _on_insert)
event.listen(Contact, "before_update", _on_update)


def deleted_rows(contacts: list[tuple[UUID, Optional[str], Optional[str], Optional[UUID]]]) -> list[dict]:
    """Audit rows for prospects about to be hard-deleted: (id, first, last, company_id)."""
    actor = audit_actor_var.get()
    actor_id, actor_name, via = actor if actor else (None, "System", "system")
    out = []
    for cid, first, last, company_id in contacts:
        name = " ".join(x for x in [first, last] if x).strip() or None
        out.append(
            {
                "id": uuid4(),
                "contact_id": cid,
                "contact_name": name,
                "company_id": company_id,
                "actor_id": actor_id,
                "actor_name": actor_name or "Unknown user",
                "action": "deleted",
                "summary": f"Deleted by {actor_name or 'System'}" + (" via a bulk action" if via == "bulk" else ""),
                "changes": None,
                "via": via,
                "created_at": datetime.utcnow(),
            }
        )
    return out
