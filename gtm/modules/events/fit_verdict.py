"""Reading the research agent's answer and judging it (F3): tolerant parsing, the CRM's join, conflicts and the FINAL verdict. No database writes here except the grouped reads of ``fit_join``."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import fit_join
from gtm.modules.events.models import EventRecord

VERDICTS = ("go", "go_small", "skip", "not_enough_evidence")  # not_enough_evidence maps to no decision: a person still decides
EVIDENCE = ("named_person", "designation", "company_only", "logo_wall_only", "audience_profile_only")
ICP = ("M1", "M2", "review", "not_fit", "partner_led", "vendor", "competitor", "competitor_adjacent", "unknown")
PERSONA = ("yes", "adjacent", "no", "unknown")
BEACON_DOMAIN = "beacon.li"  # the company row for Beacon itself is the event's own commitment, never an account (a constant: no setting)
MAX_QUALIFY = 60  # how many companies the research agent qualifies in one run (its input says so)
GATES = (
    ("icp_with_persona", "ICP accounts with the right persona"),
    ("tier1_or_deal", "Tier 1 or active-deal accounts"),
    ("expected_meetings", "Expected meetings"),
    ("cost_per_meeting", "Cost per expected meeting"),
)
COUNTS = ("icp_targets", "icp_adjacent_persona", "needs_review")  # the research's own counts, shown beside the gates
TARGET_ICP = frozenset({"M1", "M2"})  # an ICP verdict that makes a company a target
EXCLUDED_ICP = frozenset({"not_fit", "partner_led", "vendor", "competitor", "competitor_adjacent"})


registrable = fit_join.registrable  # one domain reduction (two-label public suffixes aware) for the join and the answer


def _text(value: Any, limit: int) -> str | None:
    return (
        str(value).strip()[:limit] or None
        if isinstance(value, str | int | float) and not isinstance(value, bool)
        else None
    )


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _enum(value: Any, allowed: tuple[str, ...], fallback: str | None) -> str | None:
    """An unknown value is kept as ``fallback`` (unknown), never dropped or raised; a missing one stays empty."""
    if value is None or value == "":
        return None
    word = str(value).strip().lower().replace("-", "_").replace(" ", "_") if isinstance(value, str) else None
    for item in allowed:
        if word == item.lower():
            return item
    return fallback


def _persona(value: Any) -> str | None:
    if isinstance(value, bool):  # an old yes/no
        return "yes" if value else "no"
    return _enum(value, PERSONA, "unknown")


def _lines(value: Any, limit: int = 300, cap: int = 30) -> list[str]:
    """A list of short texts from the answer (an item that is not text is ignored)."""
    return [t for t in (_text(x, limit) for x in (value if isinstance(value, list) else [])[:cap] if isinstance(x, str)) if t]


def clean(answer: dict[str, Any]) -> dict[str, Any]:
    """Tolerant reading of the agent's answer: missing keys stay empty, unknown enum values become "unknown", wrong types are ignored; nothing raises.

    Companies are keyed by registrable domain (lower-case): a repeat is merged (titles joined, the first one's other fields kept). The company whose domain is Beacon's is the event's own
    commitment: the answer's ``own_commitment`` text is kept (else that row's ``reason``) and the row is left out of the list and out of the evidence tally.
    """
    raw = answer.get("companies") if isinstance(answer.get("companies"), list) else []
    companies: dict[str, dict[str, Any]] = {}
    own: str | None = _text(answer.get("own_commitment"), 1000)
    own_evidence: str | None = None
    for c in raw[:2000]:
        if not isinstance(c, dict):
            continue
        domain = registrable(c.get("domain"))
        name = _text(c.get("company") if c.get("company") is not None else c.get("name"), 200)
        evidence = _enum(c.get("evidence"), EVIDENCE, None)
        if domain == BEACON_DOMAIN:
            own = own or _text(c.get("reason"), 1000) or "Beacon is taking part."
            own_evidence = own_evidence or evidence
            continue
        titles = [t.strip()[:120] for t in (c.get("titles") if isinstance(c.get("titles"), list) else []) if isinstance(t, str) and t.strip()][:10]
        url = _text(c.get("source_url"), 1000)
        edition = c.get("edition") if isinstance(c.get("edition"), int | str) and not isinstance(c.get("edition"), bool) else None
        row = {"name": name, "domain": domain or None, "role": _text(c.get("role"), 40), "edition": edition, "evidence": evidence, "logo_wall": c.get("logo_wall") if isinstance(c.get("logo_wall"), bool) else None,
               "titles": titles, "source_url": url if url and url.startswith(("http://", "https://")) else None, "icp_verdict": _enum(c.get("icp_verdict"), ICP, "unknown"),
               "rule": _text(c.get("rule"), 200), "category": _text(c.get("category"), 100), "persona_match": _persona(c.get("persona_match")), "reason": _text(c.get("reason"), 1000), "crm": {}}  # fmt: skip
        key = domain or (name or "").lower()
        if not key:
            continue
        if key in companies:
            companies[key]["titles"] = list(dict.fromkeys([*companies[key]["titles"], *titles]))[:10]
        else:
            companies[key] = row
    listed = list(companies.values())
    given = answer.get("evidence_mix") if isinstance(answer.get("evidence_mix"), dict) else {}
    mix = {k: max(0, int(n)) for k, n in given.items() if k in EVIDENCE and isinstance(n, int | float) and not isinstance(n, bool)}
    if own_evidence in mix:
        mix[own_evidence] = max(0, mix[own_evidence] - 1)  # the agent counted Beacon's own row; it is not an account
    if not mix:  # the agent gave no tally: count it from the list
        for c in listed:
            if c["evidence"]:
                mix[c["evidence"]] = mix.get(c["evidence"], 0) + 1
    sources = []
    for x in (answer.get("sources") if isinstance(answer.get("sources"), list) else [])[:50]:
        url = x if isinstance(x, str) else x.get("url") if isinstance(x, dict) else None
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            sources.append({"url": url[:1000], "title": _text(x.get("title"), 200) if isinstance(x, dict) else None})
    gates = answer.get("gates") if isinstance(answer.get("gates"), dict) else {}
    return {
        "research_verdict": _enum(answer.get("verdict"), VERDICTS, None),
        "why": _text(answer.get("why"), 1000),
        "gates": gates,
        "evidence_mix": mix,
        "confidence": _enum(answer.get("confidence"), ("high", "medium", "low"), None),
        "complete": answer.get("complete") is not False,
        "audience_profile": _text(answer.get("audience_profile"), 2000),
        "own_commitment": own,
        "competitors_present": _lines(answer.get("competitors_present"), 200),
        "themes": _lines(answer.get("themes"), 200),
        "gaps": _lines(answer.get("gaps")),
        "issues": _lines(answer.get("issues")),
        "companies": listed,
        "sources": sources,
    }


def _gate_number(gates: dict[str, Any], key: str) -> float | None:
    raw = gates.get(key)
    return _number(raw.get("value")) if isinstance(raw, dict) else _number(raw)


def final_verdict(research: str | None, icp_with_persona: float | None, tier1_or_deal: int, cost_per_meeting: float | None, limit: float | None, t: dict[str, int]) -> str | None:
    """The CRM's own verdict. ``research`` is what the research agent said; ``not_enough_evidence`` is kept as it is (a person still decides).

    GO: at least ``fit_go_icp`` ICP accounts with the right persona AND ``fit_go_tier1`` Tier 1 or active-deal accounts AND, when a cost limit is set and a comparable cost per meeting is known, cost within the limit.
    GO SMALL: at least ``fit_small_icp`` AND ``fit_small_tier1``. Anything less is SKIP. A limit that is not set, or a cost that is not known, never blocks.
    """
    if research == "not_enough_evidence":
        return research
    icp = icp_with_persona or 0
    cost_ok = limit is None or cost_per_meeting is None or cost_per_meeting <= limit
    if icp >= t["fit_go_icp"] and tier1_or_deal >= t["fit_go_tier1"] and cost_ok:
        return "go"
    if icp >= t["fit_small_icp"] and tier1_or_deal >= t["fit_small_tier1"]:
        return "go_small"
    return "skip"


def conflicts_of(companies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Where the research and the CRM disagree: a company the research qualified as a target that the CRM has set aside (not a fit, do not target), or one the research left out that the CRM is working (prospecting or an open deal)."""
    out = []
    for c in companies:
        crm = c.get("crm") or {}
        if not crm.get("in_crm"):
            continue
        verdict = c.get("icp_verdict")
        aside = [w for w, on in (("not a fit", crm.get("not_a_fit")), ("do not target", crm.get("do_not_target"))) if on]
        working = crm.get("status") in ("prospecting", "active_deal", "customer") or bool(crm.get("open_deal"))
        if verdict in TARGET_ICP and aside:
            out.append({"domain": c.get("domain"), "name": c.get("name"), "kind": "target_but_set_aside", "research": verdict, "crm": "Marked " + " and ".join(aside) + " in the CRM."})
        elif verdict in EXCLUDED_ICP and working:
            how = "has an open deal" if crm.get("open_deal") else "is being prospected" if crm.get("status") == "prospecting" else f"is a {crm.get('status', '').replace('_', ' ')}"
            out.append({"domain": c.get("domain"), "name": c.get("name"), "kind": "excluded_but_in_play", "research": verdict, "crm": f"The CRM {how}."})
    return out


async def join_crm(session: AsyncSession, companies: list[dict[str, Any]]) -> bool:
    """Fill each company's ``crm`` from the CRM's own data (one grouped read per table). Returns whether any account in the CRM has an ABM tier at all."""
    facts = await fit_join.facts_for(session, [c["domain"] for c in companies if c.get("domain")])
    for c in companies:
        f = facts.get(c.get("domain") or "")
        if f is None or not f.in_crm:
            c["crm"] = {"in_crm": False} if c.get("domain") else {}
            continue
        c["crm"] = {"in_crm": True, "status": f.status, "account_id": str(f.account_id), "icp_tier": f.icp_tier, "abm_tier": f.abm_tier, "tier1": bool(f.tier1), "customer": bool(f.customer), "open_deal": bool(f.open_deal),
                    "deal_stage": f.deal_stage, "deal_owner": f.deal_owner, "owner": f.owner.name if f.owner else None, "not_a_fit": bool(f.not_a_fit), "do_not_target": bool(f.do_not_target),
                    "do_not_contact": bool(f.do_not_contact), "recotap_tier": f.recotap_tier, "recotap_score": f.recotap_score}  # fmt: skip
    return await fit_join.tier1_list_loaded(session)


def _limit(settings: dict[str, Any], event: EventRecord | None) -> tuple[float | None, str | None, bool]:
    """The cost-per-meeting limit in major units, its currency, and whether it can be compared with the event's own currency."""
    stored = settings.get("cost_per_meeting_limit")
    if not isinstance(stored, dict) or not stored.get("amount"):
        return None, None, False
    try:
        amount = float(stored["amount"])
    except (TypeError, ValueError):
        return None, None, False
    currency = str(stored.get("currency") or "USD").upper()
    return amount, currency, event is None or str(event.currency or "USD").upper() == currency


