"""The AI answers drafter on the Marketing v2 workflow 'Mkt v2 AI Answer' (Studio agent slot ``marketing.agent.ai-answer``, workflow 6b0350baa4d8794dac055bc2, agent 6b035074a4d8794dac055ac0): a SHORT answer page that closes a citation gap. NOT the long-form
workflow (its smallest piece is about 2 000 words). Hand A (CP1). Two pure functions the registry plugs in; nothing here sends, writes or spends.

* ``build(src)``  the contract's input: ``format`` exactly ``answer``; ``brief{topic, reader, angle, proof_points[]}`` (all four REQUIRED: a missing one is refused BEFORE any call, naming it; ``call_to_action`` only when there is one); ``approved_facts`` (F1..Fn);
  ``client_permissions``; ``limits{min_words 150, max_words 600}``; ``own_pages [{url, title, summary}]`` (the Beacon pages the answer may link to; ``[]`` when none are known: the answer then carries no link); the author's voice samples when there are any.
  Never sent: notes, timing, planned_on, the site map, the source library, any contact or client data.
* ``read(result)``  the answer as the CRM's draft: the text, a title, and a readable notes block (length, claims used, open questions). Reasons it must NOT be taken as ready (no text, cut off, markers left, a link that is not one of the own pages) are returned
  as ``problems`` so the run is partial instead of stored.
The answer's exact key names are not in this repo's contract copy: the reader accepts ``answer_md`` | ``body_md`` | ``answer`` for the text and says 'no answer text' otherwise."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from gtm.modules.content_sequences import v2_inputs, v2_results
from gtm.modules.content_sequences.v2_common import ANSWER_LIMITS
from gtm.modules.content_sequences.v2_specs import BRIEF, Spec, budget_of

NAME = "ai-answer"
FORMAT = "answer"
MIN_WORDS, MAX_WORDS = ANSWER_LIMITS["min_words"], ANSWER_LIMITS["max_words"]  # one source: the checker is held to the same numbers (v2_common)
KEYS = ("crm_run_id", "channel", "channel_type", "step", "format", "brief", "voice", "limits", "approved_facts", "client_permissions", "own_pages")
SPEC = Spec(NAME, FORMAT, ("format", "channel", "approved_facts", *BRIEF), KEYS, limit=40_000)  # the lowest limit until Studio's own is known
MAX_OWN_PAGES = 40
LINK = re.compile(r"\]\((https?://[^)\s]+)\)|(?<![(\w])(https?://[^\s)>\]]+)")
BODY_KEYS = ("answer_md", "body_md", "answer")


@dataclass
class AiAnswerRead:
    title: str
    body: str
    history: str
    problems: list[str] = field(default_factory=list)  # why it must not be taken as ready; empty = it can go on to the check
    truncated: bool = False


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def own_pages(src: v2_inputs.Source) -> list[dict[str, str]]:
    """The Beacon pages the answer may link to, as the contract wants them ({url, title, summary}); only http(s) pages with a url, at most 40. None known: []."""
    raw = src.old.get("own_pages") if isinstance(src.old.get("own_pages"), list) else src.brief.get("own_pages")
    out = []
    for page in raw if isinstance(raw, list) else []:
        url = _text(page.get("url")) if isinstance(page, dict) else ""
        if url.startswith(("http://", "https://")):
            out.append({"url": url, "title": _text(page.get("title")), "summary": _text(page.get("summary"))})
    return out[:MAX_OWN_PAGES]


def scoped_facts(src: v2_inputs.Source, facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each approved fact WITH what limits its use, from what the CRM holds on it: the customer it is about (null for a Beacon-wide fact), ``one_customer_only`` (a customer's fact is never mixed with another customer's in one answer), the customer's permission
    flags in force (name_ok, quote_ok, numbers_ok, logo_ok) and its scope notes, and when the fact expires. The customer is the claims audit's display name (an anonymised customer is already its stand-in: a real name never goes)."""
    audit = src.old.get("claims_audit_inputs") if isinstance(src.old.get("claims_audit_inputs"), dict) else {}
    held = {str(f.get("fact_id")): f for f in audit.get("facts") or [] if isinstance(f, dict)}
    perms = {_text(p.get("client")).lower(): p for p in src.old.get("client_permissions") or [] if isinstance(p, dict)}
    out = []
    for fact in facts:
        record = held.get(str(src.fact_ids.get(fact["id"], "")), {})
        customer = _text(record.get("display_name"))
        item: dict[str, Any] = {**fact, "customer": customer or None, "one_customer_only": bool(customer)}
        if customer and (p := perms.get(customer.lower())):
            item["permissions"] = {k: bool(p.get(k)) for k in ("name_ok", "quote_ok", "numbers_ok", "logo_ok")}
            if notes := [str(n) for n in p.get("notes") or [] if str(n).strip()]:
                item["scope"] = "; ".join(notes)
        if _text(record.get("expires_on")):
            item["expires_on"] = _text(record.get("expires_on"))
        out.append(item)
    return out


def build(src: v2_inputs.Source) -> dict[str, Any]:
    """The drafter's input, or ``Refused`` (plain reason, nothing spent) naming the brief field that is missing or the size."""
    out = v2_inputs.generic_draft(SPEC, src)  # brief, approved facts as F1..Fn, client permissions, and every v2 gate: a missing required brief field is named here
    out["format"], out["limits"], out["own_pages"] = FORMAT, {"min_words": MIN_WORDS, "max_words": MAX_WORDS}, own_pages(src)
    out.pop("voice_style", None)
    out["approved_facts"] = scoped_facts(src, out["approved_facts"])
    if voice := (src.old.get("author_voice") or {}).get("samples"):
        samples = [s["text"] if isinstance(s, dict) else str(s) for s in voice if (s.get("text") if isinstance(s, dict) else s)]
        if samples:
            out["voice"] = {"samples": samples[:3]}
    if (n := v2_inputs.size_of(out)) > budget_of(SPEC):
        raise v2_inputs.Refused(f"Not sent to Studio: the input is too large ({n:,} characters). Nothing was spent.")
    return out


def read(result: dict[str, Any] | None, src: v2_inputs.Source | None = None) -> AiAnswerRead | None:
    """The drafter's ``result`` as a draft; None when it carries no answer text (not a drafter answer, or an empty one)."""
    r = result if isinstance(result, dict) else {}
    body = next((_text(r[k]) for k in BODY_KEYS if _text(r.get(k))), "")
    if not body:
        return None
    topic = _text((src.brief if src else {}).get("topic")) or (_text(src.theme) if src else "")
    title = _text(r.get("title")) or topic or " ".join(body.split()[:10])[:300]
    words = r.get("word_count") if isinstance(r.get("word_count"), int) else len(body.split())
    lines = [f"Length: {words} words (the brief asks for {MIN_WORDS} to {MAX_WORDS})"]
    for label, key in (("Claims used", "claims_used"), ("Open questions", "open_questions")):
        if items := v2_results._words(r.get(key)):  # noqa: SLF001
            lines.append(f"{label}: " + "; ".join(items))
    problems = []
    if r.get("truncated"):
        problems.append("The answer may be cut off.")
    if (marks := v2_results._words(r.get("markers_left"))) or r.get("markers_left") is True:  # noqa: SLF001
        problems.append("The answer still has markers to resolve" + (f" ({'; '.join(marks)})." if marks else "."))
    allowed = {p["url"].rstrip("/") for p in own_pages(src)} if src else set()
    stray = sorted({(m.group(1) or m.group(2)).rstrip("/.,") for m in LINK.finditer(body)} - allowed) if src else []
    if stray:
        problems.append("The answer links to a page that is not one of Beacon's own pages given to it: " + ", ".join(stray[:3]) + ".")
    return AiAnswerRead(title=title, body=body, history="\n".join(lines), problems=problems, truncated=bool(r.get("truncated")))
