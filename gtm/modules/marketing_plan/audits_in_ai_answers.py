"""ai_answers (AI answers (AEO) monitor, Studio agent 6ae9adcf… "Marketing AEO Monitor Agent"): what it is told, built from BeaconTrack at run time, and what its answer means. The contract is the Marketing agent's (PHASE2-STUDIO-CONTRACTS-23NOV.md, POINT 1).
The agent asks no AI engine anything: it reads answers handed to it as text, two items at most per call. So the CRM collects them (BeaconTrack, read only), picks a BOUNDED set, and sends them in chunks of 2.

INPUT per call (``query_of``): ``crm_run_id`` (never ``run_id``: that key switches the agent to a card-check reply), ``run_date``, ``items`` [{question_id, question, engine (chatgpt|perplexity|gemini|claude|google_aio|exa), answer_text (whole, never cut; an answer over 6,000 chars is not sent),
cited_urls[], previous (null: the CRM keeps no earlier answer)}] (<= 2), ``beacon_domains``, ``approved_facts`` (short true statements, required), ``tracked_vendors`` (the channel's competitor NAMES). Nothing else is sent.
SCOPE (``plan``): the last finished week's newest answer for each prompt and engine; only those where Beacon was NOT cited; best priority first; at most ITEMS_PER_RUN (6 = 3 calls). The rest are counted in the notes, not sent.
ONE GATE: ``prepare`` builds it all; ``inputs`` (what audits_run sends) and ``dry_run`` (the preflight: key names and sizes, never values) both call it. A refusal is the ``skip`` string in the mock's words (screen 6): no paid call.
OUTPUT (``derive``): the agent answers {status, results:[{question_id, engine, beacon_cited, winning_sources, vendors_named, alert, opportunity, ...}], open_questions, reason}. The CRM derives {findings, summary, complete, checked}: a GAP is a result with
beacon_cited false AND (a winning source on a tracked competitor's domain OR the agent's vendors_named has a tracked competitor's name, any case): BeaconTrack stores no competitor address, so the name is what usually decides. Competitors are typed as ``Name (domain.com), Name2 (domain2.com)`` or by name alone. Finding: title = the question,
detail line 1 ``Engine: <engine>. Cited instead: <A>, <B>.``, fingerprint = question_id + engine, severity high when the agent raises its alert. The run is never ``complete`` (it checks a bounded set, so nothing is closed as fixed by it); ``checked`` lists the pairs
returned. No per-engine numbers are derived from it: the set is only the pairs where Beacon was not cited, and would skew the weekly totals BeaconTrack's own sync writes. Read only: nothing is written to BeaconTrack.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import beacontrack as bt
from gtm.integrations.brevo import ToolError
from gtm.modules.marketing_plan import aeo_metrics, audits_claims
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.tool_sync import beacontrack_spec

CHANNEL = "AI answers (AEO)"
SECTION = "AI-answers tracking"
KEYS = ("crm_run_id", "run_date", "items", "beacon_domains", "approved_facts", "tracked_vendors")  # the one list to change when the agent's contract changes
CHUNK = 2  # the agent takes at most 2 items per call
ITEMS_PER_RUN = 6  # a bounded run: 3 calls
ANSWER_CHARS = 6000
FACTS, FACT_CHARS = 25, 300
BEACON_DOMAINS = ["beacon.li"]
ENGINES = ("ChatGPT", "Claude", "Google AI Overviews")  # ticked when the channel has not picked
DISPLAY = {"chatgpt": "ChatGPT", "openai": "ChatGPT", "claude": "Claude", "google_ai_overviews": "Google AI Overviews", "google_aio": "Google AI Overviews", "google_ai_overview": "Google AI Overviews", "perplexity": "Perplexity", "gemini": "Gemini", "exa": "Exa"}
WIRE = {"ChatGPT": "chatgpt", "Claude": "claude", "Google AI Overviews": "google_aio", "Perplexity": "perplexity", "Gemini": "gemini", "Exa": "exa"}  # the six names the agent accepts
SHOWN = {v: k for k, v in WIRE.items()}
FLAG_COLUMNS = ("cited", "brand_cited", "is_cited", "beacon_cited")  # the yes/no "was Beacon cited" column (BeaconTrack: ``cited``, a boolean); without one, an address on a Beacon domain in cited_urls counts

# The exact words of the approved mock (screen 6); builders may not change them without Reqs.
NOT_CONNECTED = "Monitor not run: BeaconTrack is not connected. Nothing was sent and nothing was spent."
NO_COMPETITORS = "Gaps cannot be found: no competitors are set. Add them under AI-answers tracking."
EMPTY_LIST = "Needs input: the answer list was empty. The preflight shows what was sent. No paid run was made."
TOO_LONG = "Monitor not run: every answer last week is longer than the agent accepts (6,000 characters). Nothing was spent."
NOTHING_TO_CHECK = "Monitor not run: every answer last week already cited Beacon, so there is nothing to check. Nothing was spent."  # not in the mock yet: Reqs to confirm the words


def no_answers(monday: date) -> str:
    return f"Monitor not run: BeaconTrack returned no answers for the week of {monday.day} {monday.strftime('%b')}. Nothing was spent."


def unreadable(why: str) -> str:
    return f"Monitor not run: BeaconTrack could not be read ({why.rstrip('.')}). Nothing was spent."


def needs_input(missing: str) -> str:
    """The agent (or the preflight) says an input is missing: the mock's wording, naming it."""
    return f"Needs input: {missing} was not provided. The preflight shows what was sent. No paid run was made."


def last_monday(today: date) -> date:
    """The Monday of the last FINISHED week (Monday to Sunday)."""
    return today - timedelta(days=today.weekday() + 7)


@dataclass(frozen=True)
class Competitor:
    name: str
    domain: str | None = None


def _host(value: str) -> str:
    text = value.strip().lower()
    return (urlparse(text if "//" in text else "//" + text).hostname or "").removeprefix("www.")


def competitors_of(text: Any) -> list[Competitor]:
    """``Name (domain.com), Name2 (domain2.com)`` (commas, semicolons or new lines); a bare name has no domain; a bare ``domain.com`` is a competitor named by its domain."""
    out: dict[str, Competitor] = {}
    for part in re.split(r"[,;\n]", text if isinstance(text, str) else ""):
        part = part.strip()
        if not part:
            continue
        match = re.match(r"^(.*?)\s*\(([^)]*)\)\s*$", part)
        name, domain = (match.group(1).strip(), _host(match.group(2))) if match else (part, "")
        if not match and "." in part and " " not in part:
            name, domain = part, _host(part)
        if name:
            out.setdefault(name.lower(), Competitor(name, domain or None))
    return list(out.values())


async def _tracking(session: AsyncSession) -> dict[str, Any]:
    """The channel's AI-answers tracking section as saved (setup["sections"][...]); empty when nothing is saved."""
    channel = await session.scalar(select(ChannelRecord).where(ChannelRecord.name == CHANNEL).limit(1))
    sections = (channel.setup or {}).get("sections") if channel is not None and isinstance(channel.setup, dict) else None
    section = (sections or {}).get(SECTION)
    return section if isinstance(section, dict) else {}


def engines_of(section: dict[str, Any]) -> list[str]:
    picked = section.get("engines")
    names = [DISPLAY.get(aeo_metrics.engine_slug(e), str(e).strip()) for e in picked if str(e).strip()] if isinstance(picked, list) else []
    return list(dict.fromkeys(names)) or list(ENGINES)


def fingerprint(question_id: str, engine: str) -> str:
    """One gap = one question on one engine; the same pair always gives the same fingerprint."""
    key = f"{' '.join(str(question_id).lower().split())}|{aeo_metrics.engine_slug(WIRE.get(DISPLAY.get(aeo_metrics.engine_slug(engine), engine), engine))}"
    return "aeo-gap-" + hashlib.sha1(key.encode()).hexdigest()[:16]  # noqa: S324 - an identity, not a secret


def _yes(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value > 0
    return str(value or "").strip().lower() in ("true", "t", "yes", "y", "1")


def _beacon_url(urls: list[str]) -> bool:
    return any(h == d or h.endswith("." + d) for h in (_host(u) for u in urls) for d in BEACON_DOMAINS)


def _pick_latest(rows: list[dict[str, Any]], columns: list[str]) -> list[dict[str, Any]]:
    when = bt.pick(columns, bt.DATE_COLUMNS)
    return sorted(rows, key=lambda r: str(r.get(when) or "")) if when else rows


def build_items(rows: list[dict[str, Any]], columns: list[str], prompt_rows: list[dict[str, Any]], prompt_columns: list[str], engines: list[str]) -> tuple[list[dict[str, Any]], list[str]]:
    """(items, problems): for each prompt and engine the newest answer's text, the addresses cited across the week and whether any answer cited Beacon (``beacon_cited``, kept for the selection, not sent). ``question_id`` is the tracked query's id
    (a stable ``q-<hash>`` of the text when the prompt is not in the tracked list). ``problems`` names a column that is missing (the preflight shows it)."""
    engine_col, answer_col, cited_col, prompt_col = (bt.pick(columns, w) for w in (bt.ENGINE_COLUMNS, bt.ANSWER_COLUMNS, bt.CITED_COLUMNS, bt.PROMPT_COLUMNS))
    flag_col = bt.pick(columns, FLAG_COLUMNS)
    problems = [f"the answers table has no {label} column" for label, col in (("engine", engine_col), ("answer text", answer_col), ("prompt", prompt_col)) if col is None]
    if problems:
        return [], problems
    key_col, text_col, pri_col = bt.pick(prompt_columns, bt.PROMPT_KEY_COLUMNS), bt.pick(prompt_columns, bt.PROMPT_TEXT_COLUMNS), bt.pick(prompt_columns, ("priority",))
    texts = {str(p.get(key_col)): str(p.get(text_col) or "").strip() for p in prompt_rows if key_col and text_col and p.get(key_col) is not None}
    by_text = {str(p.get(text_col) or "").strip(): p for p in prompt_rows if text_col}
    off = {str(p.get(text_col) or "").strip() for p in prompt_rows if text_col and p.get("active") is False}  # an inactive tracked prompt is not checked
    chosen: dict[tuple[str, str], dict[str, Any]] = {}
    for row in _pick_latest(rows, columns):  # later rows overwrite earlier ones: the newest answer wins
        raw = row.get(prompt_col)
        prompt = texts.get(str(raw)) or (str(raw).strip() if isinstance(raw, str) and not str(raw).isdigit() else "")
        engine = DISPLAY.get(aeo_metrics.engine_slug(row.get(engine_col)), str(row.get(engine_col) or "").strip().lower())  # a known engine by its display name; any other value stays, lower case
        answer = str(row.get(answer_col) or "").strip()
        if prompt and answer and engine in engines and prompt not in off:
            urls = bt.url_list(row.get(cited_col)) if cited_col else []
            before = chosen.get((prompt, engine))
            urls = list(dict.fromkeys([*(before["cited_urls"] if before else []), *urls]))[:bt.MAX_URLS]  # every address cited in the week (BeaconTrack keeps ONE cited_url per answer row)
            seen = bool(before and before["beacon_cited"]) or (_yes(row.get(flag_col)) if flag_col else False)
            known = by_text.get(prompt) or {}
            qid = str(known.get(key_col)) if key_col and known.get(key_col) is not None else "q-" + hashlib.sha1(prompt.lower().encode()).hexdigest()[:12]  # noqa: S324 - an id, not a secret
            priority = known.get(pri_col) if pri_col and isinstance(known.get(pri_col), (int, float)) else 0
            chosen[(prompt, engine)] = {"question_id": qid, "question": prompt, "engine": WIRE.get(engine, engine), "answer_text": answer, "cited_urls": urls, "previous": None,
                                        "beacon_cited": seen or (not flag_col and _beacon_url(urls)), "priority": priority}
    return sorted(chosen.values(), key=lambda i: (i["question"], i["engine"])), []


def names_competitor(item: dict[str, Any], vendors: list[Competitor]) -> bool:
    """Does the answer text name a tracked competitor (its name, or its domain), in any case?"""
    text = item["answer_text"].lower()
    return any(v.name.lower() in text or (v.domain and v.domain in text) for v in vendors)


def select_items(items: list[dict[str, Any]], vendors: list[Competitor] | None = None, cap: int = ITEMS_PER_RUN) -> list[dict[str, Any]]:
    """Only the pairs where Beacon was not cited AND whose whole answer fits what the agent accepts (never cut). First those whose answer names a tracked competitor (only they can be a gap), then the rest; each by tracked priority, at most ``cap``."""
    fit = (i for i in items if not i["beacon_cited"] and len(i["answer_text"]) <= ANSWER_CHARS)
    return sorted(fit, key=lambda i: (not names_competitor(i, vendors or []), -i["priority"], i["question"], i["engine"]))[:cap]


def sent(item: dict[str, Any]) -> dict[str, Any]:
    return {k: item[k] for k in ("question_id", "question", "engine", "answer_text", "cited_urls", "previous")}


def _size(data: dict[str, Any]) -> int:
    return len(json.dumps(data, default=str))


@dataclass
class Plan:
    base: dict[str, Any]  # run_date, beacon_domains, approved_facts, tracked_vendors
    items: list[dict[str, Any]] = field(default_factory=list)
    available: int = 0  # pairs read this week
    candidates: int = 0  # pairs where Beacon was not cited
    named: int = 0  # of those, the pairs whose answer names a tracked competitor
    notes: list[str] = field(default_factory=list)

    @property
    def chunks(self) -> list[list[dict[str, Any]]]:
        return [self.items[n:n + CHUNK] for n in range(0, len(self.items), CHUNK)]

    def query_of(self, n: int, crm_run_id: Any = None) -> dict[str, Any]:
        """The n-th call's input. ``crm_run_id`` is the audit run's id (never a key named run_id)."""
        data = {**({"crm_run_id": str(crm_run_id)} if crm_run_id else {}), **self.base, "items": [sent(i) for i in self.chunks[n]]}
        return {k: v for k, v in data.items() if k in KEYS}


async def _facts(session: AsyncSession) -> list[str]:
    rows = (await audits_claims.inputs(session, "ai_answers")).get("approved_facts") or []
    return [t[:FACT_CHARS] for t in (str(r.get("text") or "").strip() for r in rows if isinstance(r, dict)) if t][:FACTS]


async def plan(session: AsyncSession, today: date | None = None) -> tuple[Plan | None, str | None, list[str]]:
    """THE gate and the builder: (plan, skip, problems). ``skip`` is the refusal in the mock's words (nothing is sent, nothing spent); ``problems`` are plain notes for the preflight."""
    today = today or date.today()
    client = await beacontrack_spec.client_of(session)
    if client is None or not client.answers_table:
        return None, NOT_CONNECTED, []
    section = await _tracking(session)
    vendors = competitors_of(section.get("competitors"))
    if not vendors:
        return None, NO_COMPETITORS, []
    monday = last_monday(today)
    try:
        rows, columns = await client.week_answers(monday)
        prompt_rows, prompt_columns = await client.prompts()
    except ToolError as why:
        return None, unreadable(str(why)), []
    if not rows:
        return None, no_answers(monday), []
    engines = engines_of(section)
    items, problems = build_items(rows, columns, prompt_rows, prompt_columns, engines)
    if not items:
        return None, EMPTY_LIST, problems or [f"{len(rows)} answers were read for the week of {monday.isoformat()}, none was usable for the ticked engines ({', '.join(engines)})"]
    picked = select_items(items, vendors)
    named = sum(1 for i in items if not i["beacon_cited"] and names_competitor(i, vendors))
    long = sum(1 for i in items if not i["beacon_cited"] and len(i["answer_text"]) > ANSWER_CHARS)
    if not picked and long:
        return None, TOO_LONG, [f"week of {monday.isoformat()}", f"{long} answers skipped: longer than {ANSWER_CHARS:,} characters"]
    if not picked:
        return None, NOTHING_TO_CHECK, [f"week of {monday.isoformat()}", f"{len(items)} answers, all cited Beacon"]
    facts = await _facts(session)
    if not facts:
        return None, needs_input("approved facts"), ["the CRM has no approved fact to give the agent"]
    base = {"run_date": today.isoformat(), "beacon_domains": list(BEACON_DOMAINS), "approved_facts": facts, "tracked_vendors": [v.name for v in vendors]}
    built = Plan(base, picked, len(items), sum(1 for i in items if not i["beacon_cited"]), named, [*problems, f"{named} of {sum(1 for i in items if not i['beacon_cited'])} not-cited pairs name a tracked competitor", f"week of {monday.isoformat()}", f"{len(rows)} answers read", f"{len(picked)} of {len(items)} answers sent in {math.ceil(len(picked) / CHUNK)} calls (those where Beacon was not cited)", *([f"{long} answers skipped: longer than {ANSWER_CHARS:,} characters (never cut)"] if long else [])])
    return built, None, built.notes


async def prepare(session: AsyncSession, today: date | None = None) -> tuple[dict[str, Any], str | None, list[str]]:
    """(data, skip, problems) for the FIRST call (``inputs`` and ``dry_run`` read this): the whole plan is ``plan``."""
    built, skip, notes = await plan(session, today)
    return (built.query_of(0) if built else {}), skip, notes


async def inputs(session: AsyncSession, subject: dict | None, event: dict | None) -> tuple[dict[str, Any], str | None]:
    """audits_inputs.build calls this: (data merged into the audit's query, skip reason). The first call's input; the later calls come from ``plan``."""
    data, skip, _notes = await prepare(session)
    return data, skip


async def dry_run(session: AsyncSession, today: date | None = None) -> dict[str, Any]:
    """The preflight: what would be sent as key names and character counts (no values), how many calls, the refusal if there is one, and notes. The same ``plan`` as the run."""
    built, skip, notes = await plan(session, today)
    data = built.query_of(0) if built else {}
    return {"audit": "ai_answers", "keys": {k: len(json.dumps(v, default=str)) for k, v in data.items()}, "total_chars": _size(data), "items": len(built.items) if built else 0, "calls": len(built.chunks) if built else 0,
            "available": built.available if built else 0, "candidates": built.candidates if built else 0, "refusal": skip, "notes": notes}


def _domain_hit(source: Any, domains: set[str]) -> str:
    host = _host(str(source.get("domain") or source.get("url") or "")) if isinstance(source, dict) else ""
    return host if host and any(host == d or host.endswith("." + d) for d in domains) else ""


def derive(out: dict[str, Any], vendors: list[Competitor], questions: dict[str, str] | None = None, stats: tuple[int, int] | None = None) -> dict[str, Any]:
    """The agent's answer as the CRM's findings answer (see the module note). ``questions`` maps question_id to the question text (the agent echoes only the id). An answer without ``results`` is returned unchanged."""
    results = out.get("results")
    if not isinstance(results, list):
        return out
    questions, domains = questions or {}, {v.domain for v in vendors if v.domain}
    found, pairs = [], []
    for r in (r for r in results if isinstance(r, dict) and str(r.get("question_id") or "").strip()):
        qid, engine = str(r["question_id"]).strip(), SHOWN.get(str(r.get("engine") or "").strip().lower(), str(r.get("engine") or "").strip())
        pairs.append(f"{qid}|{engine}")
        if r.get("beacon_cited") is not False:
            continue
        sources = [s for s in r.get("winning_sources") or [] if isinstance(s, dict)]
        said = {str(x).strip().lower() for x in r.get("vendors_named") or []}
        cited = [v.name for v in vendors if v.name.lower() in said or (v.domain and any(_domain_hit(s, {v.domain}) for s in sources))]  # BeaconTrack stores no competitor address, so the agent naming a tracked competitor is enough
        if not cited:
            continue  # Beacon was not cited, but no tracked competitor won or was named: not a gap
        where = "; ".join(f"{s.get('domain') or ''} ({s.get('type') or 'source'})" for s in sources if s.get("domain"))
        text = [f"Engine: {engine}. Cited instead: {', '.join(cited)}."] + ([f"Winning sources: {where}."] if where else []) + ([str(r["opportunity"]).strip()] if str(r.get("opportunity") or "").strip() else [])
        found.append({"title": questions.get(qid) or qid, "detail": "\n".join(text), "channel": CHANNEL, "severity": "high" if r.get("alert") is True else "medium", "fingerprint": fingerprint(qid, engine),
                      "url": next((str(s["url"]) for s in sources if s.get("url")), None), "meta": {"engine": engine, "cited_instead": cited, "question_id": qid}})
    asked = [q.strip() for q in (out.get("open_questions") or []) if str(q).strip()] if isinstance(out.get("open_questions"), list) else []
    shown = list(dict.fromkeys((questions.get(p.split("|")[0]) or p.split("|")[0])[:40] for p in pairs))
    summary = (f"{stats[0]} of {stats[1]} not-cited pairs name a tracked competitor; checked: {'; '.join(shown)}. " if stats else "") + f"Checked {len(pairs)} question and engine pairs: {len(found)} gap{'s' if len(found) != 1 else ''} found."
    return {**{k: v for k, v in out.items() if k != "results"}, "findings": found, "summary": summary, "complete": False, "checked": pairs, "notes": [str(q) for q in asked]}  # the agent's own questions (e.g. that a snippet is cut) are plain notes on the run, not warnings; never complete: a bounded set closes nothing as fixed


async def derive_output(session: AsyncSession, out: dict[str, Any]) -> dict[str, Any]:
    """``derive`` with what only the CRM knows: the channel's competitors and the question text of each id (read from BeaconTrack's tracked list; an id with no text is the title)."""
    if not isinstance(out.get("results"), list):
        return out
    vendors = competitors_of((await _tracking(session)).get("competitors"))
    questions: dict[str, str] = {}
    try:
        client = await beacontrack_spec.client_of(session)
        rows, columns = await client.prompts() if client is not None else ([], [])
        key, text = bt.pick(columns, bt.PROMPT_KEY_COLUMNS), bt.pick(columns, bt.PROMPT_TEXT_COLUMNS)
        questions = {str(r[key]): str(r[text]) for r in rows if key and text and r.get(key) is not None and r.get(text)}
    except ToolError:
        pass  # the title falls back to the id
    built, _skip, _notes = await plan(session)  # the same gate: how many not-cited pairs name a competitor (None when the plan cannot be rebuilt now)
    return derive(out, vendors, questions, (built.named, built.candidates) if built else None)


def normalise_output(out: dict[str, Any]) -> dict[str, Any]:
    """The hook audits_callback already calls (sync). A ``results`` answer needs ``derive_output`` (it reads the channel and BeaconTrack): unchanged here. An older findings answer: every finding that names a prompt and an engine gets the gap shape."""
    found = [gap_finding(i) if isinstance(i, dict) and str(i.get("prompt") or "").strip() and str(i.get("engine") or "").strip() else i for i in out.get("findings") or []]
    return {**out, "findings": found} if "findings" in out else out


def _cited_instead(item: dict[str, Any]) -> list[str]:
    raw = item.get("cited_instead")
    return [str(c).strip() for c in (raw if isinstance(raw, list) else bt.url_list(raw) if raw else []) if str(c).strip()]


def gap_finding(item: dict[str, Any]) -> dict[str, Any]:
    """A findings-shaped gap with a prompt and engine (the older answer shape): title = the prompt, detail line 1 ``Engine: <engine>. Cited instead: <A>, <B>.``, fingerprint = prompt + engine. Run twice it gives the same finding."""
    prompt, engine = str(item["prompt"]).strip(), str(item["engine"]).strip()
    first = f"Engine: {engine}. Cited instead: {', '.join(_cited_instead(item)) or 'none'}."
    rest = str(item.get("detail") or "").strip()
    rest = rest if not rest.startswith(first) else rest[len(first):].strip()
    meta = {**(item.get("meta") if isinstance(item.get("meta"), dict) else {}), "engine": engine, "cited_instead": _cited_instead(item)}
    return {**item, "title": prompt, "detail": f"{first}\n{rest}" if rest else first, "fingerprint": fingerprint(prompt, engine), "meta": meta}
