"""The build gates G0 to G10 per channel (Rakesh's Build Standard), read from the CRM behind the Standard strip. Read-only.

yes = the CRM shows the gate is met; no = it can be met and is not; not_built = the CRM has no way to do it yet (suggestions, the backlog, publish slots, status checks, the learning loop).
Reads of tables that arrive with other builds (tool connections, the Google sync) are guarded: a table that is not there yet means the gate is not built, never an error.
"""
from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import column, select, table, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import shared
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord
from gtm.modules.marketing_plan.models import TileRecord
from gtm.modules.marketing_plan.schemas import PlanChannelRow, PlanGate, PlanGates
from gtm.platform.types import utc_now_naive

LABELS = (
    ("G0", "Set up"), ("G1", "Sense sources syncing, with last-synced time"), ("G2", "An agent suggestion with evidence appears unasked"), ("G3", "Accept, edit, reject, add; cadence pulls the next item"),
    ("G4", "Drafts use central facts only; checker flags shown"), ("G5", "Chain runs in order; an empty role blocks"), ("G6", "Approved item reaches the tool in a safe state"),
    ("G7", "True status, link and time without typing; Refresh works"), ("G8", "Results on the Control panel from a synced source, with as-of, against target"),
    ("G9", "Results reach the intelligence agent; the weekly review shows the channel"), ("G10", "Assured: checks run on schedule, findings on the channel row"),
)
SYNC_DAYS, AUDIT_DAYS = 8, 8
# What a channel's tool is called, to the key of its connection (marketing_tool_connections.tool). First match wins.
TOOL_KEYS = (("search console", "google_sync"), ("ga4", "google_sync"), ("google ads", "google_ads"), ("reddit ads", "reddit_ads"), ("reddit", "reddit_api"), ("campaign manager", "linkedin_ads"), ("linkedin ads", "linkedin_ads"),
             ("linkedin", "linkedin_page"), ("brevo", "brevo"), ("g2", "g2"), ("youtube", "youtube"), ("framer", "framer"), ("beacontrack", "beacontrack"), ("zoom", "zoom"))


DISPLAY = {"linkedin": "LinkedIn", "linkedin ads": "LinkedIn Ads", "youtube": "YouTube", "ga4": "GA4", "g2": "G2", "beacontrack": "BeaconTrack", "brevo": "Brevo", "framer": "Framer", "reddit": "Reddit", "reddit ads": "Reddit Ads",
           "google ads": "Google Ads", "campaign manager": "Campaign Manager", "search console": "Search Console", "zoom": "Zoom"}  # a tool as its people write it


def tool_matches(tool: str | None) -> list[tuple[str, str]]:
    """Every connection a channel's tool text names, in the order the text names them, matching whole words (so 'Mega4' is not GA4): [(the words as listed, the connection key)]."""
    text_ = (tool or "").lower()
    found = sorted(((m.start(), needle, key) for needle, key in TOOL_KEYS if (m := re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", text_))), key=lambda t: (t[0], -len(t[1])))
    out: list[tuple[str, str]] = []
    covered: list[tuple[int, int]] = []
    for start, needle, key in found:  # 'linkedin ads' already covers the word 'linkedin' at the same place: the longer phrase wins
        if any(a <= start < b for a, b in covered):
            continue
        covered.append((start, start + len(needle)))
        out.append((needle, key))
    return out


def tool_key(tool: str | None) -> str | None:
    """The connection a channel's tool text means: the first one the text names."""
    found = tool_matches(tool)
    return found[0][1] if found else None
_connections = table("marketing_tool_connections", column("tool"), column("enabled"), column("last_synced_at"), column("last_status"))
_google = table("marketing_google_sync", column("enabled"), column("last_synced_at"), column("last_status"))


def g4(r: PlanChannelRow, facts) -> PlanGate:
    """Drafts use central facts only, and the Checker's flags are shown: facts cited by the channel's pieces, and Checker verdicts on them once the CRM stores them."""
    if facts is None or facts.state != "yes":
        return _g("G4", "no", "No piece of this channel cites approved facts yet.")
    checked = r.standard.checked if r.standard else None
    if checked is None:
        return _g("G4", "not_built", "Its pieces cite approved facts, but Checker verdicts are not stored on pieces yet, so the gate cannot be shown as met.")
    if not checked:
        return _g("G4", "no", "Its pieces cite approved facts, but the Checker has not given a verdict on any piece yet.")
    return _g("G4", "yes", f"Its pieces cite approved facts and the Checker gave a verdict on {checked}; {r.standard.open_flags} with an open flag or fail.")


def _g(key: str, state: str, why: str) -> PlanGate:
    return PlanGate(key=key, label=dict(LABELS)[key], state=state, why=why)


async def _has(session: AsyncSession, name: str) -> bool:
    return bool(await session.scalar(text("SELECT to_regclass(:n) IS NOT NULL"), {"n": name}))


async def syncs(session: AsyncSession) -> dict[str, tuple]:
    """Tool key to (enabled, last synced at, last status), for the connections that exist."""
    found: dict[str, tuple] = {}
    if await _has(session, "marketing_tool_connections"):
        for tool, enabled, at, status in (await session.execute(select(_connections.c.tool, _connections.c.enabled, _connections.c.last_synced_at, _connections.c.last_status))).all():
            found[tool] = (enabled, at, status)
    if await _has(session, "marketing_google_sync"):
        row = (await session.execute(select(_google.c.enabled, _google.c.last_synced_at, _google.c.last_status).limit(1))).first()
        if row:
            found["google_sync"] = tuple(row)
    return found


async def attach(session: AsyncSession, rows: list[PlanChannelRow]) -> None:
    if not rows:
        return
    now = utc_now_naive()
    motions = {m.key: m for m in await shared.motions(session)}
    synced = await shared.memo(session, "syncs", syncs)
    recent_audit = {m for (m,) in (await session.execute(select(AuditRecord.motion_id).join(AuditRunRecord, AuditRunRecord.audit_id == AuditRecord.id).where(
        AuditRunRecord.status == "succeeded", AuditRunRecord.started_at >= now - timedelta(days=AUDIT_DAYS)).distinct())).all()}
    targets = {m for (m,) in (await session.execute(select(TileRecord.motion_id).where(TileRecord.target.is_not(None), TileRecord.source_kind != "manual").distinct())).all()}
    for r in rows:
        points = {p.key: p for p in (r.standard.points if r.standard else [])}
        motion = motions.get(r.motion_key)
        missing = [w for w, ok in (("an owner", r.owner is not None or r.owner_role is not None or bool(r.owner_note)), ("an approver", r.approver is not None or r.approver_role is not None or bool(r.approver_note)), ("a rhythm", bool(r.rhythm))) if not ok]
        key = tool_key(r.tool)
        sync = synced.get(key) if key else None
        if key is None:
            g1 = _g("G1", "no", "This channel's tool is not one the CRM can read yet." if r.tool else "No tool is named for this channel.")
        elif not synced:
            g1 = _g("G1", "not_built", "The tool connections are not in the CRM yet.")
        elif sync is None or not sync[0]:
            g1 = _g("G1", "no", f"{r.tool} is not connected, or its sync is off.")
        elif sync[1] is None or sync[1].replace(tzinfo=None) < now - timedelta(days=SYNC_DAYS):
            g1 = _g("G1", "no", f"{r.tool} has not synced in the last {SYNC_DAYS} days" + (f" (last status {sync[2]})." if sync[2] else "."))
        elif sync[2] != "ok":
            g1 = _g("G1", "no", f"{r.tool} last synced {sync[1]:%-d %b %H:%M} but the run ended {sync[2] or 'with no status'}.")
        else:
            g1 = _g("G1", "yes", f"{r.tool} last synced {sync[1]:%-d %b %H:%M}.")
        facts = points.get("inputs")
        gates = [
            _g("G0", "yes", "It has an owner, an approver and a rhythm.") if not missing else _g("G0", "no", "Still needs " + ", ".join(missing) + "."),
            g1,
            _g("G2", "not_built", "Agent suggestions with evidence are not in the CRM yet."),
            _g("G3", "not_built", "The suggestion backlog and its cadence are not in the CRM yet."),
            g4(r, facts),
            _g("G5", points["chain"].state if "chain" in points else "no", points["chain"].why if "chain" in points else "No approval chain is known for this channel."),
            _g("G6", points["publish"].state, points["publish"].why) if "publish" in points else _g("G6", "not_built", "No publish slot puts an approved item in the tool's safe state yet."),
            _g("G7", points["status"].state, points["status"].why) if "status" in points else _g("G7", "not_built", "No scheduled status check reads the tool back yet."),
            _g("G8", "yes", "A number for this channel is from the last 30 days, and the motion has a bound tile with a target.") if points.get("measure") and points["measure"].state == "yes" and motion is not None and motion.id in targets else
            _g("G8", "no", "Needs a number for this channel from the last 30 days and a bound tile with a target on its motion."),
            _g("G9", "not_built", "The intelligence agent and the learning loop are not in the CRM yet; the Friday review lists the channel's items."),
            _g("G10", "yes", f"An audit of its motion ran in the last {AUDIT_DAYS} days.") if motion is not None and motion.id in recent_audit else _g("G10", "no", f"No audit of its motion has run in the last {AUDIT_DAYS} days."),
        ]
        r.gates = PlanGates(gates=gates, met=sum(1 for g in gates if g.state == "yes"))
