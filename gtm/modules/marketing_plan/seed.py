"""Load the marketing plan (gtm/modules/marketing_plan/plan.json: 5 motions, 52 channels) into the plan tables.

The plan is data an admin loads, never code: this reads the file, maps named people to users and everything else to notes, and shows what it
would do unless told to apply. It is idempotent (a motion is found by its key, a channel by its import key) and never touches a verdict, a
state an admin has since changed or a task. Example figures are not loaded (the doc says the mock's results are examples).
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.marketing_plan.vocabulary import STATE_LABELS, WORKS_IN
from gtm.platform.identity import UserRecord

PLAN_FILE = Path(__file__).resolve().parent / "plan.json"  # inside the package, so it ships in the image
_WORKS = [("content sequence", "content_sequence"), ("review and send", "review_send"), ("my day", "my_day"), ("crm email sequences", "email_sequences"), ("events checklist", "events_checklist"),
          ("marketing inbound", "inbound"), ("outside the crm", "outside"), ("marketing signals", "signals")]
_STATE = {label.lower(): key for key, label in STATE_LABELS.items()} | {"built, switched off": "built_off", "see events tab": "see_events"}
assert set(WORKS_IN) == {v for _, v in _WORKS}


def works_in_of(text: str) -> str | None:
    low = text.lower()
    return next((key for prefix, key in _WORKS if low.startswith(prefix)), None)


def state_of(text: str) -> tuple[str, str | None]:
    """'Blocked: client numbers' is blocked with a reason; 'See Events tab' is its own state (it counts as running), pointing at Events."""
    head, _, reason = text.partition(":")
    key = _STATE.get(head.strip().lower()) or _STATE.get(text.strip().lower())
    if key is None:
        raise ValueError(f"Unknown state {text!r}")
    return key, (reason.strip() or ("See the Events tab" if text.strip().lower() == "see events tab" else None))


def person_of(text: str, by_first: dict[str, UserRecord]) -> tuple[UserRecord | None, str | None]:
    """A single known first name is the person. 'Harika writes, Vinay checks' is Harika with the whole text as a note. 'None' and roles are notes only."""
    words = re.findall(r"[A-Za-z]+", text)
    if words and words[0].lower() in by_first and words[0].lower() != "none":
        return by_first[words[0].lower()], (text if text.strip().lower() != words[0].lower() else None)
    return None, text or None


def key_of(motion: str, channel: str) -> str:
    return hashlib.sha1(f"{motion}|{channel}".encode()).hexdigest()


async def apply(session: AsyncSession, *, dry_run: bool, plan_file: Path = PLAN_FILE) -> dict:
    plan = json.loads(plan_file.read_text())["motions"]
    users = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)))).all()
    by_first: dict[str, UserRecord] = {}
    for u in users:
        by_first.setdefault(u.name.split()[0].lower(), u)
    counts: Counter = Counter()
    unmatched: Counter = Counter()
    for m in plan:
        record = await session.scalar(select(MotionRecord).where(MotionRecord.key == m["key"]))
        if record is None:
            counts["motions to create"] += 1
            record = MotionRecord(key=m["key"], letter=m["letter"], name=m["name"], purpose=m["purpose"], goal=m["goal"], sort_order=m["sort_order"], program_value=m["key"], lead_user_ids=[])
            leads = [by_first.get(w.strip().lower()) for w in m["lead"].split(",")]
            record.lead_user_ids = [str(u.id) for u in leads if u]
            record.lead_note = None if all(leads) else m["lead"]
            unmatched.update(w.strip() for w, u in zip(m["lead"].split(","), leads) if u is None)
            if not dry_run:
                session.add(record)
                await session.flush()
        else:
            counts["motions already there"] += 1
        existing = {c.import_key for c in (await session.scalars(select(ChannelRecord).where(ChannelRecord.motion_id == record.id))).all()} if not dry_run or record.id else set()
        for n, c in enumerate(m["channels"], 1):
            ikey = key_of(m["key"], c["name"])
            if ikey in existing:
                counts["channels already there"] += 1
                continue
            owner, owner_note = person_of(c["owner"], by_first)
            approver, approver_note = person_of(c["approver"], by_first)
            state, reason = state_of(c["state"])
            for who, found in ((c["owner"], owner), (c["approver"], approver)):
                if found is None:
                    unmatched[who] += 1
            counts["channels to create"] += 1
            if not dry_run:
                session.add(ChannelRecord(
                    motion_id=record.id, name=c["name"], owner_user_id=owner.id if owner else None, owner_note=owner_note, rhythm=c["rhythm"], works_in=works_in_of(c["works_in"]),
                    approver_user_id=approver.id if approver else None, approver_note=approver_note, tool=c["tool"], measured_by=c["measured_by"], state=state, state_reason=reason,
                    sort_order=n, import_key=ikey))
    if not dry_run:
        await session.commit()
    return {"dry_run": dry_run, **counts, "kept as a note (no matching user)": dict(unmatched)}
