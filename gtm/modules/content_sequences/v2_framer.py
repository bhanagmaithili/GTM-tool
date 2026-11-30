"""Studio v2 FRAMER PACKAGER (workflow "Mkt v2 Framer Packager", slot marketing.agent.framer-packager; Comparison, Pillar, Blog, Case studies). Same style as the ESK three: ``build(src)`` makes the lean input from what the CRM
knows (contract: /data/handover/MKT-V2-INPUT-CONTRACT-22NOV.md, "[Framer Packager]"), ``read(result)`` says what the answer means. PURE: no database, no network, nothing is sent, posted or spent here. A missing field or an empty list is
named BEFORE any Studio call (``Refused``); nothing that is not on the contract's list leaves the CRM (each sub-object is rebuilt from named keys, so no email, user id or token can ride along).

IN  (build): channel, channel_type, step "package", format article|page|comparison (case study = article), piece{title, body_md, kind, channel}, approver{id, name}, approved_at, cta{route, destination_url}, expected_page_url, payload_spec, utm_rules, site_map.
OUT (read):  result.package{target "framer", payload{title, slug, body_html, meta_title, meta_description, faq, internal_links, author}, final_url_expected, utm_links, json_ld}, shown on the Publish screen. A blocked or partial
             answer (``package: blocked: <reason>`` in errors[], result.blocked, or no package) is NO package: the reason is kept and the run is failed/partial, never stored as a package (as v2_results.package_from does for ESK).
Inputs the CRM cannot fill by itself ("needs a person"): see NEEDS_A_PERSON."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

from gtm.modules.content_sequences import v2_results
from gtm.modules.content_sequences.v2_inputs import Refused, Source, size_of

NAME = "framer-packager"
WORKFLOW = "Mkt v2 Framer Packager"
STEP = "package"
MAX_CHARS = 80_000  # the Framer Packager's input cap (Marketing agent): refuse above it
FORMATS = {"comparison_page": "comparison", "comparison": "comparison", "page": "page", "listing": "page", "pillar": "page", "article": "article", "case_study": "article"}  # case study goes as article
KEYS = ("crm_run_id", "channel", "channel_type", "step", "format", "piece", "approver", "approved_at", "cta", "expected_page_url", "payload_spec", "utm_rules", "site_map")
REQUIRED = ("channel", "piece.title", "piece.body_md", "approver.id", "approver.name", "approved_at", "cta.route", "cta.destination_url", "expected_page_url", "utm_rules.source_by_channel", "utm_rules.medium_by_channel",
            "utm_rules.campaign_pattern", "utm_rules.motion")  # site_map is also required, but as a LIST: empty is allowed (see build)
PAYLOAD_SPEC = {"title": "string", "slug": "string (max 60)", "body_html": "string", "meta_title": "string (aim for about 60 characters; a little longer is fine if it reads better)", "meta_description": "string (max 155)", "faq": "[{q,a}]", "internal_links": "[{anchor,url}]", "author": "string|null"}
LIMITS = {"slug": 60, "meta_title": 60, "meta_description": 155}
MAX_SITE_MAP = 40  # the pages Studio may link to; more would only grow the call
NEEDS_A_PERSON = {
    "site_map": "the website's page list (asset_id, url, title, cluster_id): a list is required but an empty one is accepted by Studio; with no pages the page gets no internal links, a person fills the site-map asset list",
    "expected_page_url": "the Framer publish slot's live_page_base plus the piece slug: a person sets the channel's Live address pattern (or the piece's Post address), and the piece needs its slug",
    "author": "no author field on the CRM piece: a person names the byline (Studio sends author null and asks); never invented",
    "payload_spec": "none: fixed here from the contract",
    "utm_rules.motion": "the sequence's sales motion (A..E): a person picks it on the sequence",
    "cta.route": "the website route name; the CRM's default is demo_request, a person changes it per piece",
}
MARKERS = re.compile(r"\[(?:to confirm|number to confirm|S:[^\]]*)\]|\bTODO\b", re.I)
SECRET_WORDS = re.compile(r"(?:bearer\s+[a-z0-9._-]{12,}|\bsk-[a-z0-9]{16,}|\beyJ[a-z0-9_-]{20,}\.)", re.I)
EMAIL = re.compile(r"[^\s@<>\"']+@[^\s@<>\"']+\.[a-z]{2,}", re.I)


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _handle(user_id: Any) -> str:
    """The approver's id as Studio sees it: an opaque handle, never the CRM user id (Studio only echoes it back; the CRM knows who approved)."""
    raw = _text(str(user_id) if user_id is not None else "")
    return f"approver-{hashlib.sha256(raw.encode()).hexdigest()[:8]}" if raw else ""


def _site_map(raw: Any) -> list[dict[str, str]]:
    """Only {asset_id, url, title, cluster_id} per page, only pages with an http(s) URL, one per URL, at most MAX_SITE_MAP."""
    out, seen = [], set()
    for page in raw if isinstance(raw, list) else []:
        page = page if isinstance(page, dict) else {}
        url = _text(page.get("url"))
        if not url.lower().startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        row = {"asset_id": _text(str(page.get("asset_id") or "")), "url": url, "title": _text(page.get("title")), "cluster_id": _text(str(page.get("cluster_id") or ""))}
        out.append({k: v for k, v in row.items() if v})
        if len(out) >= MAX_SITE_MAP:
            break
    return out


def _utm(raw: Any, motion: str) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    src, med = raw.get("source_by_channel"), raw.get("medium_by_channel")
    rules = {"source_by_channel": {str(k): str(v) for k, v in src.items() if v} if isinstance(src, dict) else {}, "medium_by_channel": {str(k): str(v) for k, v in med.items() if v} if isinstance(med, dict) else {},
             "campaign_pattern": _text(raw.get("campaign_pattern")), "motion": motion}
    return {k: v for k, v in rules.items() if v}


def _missing(out: dict[str, Any]) -> list[str]:
    def get(path: str) -> Any:
        cur: Any = out
        for part in path.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
        return cur

    return [p for p in REQUIRED if not get(p)]


def build(src: Source) -> dict[str, Any]:
    """The input for one page or article package, from ``src.old`` (the CRM's existing payload: piece, approver, approved_at, cta, expected_page_url, utm_rules, site_map). ``crm_run_id`` is added by the sender.
    Raises ``Refused`` naming the missing field(s), an empty site_map, an e-mail address in a header field, or a payload over Studio's budget, before any call."""
    old = src.old
    piece = old.get("piece") if isinstance(old.get("piece"), dict) else {}
    approver = old.get("approver") if isinstance(old.get("approver"), dict) else {}
    cta = old.get("cta") if isinstance(old.get("cta"), dict) else {}
    motion = _text(old.get("sales_motion")) or _text(old.get("motion")) or _text((old.get("utm_rules") or {}).get("motion"))
    out: dict[str, Any] = {
        "channel": src.channel, "channel_type": src.channel_type, "step": STEP, "format": FORMATS.get(_text(piece.get("kind") or src.kind), "article"),
        "piece": {k: v for k, v in {"title": _text(piece.get("title")), "body_md": _text(piece.get("body") or piece.get("body_md")), "kind": _text(piece.get("kind") or src.kind), "slug": _text(piece.get("slug")), "channel": _text(piece.get("channel")) or src.channel}.items() if v},
        "approver": {k: v for k, v in {"id": _handle(approver.get("id")), "name": _text(approver.get("name"))}.items() if v},
        "approved_at": _text(old.get("approved_at")), "cta": {k: v for k, v in {"route": _text(cta.get("route")), "destination_url": _text(cta.get("destination_url"))}.items() if v},
        "expected_page_url": _text(old.get("expected_page_url")), "payload_spec": dict(PAYLOAD_SPEC), "utm_rules": _utm(old.get("utm_rules"), motion), "site_map": _site_map(old.get("site_map")),
    }
    out = {k: v for k, v in out.items() if v or k == "site_map"}
    if not out.get("cta", {}).get("route") or not out.get("cta", {}).get("destination_url"):
        raise Refused("Not sent to Studio: this page needs a call to action: where it points (a route name such as demo_request) and its link. Set both on the piece or the channel first. Nothing was spent.")
    gone = _missing(out) + ([] if isinstance(old.get("site_map"), list) else ["site_map (must be a list, an empty one is fine)"])
    if "expected_page_url" in gone:
        raise Refused("Not sent to Studio: missing expected_page_url (the page's live address). Set the channel's Live address pattern (channel setup, Destination and publishing, for example https://beacon.li/blog/{slug}) or the piece's Post address, and the piece needs a title or a slug (the address is made from it). Nothing was spent.")
    if gone:
        raise Refused(f"Not sent to Studio: missing {', '.join(gone)}. Nothing was spent.")
    if EMAIL.search(out["approver"]["name"]) or any(EMAIL.search(str(v)) for v in (out["channel"], out["piece"].get("title", ""), out["cta"]["destination_url"], out["expected_page_url"])):
        raise Refused("Not sent to Studio: an e-mail address is in a field that goes to Studio (approver name, title, channel or a link). Nothing was spent.")
    if hit := MARKERS.search(out["piece"].get("body_md", "") + out["piece"].get("title", "")):
        raise Refused(f"Not sent to Studio: the piece still has '{hit.group(0)}'. Nothing was spent.")
    if SECRET_WORDS.search(str(out)):
        raise Refused("Not sent to Studio: the input holds what looks like a token. Nothing was spent.")
    if (n := size_of(out)) > MAX_CHARS:
        raise Refused(f"Not sent to Studio: the input is too large ({n:,} characters, the packager's limit is {MAX_CHARS:,}). Nothing was spent.")
    return out


@dataclass(frozen=True)
class Framed:
    """What a Framer Packager answer means. ``package`` is set only for a usable package (kept whole, as Studio sent it); otherwise ``blocked`` says why and ``status`` is partial or failed."""
    status: str  # "packaged" | "blocked" | "failed"
    package: dict[str, Any] | None
    blocked: str | None
    warnings: list[str] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)
    screen: list[tuple[str, str]] = field(default_factory=list)  # label, value rows for the Publish screen


def _problems(package: dict[str, Any]) -> tuple[str | None, list[str]]:
    """(why the package is unusable, notes about it). Unusable: not the framer target, no title, slug or body_html, a marker left in the page. Notes: an over-long slug or meta, no FAQ, no internal links, no final URL, no author."""
    payload = package.get("payload") if isinstance(package.get("payload"), dict) else {}
    if package.get("target") != "framer":
        return f"the package target is '{package.get('target')}', not framer", []
    if gone := [k for k in ("title", "slug", "body_html") if not _text(payload.get(k))]:
        return f"the package payload has no {', '.join(gone)}", []
    if (hit := MARKERS.search(str(payload.get("body_html")) + str(payload.get("title")))):
        return f"the page text still has '{hit.group(0)}'", []
    notes = [f"payload.{k} is {len(_text(payload.get(k)))} characters (limit {n})" for k, n in LIMITS.items() if k != "meta_title" and len(_text(payload.get(k))) > n]
    if (size := len(_text(payload.get("meta_title")))) > LIMITS["meta_title"]:
        notes.append(f"payload.meta_title is {size} characters; about {LIMITS['meta_title']} is the guide, and search results may cut a longer one off")
    notes += [f"no {k.replace('_', ' ')}" for k in ("faq", "internal_links") if not payload.get(k)]
    notes += [f"no {k}" for k in ("final_url_expected", "utm_links", "json_ld") if not package.get(k)]
    if not payload.get("author"):
        notes.append("no author: a person must name the byline")
    return None, notes


def read(result: Any) -> Framed:
    """The Framer Packager's answer (envelope as a dict or JSON text). Blocked or partial: no package, the reason kept. Succeeded without a package, or with an unusable one: blocked with the reason, never the raw envelope."""
    env = v2_results.unwrap(result)
    if env is None:
        return Framed("failed", None, "The answer is not a Studio v2 envelope")
    if env.status in ("failed", "error"):
        return Framed("failed", None, v2_results.failure_reason(env))
    packed = v2_results.package_from(env.result, env.status, env.errors)
    questions = v2_results._words(env.result.get("open_questions"))  # noqa: SLF001 - the shared plain-words reader
    if packed.package is None:
        return Framed("blocked", None, packed.blocked, open_questions=questions)
    why, notes = _problems(packed.package)
    if why:
        return Framed("blocked", None, f"The framer package is unusable: {why}", open_questions=questions)
    payload = packed.package["payload"]
    rows = [("Page title", payload["title"]), ("Slug", payload["slug"]), ("Expected address", str(packed.package.get("final_url_expected") or "")), ("Author", str(payload.get("author") or "not named")),
            ("FAQ entries", str(len(payload.get("faq") or []))), ("Internal links", str(len(payload.get("internal_links") or []))), ("Tracked links", str(len(packed.package.get("utm_links") or [])))]
    return Framed("packaged", packed.package, None, warnings=notes, open_questions=questions, screen=rows)
