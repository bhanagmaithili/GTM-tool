"""ai_answers (AI answers (AEO) monitor, Studio agent 6ae9adcf…): what the monitor is told, built from BeaconTrack at run time. Before this module the agent got only the generic query and answered
"missing required AEO Monitor inputs: run_date, items (answer_text, cited_urls), beacon_domains".

Sent (KEYS, nothing else): ``run_date``; ``items`` [{prompt, engine, answer_text, cited_urls}] (the LAST finished week's answers, the newest answer for each prompt and engine); ``beacon_domains``; ``competitors`` (typed on the channel under
AI-answers tracking); ``engines`` (the ticked ones); ``prompts`` (the tracked prompt texts); ``callback`` (the answer format). The numbers are read from BeaconTrack by this one function ``prepare``: ``inputs`` (what audits_run sends) and
``dry_run`` (the preflight, key names and sizes only, never values) both call it, so the preview can never differ from the run. A refusal is the ``skip`` string, in the exact words of the approved mock (screen 6); audits_run saves it
as the run's reason, no paid Studio call is made. Read only: nothing is written to BeaconTrack or the CRM.

Output: ``fingerprint(prompt, engine)`` is the gap's identity (one finding per prompt and engine); ``normalise_output`` gives every gap finding that fingerprint. The AEO numbers are written by aeo_metrics as before.
UNVERIFIED against the real BeaconTrack tables until Data's read (PHASE2-PILOT-INPUT-SHAPES-22NOV.md) is matched: the column names are looked up by integrations/beacontrack.py's lists.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import beacontrack as bt
from gtm.integrations.brevo import ToolError
from gtm.modules.marketing_plan import aeo_metrics
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.tool_sync import beacontrack_spec

CHANNEL = "AI answers (AEO)"
SECTION = "AI-answers tracking"
KEYS = ("run_date", "items", "beacon_domains", "competitors", "engines", "prompts", "callback")  # the one list to change when the agent's contract says otherwise
LIMIT = 60_000  # characters of the whole input; to confirm with the Marketing agent's Studio-side answer (hand G)
ANSWER_CHARS = (2000, 1000, 500, 250)  # an answer is cut to the first length that makes the whole input fit
BEACON_DOMAINS = ["beacon.li"]
ENGINES = ("ChatGPT", "Claude", "Google AI Overviews")  # ticked when the channel has not picked (Perplexity and Gemini are not read yet)
DISPLAY = {"chatgpt": "ChatGPT", "openai": "ChatGPT", "claude": "Claude", "google_ai_overviews": "Google AI Overviews", "google_aio": "Google AI Overviews", "google_ai_overview": "Google AI Overviews", "perplexity": "Perplexity", "gemini": "Gemini"}
CALLBACK = ("Answer with {findings:[{title, detail, prompt, engine, cited_instead:[addresses], severity, fingerprint, url}], summary, complete: true only if you read every item you were sent, checked: [count], "
            "engines:[{engine, prompts_checked, mentioned, cited, checked_on}]}. A gap is a prompt where an answer cites a competitor and not one of beacon_domains. Keep findings short.")

# The exact words of the approved mock (screen 6); builders may not change them without Reqs.
NOT_CONNECTED = "Monitor not run: BeaconTrack is not connected. Nothing was sent and nothing was spent."
NO_COMPETITORS = "Gaps cannot be found: no competitors are set. Add them under AI-answers tracking."
EMPTY_LIST = "Needs input: the answer list was empty. The preflight shows what was sent. No paid run was made."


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


def _list(text: Any) -> list[str]:
    return [t for t in dict.fromkeys(p.strip() for p in re.split(r"[,;\n]", text if isinstance(text, str) else "")) if t]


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


def fingerprint(prompt: str, engine: str) -> str:
    """One gap = one prompt on one engine; the same pair always gives the same fingerprint."""
    key = f"{' '.join(prompt.lower().split())}|{aeo_metrics.engine_slug(DISPLAY.get(aeo_metrics.engine_slug(engine), engine))}"
    return "aeo-gap-" + hashlib.sha1(key.encode()).hexdigest()[:16]  # noqa: S324 - an identity, not a secret


def _pick_latest(rows: list[dict[str, Any]], columns: list[str]) -> list[dict[str, Any]]:
    when = bt.pick(columns, bt.DATE_COLUMNS)
    return sorted(rows, key=lambda r: str(r.get(when) or "")) if when else rows


def build_items(rows: list[dict[str, Any]], columns: list[str], prompt_rows: list[dict[str, Any]], prompt_columns: list[str], engines: list[str]) -> tuple[list[dict[str, Any]], list[str]]:
    """(items, problems): for each prompt and engine the newest answer's text and the addresses cited across the week. ``problems`` names a column that is missing (the preflight shows it)."""
    engine_col, answer_col, cited_col, prompt_col = (bt.pick(columns, w) for w in (bt.ENGINE_COLUMNS, bt.ANSWER_COLUMNS, bt.CITED_COLUMNS, bt.PROMPT_COLUMNS))
    problems = [f"the answers table has no {label} column" for label, col in (("engine", engine_col), ("answer text", answer_col), ("prompt", prompt_col)) if col is None]
    if problems:
        return [], problems
    key_col, text_col = bt.pick(prompt_columns, bt.PROMPT_KEY_COLUMNS), bt.pick(prompt_columns, bt.PROMPT_TEXT_COLUMNS)
    texts = {str(p.get(key_col)): str(p.get(text_col) or "").strip() for p in prompt_rows if key_col and text_col and p.get(key_col) is not None}
    chosen: dict[tuple[str, str], dict[str, Any]] = {}
    for row in _pick_latest(rows, columns):  # later rows overwrite earlier ones: the newest answer wins
        raw = row.get(prompt_col)
        prompt = texts.get(str(raw)) or (str(raw).strip() if isinstance(raw, str) and not str(raw).isdigit() else "")
        engine = DISPLAY.get(aeo_metrics.engine_slug(row.get(engine_col)), str(row.get(engine_col) or "").strip())
        answer = str(row.get(answer_col) or "").strip()
        if prompt and answer and engine in engines:
            urls = bt.url_list(row.get(cited_col)) if cited_col else []
            before = chosen.get((prompt, engine))
            chosen[(prompt, engine)] = {"prompt": prompt, "engine": engine, "answer_text": answer, "cited_urls": list(dict.fromkeys([*(before["cited_urls"] if before else []), *urls]))[:bt.MAX_URLS]}  # the newest answer's text; every address cited in the week (BeaconTrack keeps ONE cited_url per answer row)
    return sorted(chosen.values(), key=lambda i: (i["prompt"], i["engine"])), []


def _size(data: dict[str, Any]) -> int:
    return len(json.dumps(data, default=str))


def _fit(data: dict[str, Any]) -> dict[str, Any]:
    """Shorten every answer until the input fits LIMIT; if even the shortest does not, drop whole prompts from the end (never half a prompt)."""
    items = data["items"]
    for cap in ANSWER_CHARS:
        data["items"] = [{**i, "answer_text": i["answer_text"][:cap]} for i in items]
        if _size(data) <= LIMIT:
            return data
    while data["items"] and _size(data) > LIMIT:
        last = data["items"][-1]["prompt"]
        data["items"] = [i for i in data["items"] if i["prompt"] != last]
    return data


async def prepare(session: AsyncSession, today: date | None = None) -> tuple[dict[str, Any], str | None, list[str]]:
    """THE gate and the builder: (data, skip, problems). ``skip`` is the refusal in the mock's words (nothing is sent, nothing spent); ``problems`` are plain notes for the preflight. Both the run and the preview come through here."""
    today = today or date.today()
    client = await beacontrack_spec.client_of(session)
    if client is None or not client.answers_table:
        return {}, NOT_CONNECTED, []
    section = await _tracking(session)
    competitors = _list(section.get("competitors"))
    if not competitors:
        return {}, NO_COMPETITORS, []
    monday = last_monday(today)
    try:
        rows, columns = await client.week_answers(monday)
        prompt_rows, prompt_columns = await client.prompts()
    except ToolError as why:
        return {}, unreadable(str(why)), []
    if not rows:
        return {}, no_answers(monday), []
    engines = engines_of(section)
    items, problems = build_items(rows, columns, prompt_rows, prompt_columns, engines)
    if not items:
        return {}, EMPTY_LIST, problems or [f"{len(rows)} answers were read for the week of {monday.isoformat()}, none was usable for the ticked engines ({', '.join(engines)})"]
    prompts = list(dict.fromkeys([p for p in (str(r.get(bt.pick(prompt_columns, bt.PROMPT_TEXT_COLUMNS)) or "").strip() for r in prompt_rows if r.get("active") is not False) if p] or [i["prompt"] for i in items]))[:200]
    data = _fit({"run_date": today.isoformat(), "items": items, "beacon_domains": list(BEACON_DOMAINS), "competitors": competitors, "engines": engines, "prompts": prompts, "callback": CALLBACK})
    notes = [f"week of {monday.isoformat()}", f"{len(rows)} answers read", f"{len(data['items'])} of {len(items)} items sent"]
    return {k: v for k, v in data.items() if k in KEYS}, None, [*problems, *notes]


async def inputs(session: AsyncSession, subject: dict | None, event: dict | None) -> tuple[dict[str, Any], str | None]:
    """audits_inputs.build calls this: (data merged into the audit's query, skip reason)."""
    data, skip, _notes = await prepare(session)
    return data, skip


async def dry_run(session: AsyncSession, today: date | None = None) -> dict[str, Any]:
    """The preflight: what would be sent, as key names and character counts (no values), the refusal if there is one, and notes. The same ``prepare`` as the run."""
    data, skip, notes = await prepare(session, today)
    return {"audit": "ai_answers", "keys": {k: len(json.dumps(v, default=str)) for k, v in data.items()}, "total_chars": _size(data), "limit": LIMIT, "items": len(data.get("items") or []), "refusal": skip, "notes": notes}


def _cited_instead(item: dict[str, Any]) -> list[str]:
    raw = item.get("cited_instead")
    return [str(c).strip() for c in (raw if isinstance(raw, list) else bt.url_list(raw) if raw else []) if str(c).strip()]


def gap_finding(item: dict[str, Any]) -> dict[str, Any]:
    """One gap as the CRM files it (hand D reads these words): title = the prompt text; the FIRST line of the detail is exactly ``Engine: <engine>. Cited instead: <A>, <B>.`` (``none`` when nothing is named), the agent's own text follows;
    fingerprint = prompt + engine; meta.engine and meta.cited_instead where findings.apply keeps them. Run twice it gives the same finding."""
    prompt, engine = str(item["prompt"]).strip(), str(item["engine"]).strip()
    first = f"Engine: {engine}. Cited instead: {', '.join(_cited_instead(item)) or 'none'}."
    rest = str(item.get("detail") or "").strip()
    rest = rest if not rest.startswith(first) else rest[len(first):].strip()
    meta = {**(item.get("meta") if isinstance(item.get("meta"), dict) else {}), "engine": engine, "cited_instead": _cited_instead(item)}
    return {**item, "title": prompt, "detail": f"{first}\n{rest}" if rest else first, "fingerprint": fingerprint(prompt, engine), "meta": meta}


def normalise_output(out: dict[str, Any]) -> dict[str, Any]:
    """The agent's answer with every gap finding (one that names a prompt and an engine) in the CRM's gap shape (see ``gap_finding``): one finding per gap, a repeat run updates it, never doubles it. Other findings keep what they have."""
    found = [gap_finding(i) if isinstance(i, dict) and str(i.get("prompt") or "").strip() and str(i.get("engine") or "").strip() else i for i in out.get("findings") or []]
    return {**out, "findings": found}
