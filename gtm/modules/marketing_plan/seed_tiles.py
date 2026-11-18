"""Load the Results tiles and the lead-source "Counted by" rules (Control panel). Dry run unless told to apply; applying is a production write held for Rakesh's word.

Tiles come from tiles.json, rules from attribution_rules.json (both inside the package, so they ship in the image). What it does:
- A tile whose kind the CRM can read today (metric, manual, asset_metric, ads_spend) is created if it is not there. A tile that is already there is never changed: an admin may
  have edited it ("differs, left alone" says so). A metric tile whose key is not a known outside-tool key is REFUSED, and a refusal stops an apply before anything is written.
- A "CRM record" tile is created bound to its reader (crm_readers). One that needs an event picked, or has no reader yet, is created as a tile with no source: it shows
  "No source yet" (never zero) until an admin binds it in the tile editor, and no typed figure stands in for it. "reader:@Lead source" is resolved to that source's id; "event_reader:@CCO Summit London" to the ONE event whose name contains that text (none or several: left with no source).
  A tile an earlier load made as 'No source yet' and nobody has edited or typed into is bound once its source resolves ("bind", journaled); an edited one is left alone.
- A "Counted by" rule is checked as field=value against the real lead fields and set only on a source that has no mapping yet; an admin's own mapping is never changed.
- Everything it writes is journaled: a trail row per tile and a System line in the motion's Review log.
"""
from __future__ import annotations

import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import crm_event_readers, crm_readers, sources as sources_mod, trail
from gtm.modules.marketing_plan.models import MotionRecord, SourceRecord, TileRecord
from gtm.platform.errors import Unprocessable

HERE = Path(__file__).resolve().parent
TILES_FILE, RULES_FILE = HERE / "tiles.json", HERE / "attribution_rules.json"  # inside the package: the image leaves docs/ out
READABLE = ("manual", "metric", "asset_metric", "ads_spend", "crm_record")
METRIC_KEYS = frozenset({
    *(f"beacontrack_mention_rate_{e}" for e in ("chatgpt", "perplexity", "gemini", "claude", "google_ai_overviews", "copilot", "all")), "beacontrack_prompts_tracked", "beacontrack_prompts_mentioned",
    *(f"search_console_{k}" for k in ("clicks", "nonbrand_clicks", "impressions", "ctr", "avg_position", "indexed_pages", "page_errors")),
    *(f"linkedin_company_{k}" for k in ("followers", "impressions", "unique_visitors", "clicks", "reactions", "engagement_rate")),
    "community_answers_weekly", "community_answers_verified_weekly", "reddit_referral_sessions",  # W1 (A7-2): answered and verified counts are computed by gtm.modules.community_watch.metrics; Reddit referral sessions come from M2's CF-3 sync
    *(f"ga4_event_{k}" for k in ("book_a_demo", "generate_lead", "roi_calculator_submit")),  # weekly site-wide GA4 event counts, written by the Google sync (as of the Sunday)
    *(f"ga4_referral_sessions_{k}" for k in ("g2", "capterra", "gartner")),  # weekly GA4 sessions from the review directories, written by the Google sync (A10-4)
    "review_g2_count", "review_g2_rating",  # typed monthly on the review-site numbers page (A6-3): reviews and average rating on G2
    "linkedin_buyer_persona_share", "linkedin_founder_profile_views", "linkedin_founder_post_impressions", "linkedin_inbound_messages",
    "press_mentions_analyst_monthly", "press_mentions_press_monthly",  # typed by hand on the Press targets page (B21-3)
})  # the keys documented for the CSV import (metric-inputs README); a key outside it is refused
ADS_PLATFORMS = frozenset({"linkedin", "reddit"})


def _check(t: dict) -> str | None:
    """Why this tile would be refused, or None."""
    kind, ref = t["kind"], t.get("ref")
    if kind == "metric" and ref not in METRIC_KEYS:
        return f"refused: unknown metric key {ref!r}"
    if kind == "ads_spend" and ref and ref.lower() not in ADS_PLATFORMS:
        return f"refused: unknown ads platform {ref!r}"
    if kind not in READABLE:
        return f"refused: unknown tile kind {kind!r}"
    return None


def _same(row: TileRecord, t: dict) -> bool:
    target = None if t["target"] is None else Decimal(str(t["target"]))
    return (row.source_kind, row.source_ref, row.target, row.window_days) == (t["kind"], t.get("ref"), target, t.get("window_days"))


def _untouched(row: TileRecord) -> bool:
    """A tile the loader itself made as 'No source yet': still manual, no source, no typed figure, and its context still carries the loader's note."""
    return row.source_kind == "manual" and row.source_ref is None and row.value is None and "(No source yet" in (row.context or "")


async def _tiles(session: AsyncSession, plan: list[dict], dry_run: bool) -> tuple[list[dict], Counter]:
    out, counts = [], Counter()
    motions = {m.key: m for m in (await session.scalars(select(MotionRecord))).all()}
    next_order: dict[str, int] = {}
    for t in plan:
        t = dict(t)
        line = {"motion": t["motion"], "label": t["label"], "kind": t["kind"], "source_ref": t.get("ref"), "target": t["target"], "window_days": t.get("window_days")}
        motion = motions.get(t["motion"])
        missing = False
        if t["kind"] == "crm_record" and ":@" in (t.get("ref") or ""):  # "reader:@Lead source name" is resolved to that source's id; "event_reader:@CCO Summit London" to the ONE event whose name contains that text
            reader, _, name = t["ref"].partition(":@")
            if reader in crm_event_readers.EVENT_READERS:
                named = await crm_event_readers.events_named(session, name)
                found = named[0] if len(named) == 1 else None
                missing = False  # no event, or more than one, is not a skip: the tile stays 'No source yet' until an admin picks the event
                line["event match"] = f"{len(named)} events contain {name!r}" + ("" if len(named) == 1 else ": left without a source, pick the event in Edit tiles and numbers")
            else:
                found = await session.scalar(select(SourceRecord.id).where(SourceRecord.source == name))
            t["ref"], missing = (f"{reader}:{found}" if found else None), (missing if reader in crm_event_readers.EVENT_READERS else found is None)
            line["source_ref"] = t["ref"]
        refused = _check(t)
        if refused:
            line["action"] = refused
            counts["refused"] += 1
        elif motion is None:
            line["action"] = "skipped: the motion is not loaded"
            counts["skipped"] += 1
        elif missing:
            line["action"] = "skipped: the lead source is not loaded"
            counts["skipped"] += 1
        else:
            unbound = t["kind"] == "crm_record" and not crm_readers.valid(t.get("ref"))
            if unbound:  # no reader for it yet, or it needs an event picked: made as a tile with no source, which shows 'No source yet' until an admin binds it
                t["kind"], t["ref"] = "manual", None
                t["context"] = f"{t.get('context') or ''} (No source yet: bind it in Edit tiles and numbers.)".strip()
            row = await session.scalar(select(TileRecord).where(TileRecord.motion_id == motion.id, TileRecord.label == t["label"]))
            if row is None:
                line["action"] = "create, no source yet" if unbound else "create"
                counts["to create, no source yet" if unbound else "to create"] += 1
                if t["motion"] not in next_order:
                    next_order[t["motion"]] = (await session.scalar(select(func.max(TileRecord.sort_order)).where(TileRecord.motion_id == motion.id)) or 0)
                next_order[t["motion"]] += 1
                line["_new"] = TileRecord(motion_id=motion.id, label=t["label"], source_kind=t["kind"], source_ref=t.get("ref"), target=None if t["target"] is None else Decimal(str(t["target"])),
                                          context=t.get("context"), window_days=t.get("window_days"), sort_order=next_order[t["motion"]])
            elif not unbound and _untouched(row) and t["kind"] != "manual":  # made as 'No source yet' by an earlier load and never edited or typed into: it can now be bound
                line["action"] = "bind: it was made with no source and nobody has touched it"
                counts["to bind"] += 1
                line["_bind"] = (row, t)
            elif _same(row, t) or unbound:
                line["action"] = "already there"
                counts["already there"] += 1
            else:
                line["action"] = "differs, left alone"
                counts["differs, left alone"] += 1
        out.append(line)
    return out, counts


async def _rules(session: AsyncSession, rules: dict[str, str | None], records: dict[str, str], notes: dict[str, str]) -> tuple[list[dict], Counter]:
    out, counts = [], Counter()
    for name, key in rules.items():
        line = {"source": name, "rule": key}
        if name in notes:
            line["note"] = notes[name]
        rows = (await session.scalars(select(SourceRecord).where(SourceRecord.source == name))).all()
        if name in records and not key:
            line["action"] = records[name]
            counts["rules that are records, not lead fields"] += 1
        elif not key:
            line["action"] = "no rule: not mappable to one lead field"
            counts["rules not mappable"] += 1
        elif not rows:
            line["action"] = "skipped: the source is not loaded"
            counts["rules skipped"] += 1
        else:
            try:
                parsed = sources_mod.parse_key(key)
            except Unprocessable as e:
                line["action"] = f"refused: {e}"
                counts["rules refused"] += 1
            else:
                todo = [r for r in rows if not r.attribution_key]
                line["action"] = "set" if todo else "already mapped, left alone"
                counts["rules to set" if todo else "rules already mapped"] += 1
                line["_rows"], line["_value"] = todo, sources_mod.format_rule(parsed)
        out.append(line)
    return out, counts


async def apply(session: AsyncSession, *, dry_run: bool, tiles_file: Path = TILES_FILE, rules_file: Path = RULES_FILE) -> dict:
    plan = json.loads(tiles_file.read_text())
    tiles, tile_counts = await _tiles(session, plan["tiles"], dry_run)
    spec = json.loads(rules_file.read_text())
    rules, rule_counts = await _rules(session, spec["rules"], spec.get("records", {}), spec.get("notes", {}))
    refused = [t for t in tiles if t["action"].startswith("refused")] + [r for r in rules if r["action"].startswith("refused")]
    if not dry_run:
        if refused:
            raise Unprocessable(f"Refused, nothing written: {len(refused)} entries are not valid ({'; '.join(str(r.get('label') or r.get('source')) + ' ' + r['action'] for r in refused)}).")
        by_motion: Counter = Counter()
        motions = {m.key: m for m in (await session.scalars(select(MotionRecord))).all()}
        for t in tiles:
            if "_new" in t:
                session.add(t["_new"])
                await session.flush()
                trail.created(session, by=None, motion_id=t["_new"].motion_id, kind="tile", record_id=t["_new"].id, name=t["label"])
                by_motion[t["motion"]] += 1
        for t in tiles:
            if "_bind" in t:
                row, plan_tile = t["_bind"]
                before = {"source_kind": row.source_kind, "source_ref": row.source_ref, "context": row.context}
                row.source_kind, row.source_ref, row.context = plan_tile["kind"], plan_tile.get("ref"), plan_tile.get("context")
                trail.changes(session, by=None, motion_id=row.motion_id, kind="tile", record_id=row.id, action="update", diffs={k: (before[k], getattr(row, k)) for k in before})
                by_motion[t["motion"]] += 0
                trail.log(session, by=None, motion_id=row.motion_id, kind="data_load", text=f"Tile {row.label} bound to its source ({plan_tile['kind']}) from the plan.")
        for key, n in by_motion.items():
            trail.log(session, by=None, motion_id=motions[key].id, kind="data_load", text=f"Results tiles loaded from the plan: {n} {'tile' if n == 1 else 'tiles'}.")
        for r in rules:
            for row in r.get("_rows", []):
                row.attribution_key = r["_value"]
                trail.log(session, by=None, motion_id=row.motion_id, kind="data_load", text=f"Lead source {row.source}: counted by {r['_value']} (loaded from the plan).")
        await session.commit()
    for line in (*tiles, *rules):
        line.pop("_new", None), line.pop("_bind", None), line.pop("_rows", None), line.pop("_value", None)
    return {"dry_run": dry_run, "tiles": tiles, "tile counts": dict(tile_counts), "rules": rules, "rule counts": dict(rule_counts),
            "overview tiles not loaded (no Overview motion to hold them)": plan.get("overview_not_loaded", [])}
