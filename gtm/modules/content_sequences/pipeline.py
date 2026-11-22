"""The Marketing Content Pipeline workflow (S2), called like marketing.qualify: a Studio slot of kind workflow, started through its own webhook (the sealed address Rakesh pastes in Settings).

Studio's answer (it reaches the CRM only as the run's result, never by itself) is ONE JSON string: {workflow, crm_run_id, status succeeded|partial|failed, draft_agent, brief{}, draft{}, check{},
package{}, errors[]}; each part is the parsed JSON of that step's agent, or its raw text. Nothing here posts or sends.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import String, column, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.author_voice import service as author_voice
from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.modules.client_facts import anonymise
from gtm.modules.client_facts import brief as brief_facts
from gtm.modules.client_facts import service as fact_rules
from gtm.modules.competitor_claims import brief as claim_brief
from gtm.modules.content import competitor
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import agent_contract, internal_links, plain_names
from gtm.modules.content_sequences import studio_shapes as shapes
from gtm.modules.marketing.tables import companies
from gtm.modules.marketing_backlog import guidelines

PARTS = ("brief", "draft", "check", "package")
WRAPPERS = ("data", "output", "result", "text", "answer")
DRAFT_FIELDS = ("h1", "answer_first", "sections", "faq")  # the structured draft's own fields (what a page's inner draft carries)
STUDIO_FORMAT = {"comparison_page": "comparison", "listing": "page", "video": "script"}  # Studio's format branch matches exactly article, page or comparison (lower-cased); anything else goes to its general Creator agent


def studio_format(kind: str | None) -> str:
    """The word Studio's pipeline wants for a piece kind: article, page, or comparison (our comparison_page)."""
    word = (kind or "").strip().lower()
    return STUDIO_FORMAT.get(word, word)


SALES_MOTIONS = ("M1", "M2", "M3", "M4", "M5")  # M1 Enterprise, M2 Mid-market/SMB, M3 SI Partner Suite, M4 Outcome-priced support, M5 Agent Studio via SIs
PERSONA = "VP or Head of Professional Services / Implementation (default)"
PARTNER_PERSONA = "SI practice, delivery or alliance leader (default)"  # Studio's default for the partner motions M3 and M5
BRIEF_KEYS = ("request_id", "channel", "motion", "persona", "tier", "due_hint", "requested_by", "notes")  # what the Marketing Brief agent refuses to start without


async def anonymous_names(session: AsyncSession, piece: Piece | None) -> dict[str, str]:
    """The ways the piece's account is written (lower case), each with what replaces it, when everything Studio would be told about the account is anonymised (it has facts in play and none is named).
    What replaces it is the facts' own anonymised name when they all share one, else "a customer". Empty otherwise: a named fact names the customer on purpose."""
    if piece is None or piece.account_id is None:
        return {}
    facts = await fact_rules.for_studio(session, piece.account_id, True)
    if not facts or any(f.named for f in facts):
        return {}
    stands_in = {f.customer for f in facts}
    said = stands_in.pop() if len(stands_in) == 1 else anonymise.GENERIC
    return {name.lower(): said for name in anonymise.names_for(await session.scalar(select(companies.c.name).where(companies.c.id == piece.account_id)))}


async def hidden_names(session: AsyncSession, piece: Piece | None, words: str) -> dict[str, str]:
    """Every customer name that must not leave, each with what replaces it: the piece account's when all its facts are anonymised, and the name of any customer whose facts the run picked (by the words it says) when all of them are anonymised."""
    chosen = await brief_facts.for_brief(session, piece.account_id if piece is not None else None, words)
    return {**chosen.hidden, **await anonymous_names(session, piece)}


def brief_block(*, request_id: str, channel: str | None, program: str | None, notes: str | None, due_hint: str, requested_by: str, sales_motion: str | None, motion_text: str | None, persona: str | None, tier: str | None, tier_missing: Any = "unknown") -> dict[str, Any]:
    """The Brief agent's eight required inputs, always text. ``motion`` is the SALES motion (M1 to M5) when known, else the sequence's own words, else "unknown"; ``persona`` the given one, else Studio's default (the partner default for M3 and M5);
    ``tier`` the given one, else ``tier_missing`` ("unknown" for callers that never derived it, null for the content calls, which Studio accepts). The content calls derive all three first (brief_inputs) and stop with a plain reason when one can't be, so the fallbacks here only serve callers that never derived them."""
    motion = (sales_motion or "").strip().upper()
    typed = (motion_text or "").strip()
    motion = motion if motion in SALES_MOTIONS else typed or "unknown"  # the sales motion when known, else the sequence's own words, else unknown
    said = " ".join(part for part in (f"Marketing program: {program}." if program else "", f"Marketing motion: {typed}." if typed and motion == typed else "", (notes or "").strip()) if part)
    return {"request_id": request_id, "channel": channel or "", "motion": motion, "persona": (persona or "").strip() or (PARTNER_PERSONA if motion in ("M3", "M5") else PERSONA), "tier": tier or tier_missing, "due_hint": due_hint, "requested_by": requested_by, "notes": said}


async def payload(session: AsyncSession, piece: Piece | None, *, asset_type: str, channel: str | None, program: str | None, theme: str | None, request_id: str = "", due_hint: str = "", requested_by: str = "", notes: str | None = None, sales_motion: str | None = None, persona: str | None = None, motion_text: str | None = None, tier_given: str | None = None, tier_missing: Any = "unknown") -> dict[str, Any]:
    """The flattened input the pipeline's Start step reads (crm_run_id is added by the sender, on every call). Only approved facts and permissions that are still in force go in. ``approved_facts`` are the piece account's facts, else the customer's the theme, notes or title name, else all usable ones (at most 40, newest first; ``approved_facts_note`` says when no customer matched).

    The brief agent's eight required inputs are always present, inside ``request`` and at the top level, always as text. ``motion`` is the SALES motion (M1 to M5) when the CRM knows it, else the sequence's own words (a marketing motion letter and audience, also kept in ``notes``), else
    "unknown" (the agent then flags it in its open questions instead of guessing); the Marketing program goes in ``notes``. ``persona`` is the CRM's when it has one, else Studio's default (the
    partner default for M3 and M5). ``tier`` is the ABM tier of the piece's account, else of the one customer the facts are about, else "unknown". ``source_library`` carries the approved facts sent
    and the client permissions in force (granted, not expired) for the customers they are about. The three lists have exactly Studio's shapes (see ``studio_shapes``): approved_facts [{fact_id, text, source_id}], client_permissions [{client, name_ok, quote_ok, numbers_ok, logo_ok, notes}], source_library [{source_id, title, type, summary, url}].
    ``claims_audit_inputs`` {facts: [{fact_id, expires_on, approved_wording, display_name}], permissions: [{client, display_name, named}]} is a separate additive key for the claims-audit call; nothing in it names an anonymised customer."""
    asset_type = studio_format(asset_type)  # request.asset_type and format carry Studio's word (comparison_page goes as comparison)
    accounts: list[dict[str, Any]] = []
    own = piece.account_id if piece is not None else None
    words = " ".join(part for part in (theme, notes, piece.title if piece is not None else None) if part)
    chosen = await brief_facts.for_brief(session, own, words)
    claims = await claim_brief.for_brief(session, words, piece.claim_ids if piece is not None else ())
    names = {**chosen.hidden, **await anonymous_names(session, piece)}  # every customer name that must not leave, each with what replaces it
    named = dict(chosen.accounts)
    if own is not None:
        named[own] = await session.scalar(select(companies.c.name).where(companies.c.id == own)) or ""
        accounts = [{"id": str(own), "name": named[own]}]
    on_tier = own or (next(iter(chosen.accounts)) if len(chosen.accounts) == 1 else None)  # the piece's account, else the one customer the facts are about
    tier = str(await session.scalar(select(column("abm_tier", String)).select_from(companies).where(companies.c.id == on_tier)) or "") if on_tier is not None else ""  # the account's ABM tier (the marketing companies table does not list that column, so it is named here)
    found = (await session.scalars(select(Permission).where(Permission.account_id.in_(list(named))).order_by(Permission.updated_at.desc()))).all() if named else []
    label = lambda account_id: next((names[v.lower()] for v in anonymise.names_for(named[account_id]) if v.lower() in names), named[account_id])  # noqa: E731  (what the customer is called in anything sent)
    permissions = shapes.client_permissions(found, label, lambda account_id: label(account_id) != named[account_id], chosen.facts, lambda fact: chosen.owners.get(fact.id))  # exactly Studio's shape; a client with a fact sent has numbers_ok true; one with nothing in force and no fact is not listed
    facts = shapes.approved_facts(chosen.facts)
    library = shapes.source_library(chosen.facts, found, label)
    stand_ins = {label(a) for a in named if label(a) != named[a]} | {f.customer for f in chosen.facts if not f.named}  # what stands in for an anonymised customer
    audit = shapes.claims_audit_inputs(chosen.facts, permissions, stand_ins)  # a key of its own, used only by the claims-audit call
    tier = tier_given or tier  # a tier the sequence's own derivation found (brief_inputs) wins when the account has none
    brief = brief_block(request_id=request_id, channel=channel, program=program, notes=notes, due_hint=due_hint, requested_by=requested_by, sales_motion=sales_motion, motion_text=motion_text, persona=persona, tier=tier, tier_missing=tier_missing)
    if names:
        accounts = [{"id": a["id"], "name": next((names[v.lower()] for v in anonymise.names_for(a["name"]) if v.lower() in names), a["name"])} for a in accounts]  # the id stays; an anonymised customer's name never goes to Studio
    out = {
        "request": {"asset_type": asset_type, "channel": channel, "program": program, "theme": theme, "title": plain_names.plain(piece.title) if piece else None, **brief}, **brief, "format": asset_type, "cluster": program,
        "accounts": accounts, "event": None, "source_library": library, "approved_facts": facts, "approved_facts_truncated": chosen.truncated, "approved_facts_note": chosen.note, "client_permissions": permissions, "claims_audit_inputs": audit, "registry_overlap": [], "brief_rework": None,
        "competitor_claims": claims.claims, "competitor_claims_expired": claims.expired, "competitor_claims_truncated": claims.truncated, "competitor_claims_note": claims.note,
        "author_voice": await author_voice.for_agent(session, (piece.byline_id or piece.author_id) if piece is not None else None),  # additive: whose voice the draft should sound like (the person a founder post is for, else its author)
    }  # fmt: skip
    links = await internal_links.for_brief(session, channel=channel, program=program, hidden=names, own_asset_id=piece.asset_id if piece is not None else None)
    out["internal_links"] = links  # additive: 5 to 10 {title, url} live pages of ours; the draft's own internal_links come from these (brief.internal_links for the agent)
    out["request"]["internal_links"] = links
    out["site_map"] = links  # the same list under the name the live Studio pipeline reads (at least two are wanted as anchor + url)
    rival = (await competitor.values(session, [piece])).get(piece.id) if piece is not None else None
    if rival:
        out["competitor"] = rival  # additive: the competitor a comparison page is about (named by its author); the claims above are about the same one
        out["request"]["competitor"] = rival  # and where the Brief step reads the rest of its request
        out["request"].setdefault("goal", f"Comparison page: Beacon vs {rival}.")  # the Brief reads only request{request_id, source, asset_type, channel, motion, persona, tier, goal, due_hint, requested_by, notes}: a key of its own for the rival is dropped before it, so it is also said in words
        said = f"Comparison page: Beacon vs {rival}. Name the competitor {rival}."
        for part in (out, out["request"]):
            part["notes"] = f"{part.get('notes') or ''} {said}".strip()
    out.update(await guidelines.for_request(session, channel_text=channel, program=program))  # additive, only while the writing-guidelines switch is on: house_style, channel_guidelines (the Checker reads them from this call too)
    return anonymise.scrub_deep(out, names) if names else out  # the theme, notes, title, brief fields and permission scope are scrubbed too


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
    return agent_contract.normalise(output) if isinstance(output, dict) else None  # a contract_version 1.0 answer is read as the CRM's own shape; v9/v10 answers pass unchanged


def _words(value: Any) -> str:
    return value.strip() if isinstance(value, str) else json.dumps(value, default=str) if value else ""


def failure(found: dict[str, Any] | None) -> str | None:
    """Why this answer is no draft, in plain words; None when it carries one. A failed or partial run is never taken as a draft."""
    if found is None:
        return "Studio's answer could not be read"
    status = str(found.get("status") or "").lower()
    if status in ("failed", "partial"):
        return partly(found) if status == "partial" else "the pipeline failed" + _why(found)
    return None


def reasons(found: dict[str, Any] | None) -> list[str]:
    """What Studio said went wrong, in its own words: the strings (or a reason/message/error field) in errors[], the answer's own reason, and a draft agent's reason when its draft is empty (status error, draft null)."""
    if not isinstance(found, dict):
        return []
    said: list[str] = []
    for e in found.get("errors") if isinstance(found.get("errors"), list) else []:
        said.append(_words(next((e[key] for key in ("reason", "message", "error", "text") if isinstance(e, dict) and isinstance(e.get(key), str) and e[key].strip()), e)) if e else "")
    said.append(_words(found.get("reason")) if isinstance(found.get("reason"), str) else "")
    part = found.get("draft")
    if isinstance(part, dict):
        said.append(_words(part.get("reason")) if isinstance(part.get("reason"), str) and (not part.get("draft") or str(part.get("status") or "").lower() in ("error", "failed")) else "")
    return list(dict.fromkeys(line.strip() for line in said if line and line.strip()))


def _why(found: dict[str, Any] | None) -> str:
    said = "; ".join(reasons(found))
    return f": {said[:400]}" if said else ""


def partly(found: dict[str, Any] | None) -> str:
    """The run's message when Studio said partial: it names the reason Studio gave, when it gave one."""
    return "the pipeline only partly finished" + _why(found)


def draft_of(found: dict[str, Any]) -> tuple[list[dict[str, str]], str | None]:
    """The one draft (title, text, the pipeline's own check) and the brief as research notes."""
    if not isinstance(found, dict):
        return [], None
    part = found.get("draft")
    part = part if isinstance(part, dict) else {"body": part} if isinstance(part, str) else {}
    body = _words(part.get("body") or part.get("text") or part.get("draft") or part.get("content"))  # a page's answer: the whole draft agent's answer, its structured draft in part["draft"]
    if not body and any(part.get(key) for key in DRAFT_FIELDS):
        body = json.dumps(part, ensure_ascii=False, default=str)  # a draft agent (comparison) that sends the structured fields directly in "draft": the body stays that JSON, like a page's
    if not body:
        return [], None
    check = _words(found.get("check"))
    return [{"title": (_words(part.get("title")) or _words(part.get("h1")))[:300], "body": body, "check": check}], _words(found.get("brief")) or None


def package_of(found: dict[str, Any] | None) -> dict[str, Any] | None:
    part = (found or {}).get("package")
    return part if isinstance(part, dict) and part else {"text": part} if isinstance(part, str) and part.strip() else None


ENVELOPE_KEYS = ("workflow", "crm_run_id", "contract_version", "result", "errors", "usage", "status")


def is_envelope(output: Any) -> bool:
    """A Studio answer as it arrived (the contract's outer wrapper), not a package: it is never stored as one."""
    return isinstance(output, dict) and any(key in output for key in ENVELOPE_KEYS)


def package_reasons(found: dict[str, Any] | None) -> str:
    """The Publisher's own words inside a package that did not succeed: a string package (such as "blocked: <reason>"), or the package's reason, status and open_questions. Empty when there are none."""
    part = (found or {}).get("package")
    said: list[str] = []
    if isinstance(part, str):
        said.append(part)
    elif isinstance(part, dict):
        said += [_words(part[key]) for key in ("reason", "blocked_reason", "message") if isinstance(part.get(key), str)]
        if str(part.get("status") or "").lower() in ("blocked", "error", "failed"):
            said.append(f"package {str(part['status']).lower()}")
        said += [_words(q if isinstance(q, str) else q.get("question") or q.get("text") or q) for q in part.get("open_questions") or [] if q][:5]
    line = "; ".join(dict.fromkeys(w.strip() for w in said if w and w.strip()))
    return line[:400]
