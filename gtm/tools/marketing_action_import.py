"""Load the Marketing action items (the "Marketing backlog - CRM import file") as Marketing tasks. A DRY RUN unless told to apply.

One CSV row is one task, keyed by its external_id (M-###) in tasks.import_key, so running it twice never doubles a task. Columns: external_id, program, channel,
channel_mapped, title, owner_email, owner_name, assignable, approver_email, approver_name, due_date, type, done_when, depends_on, recurring, status,
blocked_reason, source_note.

Rules (CRM Agent, 16 Nov):
- owner and approver are found by email (case-insensitive, an active user). A row with no owner (assignable=no, 58 rows) is imported UNASSIGNED and its owner_name is kept
  in the description; an email nobody has is reported as unmatched and the task is imported unassigned too.
- type "conversion fix": the channel is left blank (conversion is a section inside each motion).
- a program or channel that is not yet on the admin's list (Settings > Fields & options > Marketing programs) is reported, not dropped: add them first (--programs prints the
  list the file needs), and the task keeps the program and channel text as given.
- depends_on may hold several ids and free text: the first M-### found becomes depends_on_id (a task has one prerequisite) and the full text is kept in the description; recurring weekly|monthly becomes the task's recurrence; status Blocked stays an open task
  whose description says why.

The dry run runs in a READ ONLY transaction and is rolled back; it prints the counts and writes REPORT.csv, one line per row. Nothing is sent.

    python -m gtm.tools.marketing_action_import --csv FILE [--report OUT.csv] [--programs]      # the dry run
    python -m gtm.tools.marketing_action_import --csv FILE --apply --as EMAIL                   # writes; held for Rakesh's typed word
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import re
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import partial

from sqlalchemy import select, text

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.tasks.repo import tasks
from gtm.platform import picklists, workspace
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

ENTITY, FIELD = "task", "marketing_program"
CONVERSION_FIX = "conversion fix"
REPORT_COLUMNS = ["external_id", "action", "program", "channel", "title", "owner", "approver", "problems"]


@dataclass
class Row:
    external_id: str
    program: str | None
    channel: str | None
    title: str
    owner_email: str
    owner_name: str
    approver_email: str
    due: datetime | None
    type: str
    done_when: str | None
    depends_on: list[str]
    recurrence: str | None
    status: str
    blocked_reason: str
    source_note: str
    waits: str = ""
    problems: list[str] = field(default_factory=list)

    def description(self) -> str:
        lines = [f"Type: {self.type}" if self.type else "", f"Owner (from the backlog): {self.owner_name}" if self.owner_name else "",
                 f"Blocked: {self.blocked_reason}" if self.status.lower() == "blocked" and self.blocked_reason else "",
                 f"Waits for: {self.waits}" if self.waits and (len(self.depends_on) != 1 or self.waits != self.depends_on[0]) else "", self.source_note]
        return "\n".join(line for line in lines if line)


def _cell(raw: dict, key: str) -> str:
    return (raw.get(key) or "").strip()


def parse(path: str) -> list[Row]:
    """The file's rows, cleaned; a row's own problems (no title, bad date, repeated id) are listed on it and the row is skipped by the plan."""
    rows, seen = [], set()
    with open(path, newline="", encoding="utf-8-sig") as handle:
        for raw in csv.DictReader(handle):
            get = partial(_cell, raw)
            kind = get("type").lower()
            row = Row(get("external_id"), get("program") or None, None if kind == CONVERSION_FIX else (get("channel") or None), get("title"), get("owner_email").lower(), get("owner_name"),
                      get("approver_email").lower(), None, kind, get("done_when") or None, re.findall(r"M-\d+", get("depends_on")),
                      (get("recurring").lower() if get("recurring").lower() in ("weekly", "monthly") else None), get("status"), get("blocked_reason"), get("source_note"), get("depends_on"))
            if get("due_date"):
                try:
                    row.due = datetime.combine(date.fromisoformat(get("due_date")), datetime.min.time())
                except ValueError:
                    row.problems.append(f"bad due date {get('due_date')!r}")
            if not row.external_id:
                row.problems.append("no external_id")
            elif row.external_id in seen:
                row.problems.append("repeated external_id")
            seen.add(row.external_id)
            if not row.title:
                row.problems.append("no title")
            rows.append(row)
    return rows


@dataclass
class Plan:
    rows: list[Row]
    new: list[Row]
    existing: list[Row]
    skipped: list[Row]
    notes: dict[str, list[str]]  # external_id -> things worth knowing (unmatched owner, program not on the list...)
    users: dict[str, uuid.UUID]
    counts: Counter


async def build_plan(session, rows: list[Row]) -> Plan:
    users = {u.email.lower(): u.id for u in (await session.execute(select(UserRecord).where(UserRecord.is_active.is_(True)))).scalars()}
    have = set((await session.scalars(select(tasks.c.import_key).where(tasks.c.import_key.is_not(None), tasks.c.workspace == workspace.MARKETING))).all())
    options = {o.value: set(o.items or []) for o in await picklists.options(session, ENTITY, FIELD)}
    ids = {r.external_id for r in rows}
    notes: dict[str, list[str]] = defaultdict(list)
    counts: Counter = Counter()
    new, existing, skipped = [], [], []
    for r in rows:
        if r.problems:
            skipped.append(r)
            counts["skipped (bad row)"] += 1
            continue
        if r.external_id in have:
            existing.append(r)
            counts["already imported"] += 1
            continue
        new.append(r)
        if not r.owner_email:
            counts["unassigned (no owner in file)"] += 1
        elif r.owner_email not in users:
            counts["unmatched owner"] += 1
            notes[r.external_id].append(f"owner {r.owner_email} not a user")
        if r.approver_email and r.approver_email not in users:
            counts["unmatched approver"] += 1
            notes[r.external_id].append(f"approver {r.approver_email} not a user")
        if r.program and r.program not in options:
            counts["program not on the list"] += 1
            notes[r.external_id].append(f"program {r.program!r} not on the list")
        elif r.program and r.channel and options[r.program] and r.channel not in options[r.program]:
            counts["channel not on the list"] += 1
            notes[r.external_id].append(f"channel {r.channel!r} not on {r.program!r}")
        for d in r.depends_on:
            if d not in ids:
                counts["depends_on not in the file"] += 1
                notes[r.external_id].append(f"depends_on {d} not in the file")
        if len(r.depends_on) > 1:
            counts["more than one depends_on (first used)"] += 1
        if r.recurrence:
            counts["repeating"] += 1
        if r.status.lower() == "blocked":
            counts["blocked"] += 1
    return Plan(rows, new, existing, skipped, notes, users, counts)


def programs_needed(rows: list[Row]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in rows:
        if r.program:
            out.setdefault(r.program, [])
            if r.channel and r.channel not in out[r.program]:
                out[r.program].append(r.channel)
    return out


def report_lines(plan: Plan) -> list[dict]:
    status = {id(r): "skipped" for r in plan.skipped} | {id(r): "already imported" for r in plan.existing} | {id(r): "would create" for r in plan.new}
    return [{"external_id": r.external_id, "action": status[id(r)], "program": r.program or "", "channel": r.channel or "", "title": r.title, "owner": r.owner_email or r.owner_name,
             "approver": r.approver_email, "problems": "; ".join(r.problems + plan.notes.get(r.external_id, []))} for r in plan.rows]


def summary(plan: Plan) -> str:
    lines = [f"rows in file: {len(plan.rows)}", f"would create: {len(plan.new)}", f"already imported (skipped): {len(plan.existing)}", f"bad rows (skipped): {len(plan.skipped)}"]
    lines += [f"{k}: {v}" for k, v in sorted(plan.counts.items()) if not k.startswith(("already", "skipped"))]
    for label, key in (("owner", "unmatched owner"), ("approver", "unmatched approver")):
        names = sorted({n.split()[1] for ns in plan.notes.values() for n in ns if n.startswith(label + " ")})
        if names:
            lines.append(f"{key} emails: {', '.join(names)}")
    return "\n".join(lines)


async def apply(session, plan: Plan, actor_id: uuid.UUID) -> int:
    """Insert the new tasks (marketing workspace, import_key = external_id), then set depends_on_id once every task exists. One transaction: all or none."""
    now, made = utc_now_naive(), {}
    for r in plan.new:
        task_id = uuid.uuid4()
        made[r.external_id] = task_id
        await session.execute(tasks.insert().values(
            id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=r.title[:500], description=r.description() or None, status="open", priority="medium", source="import",
            due_at=r.due, assigned_to_id=plan.users.get(r.owner_email), created_by_id=actor_id, program=r.program, channel=r.channel, approver_id=plan.users.get(r.approver_email),
            done_when=r.done_when, recurrence=r.recurrence, import_key=r.external_id, created_at=now, updated_at=now, workspace=workspace.MARKETING))  # fmt: skip
    known = dict((await session.execute(select(tasks.c.import_key, tasks.c.id).where(tasks.c.import_key.in_({d for r in plan.new for d in r.depends_on}), tasks.c.workspace == workspace.MARKETING))).all())
    for r in plan.new:
        target = next((known.get(d) or made.get(d) for d in r.depends_on if known.get(d) or made.get(d)), None)
        if target:
            await session.execute(tasks.update().where(tasks.c.id == made[r.external_id]).values(depends_on_id=target))
    await session.commit()
    return len(made)


async def run(args: argparse.Namespace) -> None:
    rows = parse(args.csv)
    if args.programs:
        for program, channels in programs_needed(rows).items():
            print(f"{program}: {' | '.join(channels)}")
        return
    async with get_session_factory()() as session:
        if not args.apply:
            await session.execute(text("SET TRANSACTION READ ONLY"))
        plan = await build_plan(session, rows)
        print(summary(plan))
        if args.report:
            with open(args.report, "w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, REPORT_COLUMNS)
                writer.writeheader()
                writer.writerows(report_lines(plan))
        if not args.apply:
            await session.rollback()
            print("dry run: nothing written")
        else:
            actor = plan.users.get(args.as_email.lower())
            if actor is None:
                raise SystemExit(f"--as {args.as_email}: not an active user")
            print(f"created {await apply(session, plan, actor)} tasks")
    await get_engine().dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--csv", required=True)
    parser.add_argument("--report")
    parser.add_argument("--programs", action="store_true", help="print the programs and channels the file needs on the admin's list, then stop")
    parser.add_argument("--apply", action="store_true", help="write the tasks (a production write: only on Rakesh's typed word)")
    parser.add_argument("--as", dest="as_email", default="", help="with --apply: the active user the tasks are created by")
    args = parser.parse_args()
    if args.apply and not args.as_email:
        parser.error("--apply needs --as EMAIL")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
