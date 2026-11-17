"""What the claims audit is told: the approved facts (with their end dates and the wording that may be used) and which customers may be named.

Sent in the query of the ``claims`` and ``claims_site`` runs as ``approved_facts`` [{fact_id, text, source_id, expires_on, approved_wording, display_name}] and ``client_permissions`` [{client, display_name, named, name_ok, quote_ok, numbers_ok, logo_ok, notes}].
Studio's claims agent reads them and answers findings {asset, excerpt, customer, issue: unapproved_number|named_when_anonymised|expired_fact|wording_differs, approved_alternative, severity}.

An anonymised customer is never named here: its facts use the stand-in the fact carries ("a UK payroll provider", else "a customer"), and the whole payload is scrubbed of the real name, whether it came from the account or was typed.
Expired facts are included (an approved fact past its end date), so the agent can flag a piece that still says it; a draft or retired fact is not. At most CAP facts go; ``approved_facts_truncated: true`` is added only when there were more.
Read-only: nothing is written or sent from here.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.modules.client_facts import anonymise
from gtm.modules.client_facts import service as fact_service
from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.content_sequences import studio_shapes as shapes
from gtm.modules.marketing.tables import companies
from gtm.platform.types import utc_now_naive

CAP = 300
KEYS = ("claims", "claims_site")


async def inputs(session: AsyncSession) -> dict[str, Any]:
    rows = list(await session.scalars(select(Fact).where(Fact.status == "approved").order_by(Fact.updated_at.desc(), Fact.id).limit(CAP + 1)))
    truncated = len(rows) > CAP
    rows = rows[:CAP]
    account_ids = {f.account_id for f in rows if f.account_id}
    today: date = utc_now_naive().date()
    granted = list(await session.scalars(select(Permission).where(Permission.status == "granted").order_by(Permission.updated_at.desc()).limit(CAP)))
    granted = shapes.in_force([p for p in granted if p.expires_on is None or p.expires_on >= today])
    uses: dict[Any, dict[str, Any]] = {}  # what each client's permissions in force allow, by account

    for p in granted:
        use = uses.setdefault(p.account_id, {"flags": {flag: False for flag in shapes.FLAG_KINDS}, "notes": []})
        for flag, kinds in shapes.FLAG_KINDS.items():
            use["flags"][flag] = use["flags"][flag] or p.kind in kinds
        if p.scope:
            use["notes"].append(p.scope.strip())

    def flags(k: Any, anonymous: bool, with_fact: bool) -> dict[str, Any]:
        use = uses.get(k) or {"flags": {flag: False for flag in shapes.FLAG_KINDS}, "notes": []}
        out = dict(use["flags"])
        out["name_ok"] = out["name_ok"] and not anonymous  # an anonymised client is never allowed by name
        out["numbers_ok"] = out["numbers_ok"] or with_fact  # the approved fact being sent is the number's sign-off
        return {**out, "notes": "; ".join(use["notes"])}
    names = {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_(account_ids | {p.account_id for p in granted})))).all()} if (rows or granted) else {}

    def key(f: Fact) -> Any:
        return f.account_id or ("typed", (f.customer_name or "").strip().lower())

    named_keys = {key(f) for f in rows if f.named}
    hidden: dict[str, str] = {}  # every real name that must not leave, with what stands in for it
    shown: dict[Any, dict[str, Any]] = {}
    for f in rows:
        k = key(f)
        stands_in = f.anonymised_name or anonymise.GENERIC
        anonymous = k not in named_keys
        if anonymous:
            for n in anonymise.names_for(names.get(f.account_id), f.customer_name):
                hidden[n.lower()] = stands_in
        label = (names.get(f.account_id) or f.customer_name or anonymise.GENERIC) if not anonymous else stands_in
        shown.setdefault(k, {"client": label, "display_name": label, "named": not anonymous, **flags(f.account_id, anonymous, True)})
    for p in granted:
        label = names.get(p.account_id) or anonymise.GENERIC
        shown.setdefault(p.account_id, {"client": label, "display_name": label, "named": True, **flags(p.account_id, False, False)})
    studio = await fact_service.studio_facts(session, rows, False)  # an anonymised fact already carries its stand-in and a scrubbed wording
    facts = [{"fact_id": str(f.id), "expires_on": f.expires_on.isoformat() if f.expires_on else None, "text": shapes.fact_text(f), "source_id": shapes.fact_source_id(f.id), "approved_wording": shapes.fact_text(f), "display_name": f.customer} for f in studio]
    out: dict[str, Any] = {"approved_facts": facts, "client_permissions": list(shown.values())}
    if truncated:
        out["approved_facts_truncated"] = True  # only said when there were more than CAP
    return anonymise.scrub_deep(out, hidden) if hidden else out
