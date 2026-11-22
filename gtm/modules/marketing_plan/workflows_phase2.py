"""Phase 2 pilot (AI answers, Technical SEO audit): the values the setup page SHOWS but never saves (read-only fields) and the preflight table. Reads only; nothing here writes, sends, posts or spends.

``readonly_values(session, section)``  computed text for a read-only field: BeaconTrack prompts watched, the Search Console property. Blank when unknown (the page says "not connected").
``preflight_rows(session, type_key)``  [{section, key, input, source, state, detail}]: what the monitor / audit needs, from the dry runs the two builders made: hand B's ``audits_in_ai_answers.dry_run(session)`` and hand C's
                                        ``audits_preflight.dry_run(session, "site")`` (imported lazily). A row is ready when its key was sent with a value, missing when it is absent, empty or named by the refusal, to_build only when the module does not exist
                                        (or its dry run failed: never 'ready' on a guess, never breaks the page). Both dry runs are the same gate the real run uses.
"""
from __future__ import annotations

import importlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.google_sync.models import GoogleSyncSettings
from gtm.modules.marketing_plan.metric_models import MetricValueRecord

NOT_CONNECTED = "Not connected"
SECTION = {"ai_answers": "AI-answers tracking", "audit": "Audit"}
ROWS: dict[str, tuple[tuple[str, str, str], ...]] = {  # type key -> (key, input, source)
    "ai_answers": (("run_date", "Run date", "BeaconTrack weekly read"), ("items", "Answers read (text and cited URLs)", "BeaconTrack"), ("beacon_domains", "Beacon's own domains", "Site map"),
                   ("tracked_vendors", "Competitors tracked", "This channel's setup")),  # the agent's contract has no engines key: the engines ticked only pick which answers are read (not a row)
    "audit": (("pages", "Pages (the list to audit)", "Site map and Search Console pages"), ("naming_rules", "Default meta and naming rules", "House style on the channel"),
              ("known_urls", "Approved facts and known URLs", "Approved facts; site map"), ("max_link_checks", "Maximum links to check", "Fixed at 50 per run")),
}
PREFIX = "gtm.modules.marketing_plan."
KEYS = {  # a row -> the keys of the agent's input it stands for (the audit's four rows: pages, naming rules + default meta, approved facts + known urls, the link-check limit)
    "pages": ("pages",), "naming_rules": ("site_default_meta", "naming_rules"), "known_urls": ("approved_facts", "known_urls"), "max_link_checks": ("max_link_checks",),
}
EMPTY = 2  # json size of [] {} "" : a key sent with nothing in it is not input


async def readonly_values(session: AsyncSession, section: str) -> dict[str, str]:
    """Computed text per read-only key of a section; '' when unknown."""
    if section == "AI-answers tracking":
        row = await session.scalar(select(MetricValueRecord).where(MetricValueRecord.metric_key == "beacontrack_prompts_tracked").order_by(MetricValueRecord.as_of.desc()).limit(1))
        text = f"{int(row.value)} prompts, read {row.as_of:%d %b}" if row is not None else ""
        return {"prompts_watched": text}
    if section == "Audit":
        site = await session.scalar(select(GoogleSyncSettings.gsc_site).limit(1))
        return {"property": site or ""}
    return {}


async def _dry_run(session: AsyncSession, type_key: str) -> dict[str, Any] | None:
    """The builder's dry run, or None when its module does not exist or fails (the rows then say to_build)."""
    try:
        if type_key == "ai_answers":
            return await importlib.import_module(PREFIX + "audits_in_ai_answers").dry_run(session)
        return await importlib.import_module(PREFIX + "audits_preflight").dry_run(session, "site")
    except (ImportError, AttributeError):
        return None
    except Exception:  # noqa: BLE001 - a failing dry run shows as not built, never breaks the page
        return None


def _refusal(dry: dict[str, Any]) -> tuple[str, str, str]:
    """(code, text, what_to_do) of the dry run's refusal; B's is a plain string, C's a {code, text, what_to_do}."""
    said = dry.get("refusal")
    if isinstance(said, dict):
        return str(said.get("code") or ""), str(said.get("text") or ""), str(said.get("what_to_do") or "")
    return "", str(said or ""), ""


def _stopped(key: str, type_key: str, dry: dict[str, Any]) -> tuple[str, str]:
    """The dry run refused BEFORE it built any key, so only the row(s) the refusal names are missing (with its words); the others are not checked yet and say what to fix first, never the same sentence on every row."""
    code, text, todo = _refusal(dry)
    low = text.lower()
    if type_key == "ai_answers":
        if "not connected" in low:
            named, passed, first = {"run_date", "items"}, set(), "connect BeaconTrack"
        elif "no competitors" in low:
            named, passed, first = {"tracked_vendors"}, set(), "add competitors under AI-answers tracking"
        else:  # connected and competitors set: the answers could not be read or were empty
            named, passed, first = {"items"}, {"tracked_vendors"}, "the answers row says what to fix"
    else:
        named, passed, first = ({"pages"} if code == "no_pages" else set()), set(), todo or text or "the audit's own message"
    if key in named:
        return "missing", text
    if key in passed:
        return "ready", "Set."
    return "to_build", f"Not checked yet: {first.rstrip('.')}."


def _state(key: str, type_key: str, input_name: str, dry: dict[str, Any]) -> tuple[str, str]:
    keys, missing = dry.get("keys") or {}, set(dry.get("missing") or ())
    if not keys and (dry.get("refusal") or type_key == "audit"):
        return _stopped(key, type_key, dry)
    wanted = KEYS.get(key, (key,))
    if gone := [k for k in wanted if k in missing or k not in keys]:
        return "missing", f"Needs input: {input_name.lower()} was not provided."
    if key != "max_link_checks" and (empty := [k for k in wanted if keys[k] <= EMPTY]):
        return "missing", f"Nothing to send for {', '.join(empty)}."
    return "ready", f"{sum(keys[k] for k in wanted):,} characters sent" if key != "max_link_checks" else "Fixed at 50 per run."


async def preflight_rows(session: AsyncSession, type_key: str | None) -> list[dict[str, Any]]:
    base = [{"section": SECTION.get(type_key or "", ""), "key": k, "input": i, "source": s, "state": "to_build", "detail": "Not built yet."} for k, i, s in ROWS.get(type_key or "", ())]
    dry = await _dry_run(session, type_key) if base else None
    if dry is None:
        return base
    rows = [{**r, **dict(zip(("state", "detail"), _state(r["key"], type_key or "", r["input"], dry), strict=True))} for r in base]
    calls, answers = int(dry.get("calls") or 0), int(dry.get("items") or 0)
    for r in rows:
        if type_key == "ai_answers" and r["key"] == "items" and r["state"] == "ready" and calls:  # the dry run sizes the FIRST call; a big week is split into several, sent one after another
            r["detail"] = f"The first call of {calls}: {r['detail']} ({answers} answers read in all, at most 2 per call)"
    return rows


INPUTS_GAP = "audit inputs (preflight must pass)"


async def input_gaps(session: AsyncSession, channel: Any) -> list[str]:
    """What only a read can say is missing for approval: an audit whose inputs do not all pass its dry run (the same gate the run uses)."""
    from gtm.modules.marketing_plan import workflows  # noqa: PLC0415 - workflows imports this module

    ctype = workflows._type_of(channel)[1]  # noqa: SLF001
    if ctype is None or ctype.key != "audit":
        return []
    return [] if all(r["state"] == "ready" for r in await preflight_rows(session, "audit")) else [INPUTS_GAP]


def with_fix_owner(channel: Any, type_key: str | None, sections: dict[str, Any]) -> dict[str, Any]:
    """An audit's Fix owner is the channel's owner unless a different one is saved: with an owner and no saved fix owner the sections carry the owner as the fix owner (so the page shows them and nothing asks for it twice). Nothing is stored."""
    audit = sections.get("Audit") or {}
    if type_key == "audit" and channel.owner_user_id and not audit.get("fix_owner"):
        return {**sections, "Audit": {**audit, "fix_owner": str(channel.owner_user_id)}}
    return sections


def setup_with_default_steps(setup: dict[str, Any] | None, is_audit: bool) -> dict[str, Any] | None:
    """An audit whose template was never saved counts its default steps as in use: they ARE its only steps, and an approver who only wants to approve is not made to invent a change. Other types: the setup as it is."""
    from gtm.modules.marketing_plan import channel_template  # noqa: PLC0415

    if not is_audit or channel_template.template_of(setup) is not None:
        return setup
    return {**(setup or {}), channel_template.KEY: channel_template.stored(channel_template.defaults_for("audit"))}


async def use_default_steps(session: AsyncSession, actor_id: Any, channel: Any) -> None:
    """Approving an audit that has no saved template saves its default template first (the same effect as the first Save of it, no other field), so the approval has a template to stand on."""
    from gtm.modules.marketing_plan import channel_template, workflows  # noqa: PLC0415

    ctype = workflows._type_of(channel)[1]  # noqa: SLF001
    if ctype is not None and ctype.key == "audit" and channel_template.template_of(channel.setup) is None:
        await workflows._store_template(session, actor_id, channel, channel_template.defaults_for("audit"))  # noqa: SLF001
