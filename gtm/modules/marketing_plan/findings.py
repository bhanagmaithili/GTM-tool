"""What an audit run found, and what becomes of it.

A finding is kept once per audit by its fingerprint (the one Studio sends, else sha1 of audit, channel and a normalised title). A new one becomes a Marketing
task (source "audit_finding") for the channel's owner, else the motion's lead, else the person who ran the audit. One seen again only has its last-seen moved.
One a later successful run no longer shows is marked Fixed and flagged, and its task is closed. The task goes to the audit's named owner when it has one. A dismissed one stays quiet unless its detail changes. Nothing is sent.
"""
from __future__ import annotations

import hashlib
import importlib
import logging
from urllib.parse import urlsplit
import re
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import audits_scout, audits_setting, audits_words
from gtm.modules.marketing_plan import items as items_mod
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord, FindingRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
SITE_FIX = "gtm.modules.content.site_fix"
SEVERITIES = ("low", "medium", "high")
DUE = timedelta(days=7)
HIDDEN = "hidden_below_threshold"  # finding.meta key: the finding is under "Show findings at least" (kept, no task)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def fingerprint(audit_key: str, channel: str | None, title: str, sent: Any = None) -> str:
    if isinstance(sent, str) and sent.strip():
        key = sent.strip()
        return key if len(key) <= 64 else hashlib.sha1(key.encode()).hexdigest()  # the whole key counts: cut at 64 characters, eight long keys that share their start were ONE finding
    return hashlib.sha1(f"{audit_key}|{_norm(channel or '')}|{_norm(title)}".encode()).hexdigest()


def _hash(detail: str | None) -> str:
    return hashlib.sha1((detail or "").strip().encode()).hexdigest()


def norm_ref(value: Any) -> str | None:
    """A page address or asset id in one form, so 'https://Beacon.li/a/?utm=x', 'http://www.beacon.li/a' and 'beacon.li/a' are the same page. Anything that is not an address is kept as given."""
    text = str(value or "").strip()
    if not text:
        return None
    probe = text if "://" in text else ("https://" + text if "." in text.split("/")[0] and " " not in text else None)
    if probe is None:
        return text[:2000]
    parts = urlsplit(probe)
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/") or ""
    return f"{host}{path}"[:2000]


def page_of(ref: str | None) -> tuple[str, str] | None:
    """(the page's https address, its path or host) when a finding's ``asset_ref`` is a page address; None for an asset id or anything else."""
    text = (ref or "").strip()
    host, _, rest = text.partition("/")
    if not text or " " in text or "." not in host:
        return None
    return f"https://{text}", (f"/{rest}" if rest else host)


_PAGE = re.compile(r"(?:https?://)?(?:www\.)?beacon\.li(?:/[^\s)\]>,;\"']*)?", re.I)


def page_hint(row: dict[str, Any]) -> str | None:
    """The page a finding is about when the agent named none in a page key: the address after the check name in its fingerprint / finding_key ('unsourced_claim:https://beacon.li/blog/x'), else the ONE beacon.li address its text mentions
    (two different ones are ambiguous: no page is better than the wrong page)."""
    key = str(row.get("fingerprint") or row.get("finding_key") or "")
    tail = key.partition(":")[2].strip()
    if tail and _PAGE.fullmatch(tail):
        return tail
    found = {m.group(0).rstrip(".") for m in _PAGE.finditer(" ".join(str(row.get(k) or "") for k in ("detail", "evidence", "title")))}
    return next(iter(found)) if len(found) == 1 else None


META_KEYS = ("issue", "excerpt", "customer", "approved_alternative")  # the claims audit's own words about a finding, kept as sent (text, each cut to 1000)


def merged(old: dict | None, new: dict | None) -> dict | None:
    """What a run says about a finding laid over what the finding already carries (a gap's slot_id / slot_date / status set by Add to Plan, the hidden flag): a new run never drops a key it did not send."""
    both = {**(old or {}), **(new or {})}
    return both or None


def _meta(row: dict[str, Any]) -> dict[str, str] | None:
    kept = {k: str(row[k]).strip()[:1000] for k in META_KEYS if row.get(k) not in (None, "") and str(row[k]).strip()}
    return kept or None


def read(raw: Any) -> list[dict[str, Any]]:
    """The findings in what Studio sent: a list of {title, detail, channel, severity, fingerprint}. Rows with no title are skipped."""
    rows = raw.get("findings") if isinstance(raw, dict) else raw if isinstance(raw, list) else []
    out = []
    for row in rows or []:
        if not isinstance(row, dict) or not str(row.get("title") or "").strip():
            continue
        severity = str(row.get("severity") or "medium").lower()
        out.append({"title": str(row["title"]).strip()[:300], "detail": (str(row["detail"]).strip() if row.get("detail") else None), "channel": (str(row["channel"]).strip()[:200] or None) if row.get("channel") else None,
                    "severity": severity if severity in SEVERITIES else "medium", "fingerprint": row.get("fingerprint"), "raw": row,
                    "asset_ref": norm_ref(row.get("asset_ref") or row.get("asset") or row.get("url") or page_hint(row)), "screenshot_url": (str(row.get("screenshot_url") or "").strip()[:2000] or None), "meta": _meta(row)})  # fmt: skip
    return out


async def _owner(session: AsyncSession, motion: MotionRecord | None, channel: str | None, fallback: uuid.UUID | None, named: uuid.UUID | None = None) -> uuid.UUID | None:
    """The first person who works in Marketing (a task for anyone else would not show in their My day): the named owner, the channel's owner, the motion's leads, the person who ran it,
    and last the marketing head or an admin, so a finding is never left with nobody."""
    candidates: list[uuid.UUID | None] = [named]
    if motion is not None and channel:
        candidates.append(await session.scalar(select(ChannelRecord.owner_user_id).where(ChannelRecord.motion_id == motion.id, ChannelRecord.name == channel)))
    if motion is not None:
        for raw in motion.lead_user_ids or []:
            try:
                candidates.append(uuid.UUID(str(raw)))
            except ValueError:
                continue
    candidates.append(fallback)
    for candidate in candidates:
        if candidate is not None and await _active(session, candidate):
            return candidate
    return await _fallback_owner(session)


async def _fallback_owner(session: AsyncSession) -> uuid.UUID | None:
    """Nobody named or running it: the first active marketing head, else the first active admin who works in Marketing."""
    from gtm.platform.identity import UserRecord

    for role in ("marketing_head", "admin", "ceo"):
        for user_id in await session.scalars(select(UserRecord.id).where(UserRecord.role == role, UserRecord.is_active.is_(True)).order_by(UserRecord.name).limit(5)):
            if await _active(session, user_id):
                return user_id
    return None


async def owner_for(session: AsyncSession, audit: AuditRecord, channel: str | None, by: uuid.UUID | None) -> uuid.UUID | None:
    """Who a finding of this audit goes to: the named owner, else the channel's owner, else the motion's lead, else the person who ran it."""
    motion = await session.get(MotionRecord, audit.motion_id) if audit.motion_id else None
    return await _owner(session, motion, channel or audit.channel, by, audit.owner_user_id)


async def _active(session: AsyncSession, user_id: uuid.UUID) -> bool:
    from gtm.modules.intent.reply_tasks import in_marketing

    return await in_marketing(session, user_id) is not None  # a Marketing task for anyone else would not show in their My day


async def close_task(session: AsyncSession, finding: FindingRecord) -> None:
    """The finding's task is done when the finding is: a later check no longer shows it. A task someone already closed stays as they left it."""
    if finding.task_id is None:
        return
    from gtm.modules.tasks.repo import tasks

    now = utc_now_naive()
    await session.execute(tasks.update().where(tasks.c.id == finding.task_id, tasks.c.status == "open").values(status="done", completed_at=now, updated_at=now))


async def _task_is_open(session: AsyncSession, task_id: uuid.UUID | None) -> bool:
    if task_id is None:
        return False
    from gtm.modules.tasks.repo import tasks

    return (await session.scalar(select(tasks.c.status).where(tasks.c.id == task_id))) == "open"


async def _task(session: AsyncSession, audit: AuditRecord, finding: FindingRecord, by: uuid.UUID | None, about: str | None = None) -> uuid.UUID | None:
    """The Marketing task for a finding, under the audit's motion. None while tasks cannot carry a program (the finding is kept either way)."""
    if not await items_mod.writable(session) or audit.motion_id is None:
        return None
    from gtm.modules.tasks.repo import tasks

    motion = await session.get(MotionRecord, audit.motion_id)
    named = (await audits_setting.read(session, audit)).fix_owner_id or audit.owner_user_id  # the channel's Fix owner (Audit section) first
    if about:  # a finding about another audit (did not run on schedule) goes to that audit's named owner
        named = await session.scalar(select(AuditRecord.owner_user_id).where(AuditRecord.key == about)) or named
    owner = await _owner(session, motion, finding.channel or audit.channel, by, named)
    if owner is None:
        return None
    channel = finding.channel or audit.channel
    task_id, now = uuid.uuid4(), utc_now_naive()
    title, description = f"{audit.name}: {finding.title}", finding.detail
    seen = (finding.meta or {}).get("seen")
    if seen == "not_found":  # the quoted text is not on the page: a person looks before acting on it
        title, description = f"Verify first: {title}", f"Verify first: {(finding.meta or {}).get('seen_note') or 'the quoted text was not found on the page'}. The audit may have misread.\n\n{description or ''}".strip()
    elif seen == "in_html_only":
        description = f"Only in the page source, not visible: check it is meant to be hidden.\n\n{description or ''}".strip()
    page = page_of(finding.asset_ref)
    if page:  # the task must say which page: the same words on five pages are five different tasks
        description = f"Page: {page[0]}" + (f"\n\n{description}" if description else "")
        if page[1] not in finding.title and page[0] not in finding.title:
            title = f"{title} ({page[1]})"
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=title[:500], description=description, status="open",
        priority="high" if finding.severity == "high" else "medium", source="audit_finding", due_at=now + DUE, assigned_to_id=owner, created_by_id=by,
        program=(motion.program_value or motion.key) if motion else None, channel=channel, action_payload={"item_type": "audit_finding", "finding_id": str(finding.id)},
        created_at=now, updated_at=now, workspace="marketing",
    ))  # fmt: skip
    return task_id


async def piece_closed(session: AsyncSession, finding: FindingRecord, why: str) -> int:
    """A finding was closed (fixed by a later audit, or dismissed): close its Website fix piece too (kind site_fix, kept as posted with one 'resolved by audit' line; nothing is sent).
    Import-tolerant (the content module may be absent) and it never stops the finding from closing: any failure is logged and answers 0."""
    try:
        module = importlib.import_module(SITE_FIX)
    except ImportError:
        return 0
    try:
        async with session.begin_nested():
            return int(await module.on_finding_closed(session, finding.id, why))
    except Exception:  # noqa: BLE001 - a Website fix problem must never stop a finding from closing
        logger.exception("Closing the Website fix of finding %s failed; the finding closes anyway", finding.id)
        return 0


async def apply(session: AsyncSession, audit: AuditRecord, run: AuditRunRecord, raw: Any, *, complete: bool, checked: set[str] | None = None) -> None:
    """Take a run's findings in. ``complete`` is true only when the run says it looked at everything it was sent (a CRM report that was not capped, or an agent answering ``complete: true``):
    then findings it did not show are marked Fixed. Otherwise only findings about a page or asset the run names in ``checked`` can be closed; an empty or partial answer closes nothing."""
    if audit.key == "answer_check":  # W1: the result marks community cards Verified / Not verified; it makes no findings or tasks
        from gtm.modules.community_watch import answer_check

        await answer_check.take_in(session, run, raw)
        return
    now = utc_now_naive()
    rows = read(raw)
    from gtm.modules.marketing_plan import audits_live_check

    await audits_live_check.check(audit.key, rows)  # 'Seen on the page': what a finding quotes is looked for on the live page (no Studio call, nothing changed)
    existing = {f.fingerprint: f for f in await session.scalars(select(FindingRecord).where(FindingRecord.audit_id == audit.id))}
    setting = await audits_setting.read(session, audit)  # "Show findings at least": below it a finding is kept, makes no task and is counted as hidden
    seen: set[str] = set()
    claimed: set[str] = set()  # legacy cut-off keys already taken over by a row of this run
    new = 0
    for row in rows:
        fp = fingerprint(audit.key, row["channel"] or audit.channel, row["title"], row["fingerprint"])
        long_key = str(row["fingerprint"] or "").strip()
        if len(long_key) > 64 and fp not in existing and (legacy := long_key[:64]) in existing and legacy not in claimed:  # a record filed under the old cut-off key: the FIRST row that matches it takes it over (re-keyed), the others are new
            claimed.add(legacy)
            existing[fp] = existing.pop(legacy)
            existing[fp].fingerprint = fp
        if fp in seen:
            continue
        seen.add(fp)
        found = existing.get(fp)
        reopen = found is not None and (found.status == "fixed" or (found.status == "dismissed" and found.detail_hash != _hash(row["detail"])))
        if found is None:
            found = FindingRecord(audit_id=audit.id, run_id=run.id, fingerprint=fp, title=row["title"], detail=row["detail"], channel=row["channel"], severity=row["severity"], first_seen_at=now,
                                  asset_ref=row["asset_ref"], screenshot_url=row["screenshot_url"], meta=row["meta"])  # fmt: skip
            session.add(found)
            await session.flush()
            new += 1
        elif reopen:
            found.status, found.closed_at, found.closed_by_id, found.flagged = "open", None, None, False
            found.title, found.detail, found.channel, found.severity = row["title"], row["detail"], row["channel"], row["severity"]
            found.asset_ref, found.screenshot_url, found.meta = row["asset_ref"], row["screenshot_url"], merged(found.meta, row["meta"])
            new += 1
        elif found.status == "open":
            found.detail, found.severity = row["detail"] or found.detail, row["severity"]
            found.asset_ref, found.screenshot_url, found.meta = row["asset_ref"] or found.asset_ref, row["screenshot_url"] or found.screenshot_url, merged(found.meta, row["meta"])
        found.last_run_id, found.last_seen_at = run.id, now
        below = audits_setting.rank(found.severity) < audits_setting.rank(setting.min_severity)
        if below != bool((found.meta or {}).get(HIDDEN)):  # reassigned, never mutated in place, so the change is saved
            found.meta = {**(found.meta or {}), HIDDEN: True} if below else {k: v for k, v in (found.meta or {}).items() if k != HIDDEN} or None
        if below:
            continue  # kept and counted, but no task: a person who wants it opens "Show them"
        if audit.key == audits_scout.KEY:  # the scout's finding is a thread to answer: a community card with the answerer's task, not a generic audit task
            if found.status == "open" and found.task_id is None:
                found.task_id = await audits_scout.card_for(session, audit, row["raw"], run.started_by_id)
        elif found.status == "open" and (found.task_id is None or (reopen and not await _task_is_open(session, found.task_id))):  # one task per finding; a person closing it does not make a new one each run
            found.task_id = await _task(session, audit, found, run.started_by_id, str(row["raw"].get("owner_audit") or "") or None)
    fixed = 0
    if complete or checked:
        for fp, found in existing.items():
            looked = complete or (checked is not None and found.asset_ref is not None and found.asset_ref in checked)
            if looked and fp not in seen and found.status == "open":
                found.status, found.flagged, found.closed_at = "fixed", True, now
                if audit.key != audits_scout.KEY:  # a card's task is closed by answering or skipping the card, not by the thread leaving the scout's results
                    await close_task(session, found)
                await piece_closed(session, found, "fixed")
                fixed += 1
    run.found, run.new_found, run.fixed = len(seen), new, fixed


async def dismiss(session: AsyncSession, finding: FindingRecord, by: uuid.UUID) -> None:
    if finding.status == "dismissed":
        return
    finding.status, finding.closed_at, finding.closed_by_id, finding.detail_hash = "dismissed", utc_now_naive(), by, _hash(finding.detail)
    await piece_closed(session, finding, "dismissed")


BLOCKING_AUDITS = ("claims", "claims_site", "website_sanity")


async def open_blocking_findings(session: AsyncSession, *, urls: tuple[str, ...] | list[str] = (), asset_ids: tuple[str, ...] | list[str] = ()) -> list[FindingRecord]:
    """Open high-severity findings of the claims and website-sanity audits about these pages or assets (addresses compared in one normal form).

    An empty list does NOT mean Assured: use ``gate`` for that, which also knows whether anything was checked.
    """
    refs = {r for r in (norm_ref(x) for x in (*urls, *asset_ids)) if r}
    if not refs:
        return []
    keys = list(await session.scalars(select(AuditRecord.id).where(AuditRecord.key.in_(BLOCKING_AUDITS))))
    if not keys:
        return []
    return list(await session.scalars(select(FindingRecord).where(FindingRecord.audit_id.in_(keys), FindingRecord.status == "open", FindingRecord.severity == "high", FindingRecord.asset_ref.in_(refs)).order_by(FindingRecord.first_seen_at)))


CHECK_WITHIN = {"website_sanity": timedelta(days=8), "claims": timedelta(days=35), "claims_site": timedelta(days=35)}


async def gate(session: AsyncSession, *, urls: tuple[str, ...] | list[str] = (), asset_ids: tuple[str, ...] | list[str] = ()) -> dict[str, Any]:
    """Gate G10 'Assured', three ways: ``blocked`` (a serious finding is open about the page), ``assured`` (checked recently, nothing serious open) or ``unchecked``
    (nothing to look at, a serious finding that names no page, or the checks have not run lately). Only ``assured`` may show 'Staged - ready to go live'."""
    from gtm.modules.marketing_plan.audit_models import AuditRunRecord

    if not [r for r in (norm_ref(x) for x in (*urls, *asset_ids)) if r]:
        return {"status": "unchecked", "reason": "Nothing was given to check.", "findings": []}
    blocking = await open_blocking_findings(session, urls=urls, asset_ids=asset_ids)
    if blocking:
        return {"status": "blocked", "reason": f"{len(blocking)} serious finding(s) open.", "findings": blocking}
    ids = {a.key: a.id for a in await session.scalars(select(AuditRecord).where(AuditRecord.key.in_(BLOCKING_AUDITS)))}
    nameless = await session.scalar(select(func.count()).select_from(FindingRecord).where(FindingRecord.audit_id.in_(list(ids.values())), FindingRecord.status == "open", FindingRecord.severity == "high", FindingRecord.asset_ref.is_(None))) if ids else 0
    if nameless:
        return {"status": "unchecked", "reason": "A serious finding does not say which page it is about.", "findings": []}
    now = utc_now_naive()
    for key, within in CHECK_WITHIN.items():
        if key not in ids:
            continue
        ran = await session.scalar(select(AuditRunRecord.id).where(AuditRunRecord.audit_id == ids[key], AuditRunRecord.status == "succeeded", AuditRunRecord.started_at >= now - within).limit(1))
        if not ran:
            return {"status": "unchecked", "reason": f"The {key.replace('_', ' ')} audit has not run lately.", "findings": []}
    if not ids:
        return {"status": "unchecked", "reason": "The claims and website checks are not set up.", "findings": []}
    return {"status": "assured", "reason": "Checked recently, nothing serious open.", "findings": []}


async def hidden_count(session: AsyncSession, audit: AuditRecord) -> tuple[int, str]:
    """(how many open findings are hidden by "Show findings at least", the level it is set to). Words: ``audits_words.hidden``."""
    level = (await audits_setting.read(session, audit)).min_severity
    rows = await session.scalars(select(FindingRecord).where(FindingRecord.audit_id == audit.id, FindingRecord.status == "open"))
    return sum(1 for f in rows if (f.meta or {}).get(HIDDEN)), level


async def ensure_task(session: AsyncSession, finding: FindingRecord, by: uuid.UUID | None) -> uuid.UUID:
    """Fix it: ONE task for the fix owner (the one it already has when it is still open). With nobody to give it to: a Conflict (409) in the mock's words, nothing made."""
    from gtm.platform.errors import Conflict

    if finding.task_id is not None and await _task_is_open(session, finding.task_id):
        return finding.task_id
    audit = await session.get(AuditRecord, finding.audit_id)
    task_id = await _task(session, audit, finding, by)
    if task_id is None:
        raise Conflict(audits_words.NO_OWNER[1])
    finding.task_id = task_id
    meta = {k: v for k, v in (finding.meta or {}).items() if k != HIDDEN}
    finding.meta = meta or None  # a person asked for it: it is no longer hidden
    return task_id
