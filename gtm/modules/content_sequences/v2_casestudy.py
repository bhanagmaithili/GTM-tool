"""The case-study inputs for a Studio v2 workflow (hand H5c, 22 Nov 2026): which customer the piece is about, the approved facts that are about THAT customer, and what the customer has allowed (name, quote, numbers, logo).

Read from the payload the CRM already builds (pipeline.payload), where an anonymised customer's name has already been replaced by its stand-in: nothing here looks a customer up, and nothing here can put a hidden name back.
On top of that, the customer's name is sent only when a permission in force allows naming them (``name_ok``): a customer who has not agreed to be named is "a customer" to Studio even if nobody marked the account anonymised.
A case study with no customer, with no approved fact about its customer, or with no permission on record is refused BEFORE any call, naming what a person has to add. Nothing here sends, writes or spends."""
from __future__ import annotations

from typing import Any

from gtm.modules.content_sequences.v2_inputs import Refused, Source

KIND = "case_study"
STAND_IN = "a customer"
FLAGS = ("name_ok", "quote_ok", "numbers_ok", "logo_ok")
NO_CUSTOMER = "Not sent to Studio: this case study has no customer account. Pick the customer on the piece first. Nothing was spent."
NO_FACTS = "Not sent to Studio: there is no approved fact about {who} yet. Add and approve one in Client facts first. Nothing was spent."
NO_PERMISSION = "Not sent to Studio: no permission is on record for {who} (name, quote, numbers or logo). Record what they agreed to in Client permissions first. Nothing was spent."


def is_case_study(src: Source) -> bool:
    return (src.kind or "") == KIND or "case stud" in src.channel.lower()


def _same(a: Any, b: Any) -> bool:
    return isinstance(a, str) and isinstance(b, str) and a.strip().lower() == b.strip().lower() and bool(a.strip())


def customer_of(src: Source) -> dict[str, str] | None:
    """The piece's customer account as the CRM already calls it in anything sent ({id, name}: the name is the stand-in for an anonymised customer). None when the piece has no customer."""
    for account in src.old.get("accounts") or []:
        if isinstance(account, dict) and str(account.get("name") or "").strip():
            return {"id": str(account.get("id") or ""), "name": str(account["name"]).strip()}
    return None


def facts_about(src: Source, label: str) -> list[str]:
    """The CRM fact ids of the approved facts that are about this customer (``claims_audit_inputs.facts[].display_name`` is whose fact it is). When the payload carries no such list, every fact chosen for the piece's own account counts."""
    audit = (src.old.get("claims_audit_inputs") or {}).get("facts")
    sent = [str(f.get("fact_id") or f.get("id") or "") for f in src.old.get("approved_facts") or [] if isinstance(f, dict)]
    if not isinstance(audit, list):
        return [fact_id for fact_id in sent if fact_id]
    theirs = {str(f.get("fact_id")) for f in audit if isinstance(f, dict) and _same(f.get("display_name"), label)}
    return [fact_id for fact_id in sent if fact_id in theirs]


def permission_of(src: Source, label: str) -> dict[str, Any] | None:
    """The customer's own entry of ``client_permissions`` ({client, name_ok, quote_ok, numbers_ok, logo_ok, notes}), or None when nothing is on record for them."""
    return next((dict(p) for p in src.old.get("client_permissions") or [] if isinstance(p, dict) and _same(p.get("client"), label)), None)


def inputs(src: Source) -> dict[str, Any]:
    """{customer, fact_ids, client_permissions} for a case study, or ``Refused`` naming what is missing. ``customer.name`` is sent only with ``name_ok``; otherwise it is "a customer" and ``named`` is false, so the text may not name them."""
    account = customer_of(src)
    if account is None:
        raise Refused(NO_CUSTOMER)
    label = account["name"]
    fact_ids = facts_about(src, label)
    if not fact_ids:
        raise Refused(NO_FACTS.format(who=label if (permission_of(src, label) or {}).get("name_ok") else "this customer"))
    allowed = permission_of(src, label)
    if allowed is None:
        raise Refused(NO_PERMISSION.format(who="this customer"))
    named = bool(allowed.get("name_ok")) and not _same(label, STAND_IN)
    shown = label if named else STAND_IN
    permissions = {flag: bool(allowed.get(flag)) for flag in FLAGS}
    permissions["name_ok"] = named
    entry = {"client": shown, **permissions, "notes": str(allowed.get("notes") or "")}
    return {"customer": {"name": shown, "named": named, "permissions": permissions, "notes": entry["notes"]}, "fact_ids": fact_ids, "client_permissions": [entry]}
