"""The exact shapes the Marketing Content Pipeline's Live prompts read (Studio, 17 Nov). Pure functions, nothing is sent from here.

    approved_facts     [{fact_id, text, source_id}]
    client_permissions [{client, name_ok, quote_ok, numbers_ok, logo_ok, notes}]
    source_library     [{source_id, title, type, summary, url}]

A client that is not listed has no permission; a flag that is missing counts as false (Studio's rule). Only permissions in force (granted, not expired) set a flag, except ``numbers_ok``, which an approved fact in the run also sets.
Each flag is true only when one of the CRM's permission kinds clearly covers that use (``FLAG_KINDS``); the kind "other" covers none. Any key beyond these is added under a clearly separate name, never inside these lists.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable

from gtm.modules.advocacy import permissions as permission_rules
from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.modules.client_facts.schemas import StudioFact

FACT_KEYS = ("fact_id", "text", "source_id")
PERMISSION_KEYS = ("client", "name_ok", "quote_ok", "numbers_ok", "logo_ok", "notes")
SOURCE_KEYS = ("source_id", "title", "type", "summary", "url")
FLAG_KINDS = {  # the CRM permission kinds (quote, logo, case_study, reference, other) that allow each use
    "name_ok": ("case_study", "reference"),
    "quote_ok": ("quote", "case_study"),
    "numbers_ok": ("case_study",),
    "logo_ok": ("logo",),
}
CAP = 40  # at most this many permissions go into the source library


def fact_source_id(fact_id: Any) -> str:
    return f"fact:{fact_id}"


def permission_source_id(permission_id: Any) -> str:
    return f"permission:{permission_id}"


def fact_text(fact: StudioFact) -> str:
    return fact.claim + (f" ({fact.value})" if fact.value else "")


def approved_facts(facts: Iterable[StudioFact]) -> list[dict[str, str]]:
    return [{"fact_id": str(f.id), "text": fact_text(f), "source_id": fact_source_id(f.id)} for f in facts]


def in_force(found: Iterable[Permission]) -> list[Permission]:
    return [p for p in found if permission_rules.effective(p) == "granted"]


def client_permissions(found: Iterable[Permission], label: Callable[[Any], str], hidden: Callable[[Any], bool], facts: Iterable[StudioFact] = (), owner: Callable[[StudioFact], Any] | None = None) -> list[dict[str, Any]]:
    """One entry per client. ``label`` is what the client is called in anything sent; ``hidden`` is true for an anonymised client, whose name is never allowed.

    ``facts`` are the approved facts in the run and ``owner`` says which CRM account a fact is about (None for a fact about a typed customer name). A client with an approved fact is always listed with ``numbers_ok`` true: the fact being sent IS the number's sign-off (Rakesh approved them),
    whether or not a permission record exists. A client with only a permission record keeps the plain mapping (``FLAG_KINDS``) and is listed only when some use is allowed. Entries are keyed by the account, never by what it is called, so two anonymised
    clients that are both called "a customer" stay two entries and never share flags."""
    clients: dict[Any, dict[str, Any]] = {}

    def entry_for(key: Any, name: str, anonymised: bool, with_fact: bool) -> dict[str, Any]:
        entry = clients.setdefault(key, {"client": name, **{k: False for k in FLAG_KINDS}, "notes": [], "hidden": anonymised, "fact": False})
        entry["fact"] = entry["fact"] or with_fact
        return entry

    for f in facts:
        account = owner(f) if owner is not None else None
        if account is not None:
            entry_for(account, label(account), hidden(account), True)
        else:  # a typed customer name: the fact's own customer is already the stand-in when it is anonymised
            entry_for(("typed", f.customer.strip().lower(), f.named), f.customer, not f.named, True)
    for p in in_force(found):
        entry = entry_for(p.account_id, label(p.account_id), hidden(p.account_id), False)
        for flag, kinds in FLAG_KINDS.items():
            entry[flag] = entry[flag] or p.kind in kinds
        if p.scope:
            entry["notes"].append(p.scope.strip())
    out = []
    for entry in clients.values():
        entry["name_ok"] = entry["name_ok"] and not entry["hidden"]
        entry["numbers_ok"] = entry["numbers_ok"] or entry["fact"]
        entry["notes"] = "; ".join(entry["notes"])
        if any(entry[flag] for flag in FLAG_KINDS):
            out.append({key: entry[key] for key in PERMISSION_KEYS})
    return out


def source_library(facts: Iterable[StudioFact], found: Iterable[Permission], label: Callable[[Any], str]) -> list[dict[str, str]]:
    library = [{"source_id": fact_source_id(f.id), "title": f"{f.customer}: {f.kind}", "type": "approved_fact", "summary": fact_text(f), "url": f.source_url or ""} for f in facts]
    library += [
        {"source_id": permission_source_id(p.id), "title": f"{label(p.account_id)}: {p.kind}", "type": "client_permission", "url": "",
         "summary": f"{label(p.account_id)} has agreed to the use of a {p.kind.replace('_', ' ')}" + (f": {p.scope}" if p.scope else "") + (f" (until {p.expires_on.isoformat()})" if p.expires_on else " (no end date)")}
        for p in in_force(found)
    ][:CAP]
    return [{key: entry[key] for key in SOURCE_KEYS} for entry in library]
