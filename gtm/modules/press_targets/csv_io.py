"""CSV export and the CSV import (dry run first) for the press target list. The import only ever creates rows: a row that matches an existing name + outlet is skipped, never changed."""
from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.press_targets import service
from gtm.modules.press_targets.models import PressTargetRecord as Target
from gtm.modules.press_targets.schemas import KINDS, STATUSES, PressImportResult, PressImportRow, PressTarget
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

MAX_BYTES = 2_000_000
MAX_ROWS = 2000
EXPORT_COLUMNS = ["name", "outlet", "kind", "status", "owner", "last_contact", "last_contact_set_by", "notes", "pitch_piece"]
ALIASES = {
    "name": "name", "person": "name", "contact": "name", "full_name": "name",
    "outlet": "outlet", "firm": "outlet", "publication": "outlet", "company": "outlet", "organisation": "outlet", "organization": "outlet",
    "kind": "kind", "type": "kind", "status": "status", "stage": "status",
    "owner": "owner", "owner_email": "owner", "last_contact": "last_contact", "last_contact_on": "last_contact", "last_contacted": "last_contact",
    "notes": "notes", "note": "notes",
}  # fmt: skip


def _safe(value: str | None) -> str:
    """A cell a spreadsheet would read as a formula gets a leading apostrophe."""
    text = value or ""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _unsafe(value: str) -> str:
    return value[1:] if value[:1] == "'" and value[1:2] in ("=", "+", "-", "@") else value


async def export_csv(session: AsyncSession, targets: list[PressTarget]) -> str:
    emails = {u.id: u.email for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_({t.owner.id for t in targets if t.owner})))).all()} if any(t.owner for t in targets) else {}
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(EXPORT_COLUMNS)
    for t in targets:
        writer.writerow([_safe(v) for v in (
            t.name, t.outlet, t.kind, t.status, emails.get(t.owner.id, t.owner.name) if t.owner else "", t.last_contact_on.isoformat() if t.last_contact_on else "",
            t.last_contact_set_by.name if t.last_contact_set_by else "", t.notes or "", t.pitch_piece.title if t.pitch_piece else "")])  # fmt: skip
    return out.getvalue()


def _key(header: str) -> str | None:
    return ALIASES.get(re.sub(r"[^a-z0-9]+", "_", header.strip().lower()).strip("_"))


def _choice(raw: str, allowed: tuple[str, ...], default: str, what: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
    if not value:
        return default
    if value == "podcast":
        value = "podcast_host"
    if value not in allowed:
        raise ValueError(f"{what} '{raw.strip()}' is not one of: {', '.join(allowed)}.")
    return value


async def _owners(session: AsyncSession) -> tuple[dict[str, list[uuid.UUID]], dict[str, list[uuid.UUID]]]:
    by_email: dict[str, list[uuid.UUID]] = {}
    by_name: dict[str, list[uuid.UUID]] = {}
    for user in (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)))).all():
        by_email.setdefault((user.email or "").lower(), []).append(user.id)
        by_name.setdefault(" ".join((user.name or "").lower().split()), []).append(user.id)
    return by_email, by_name


async def run_import(session: AsyncSession, actor: Actor, content: bytes, *, dry_run: bool) -> PressImportResult:
    """Read the file and say, row by row, what would be created, skipped (already on the list or repeated in the file) or refused (and why). With dry_run False it creates only the 'create' rows."""
    if len(content) > MAX_BYTES:
        raise Unprocessable("That file is too big (2 MB at most).")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise Unprocessable("Save the file as CSV in UTF-8 and try again.") from error
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header:
        raise Unprocessable("The file is empty.")
    columns = {i: _key(h) for i, h in enumerate(header)}
    if "name" not in columns.values() or "outlet" not in columns.values():
        raise Unprocessable("The first row must have a name column and an outlet column.")
    emails, names = await _owners(session)
    live = {(n, o) for n, o in ((a.lower(), b.lower()) for a, b in (await session.execute(select(Target.name, Target.outlet).where(Target.archived_at.is_(None)))).all())}
    seen: dict[tuple[str, str], int] = {}
    rows: list[PressImportRow] = []
    creates: list[tuple[int, dict]] = []
    for number, cells in enumerate(reader, start=2):
        if not any(c.strip() for c in cells):
            continue
        if len(rows) >= MAX_ROWS:
            raise Unprocessable(f"Too many rows (at most {MAX_ROWS} at a time). Split the file.")
        data = {columns[i]: _unsafe(c.strip()) for i, c in enumerate(cells) if columns.get(i)}
        name, outlet = service.tidy(data.get("name")) or "", service.tidy(data.get("outlet")) or ""

        def add(action: str, reason: str | None = None, name=name, outlet=outlet, number=number) -> None:
            rows.append(PressImportRow(row=number, name=name, outlet=outlet, action=action, reason=reason))  # type: ignore[arg-type]

        if not name or not outlet:
            add("refuse", "Both a name and an outlet are needed.")
            continue
        if len(name) > 200 or len(outlet) > 200:
            add("refuse", "The name or outlet is longer than 200 characters.")
            continue
        key = (name.lower(), outlet.lower())
        if key in live:
            add("skip", "Already on the list.")
            continue
        if key in seen:
            add("skip", f"The same name and outlet is on row {seen[key]} of this file.")
            continue
        try:
            record = {"name": name, "outlet": outlet, "kind": _choice(data.get("kind", ""), KINDS, "other", "Kind"), "status": _choice(data.get("status", ""), STATUSES, "to_pitch", "Status"),
                      "notes": service.tidy_notes(data.get("notes")), "owner_id": None, "last_contact_on": None}  # fmt: skip
            owner = data.get("owner", "").strip()
            if owner:
                found = emails.get(owner.lower()) or names.get(" ".join(owner.lower().split())) or []
                if len(found) != 1:
                    raise ValueError(f"Owner '{owner}' matches {'nobody' if not found else 'more than one person'}. Use their CRM email.")
                record["owner_id"] = found[0]
            if data.get("last_contact"):
                try:
                    record["last_contact_on"] = date.fromisoformat(data["last_contact"])
                except ValueError as error:
                    raise ValueError(f"Last contact '{data['last_contact']}' is not a date. Use YYYY-MM-DD.") from error
                if record["last_contact_on"] > utc_now_naive().date():
                    raise ValueError("The last contact is in the future.")
            if record["notes"] and len(record["notes"]) > 5000:
                raise ValueError("The notes are longer than 5000 characters.")
        except ValueError as error:
            add("refuse", str(error))
            continue
        seen[key] = number
        creates.append((number, record))
        add("create")

    if not dry_run:
        now = utc_now_naive()
        skipped: dict[int, str] = {}
        for number, record in creates:
            target = Target(id=uuid.uuid4(), **record, created_by_id=actor.user_id, created_at=now, updated_at=now)
            if record["last_contact_on"]:
                target.last_contact_set_by_id, target.last_contact_set_at = actor.user_id, now
            try:
                async with session.begin_nested():
                    session.add(target)
                    await session.flush()
            except IntegrityError:
                skipped[number] = "Already on the list."  # someone added it while the file was being read
                continue
            await service.note(session, target.id, "imported", actor.user_id, "Added from a CSV import")
        await session.commit()
        if skipped:
            for row in rows:
                if row.row in skipped:
                    row.action, row.reason = "skip", skipped[row.row]
    count = lambda action: sum(1 for r in rows if r.action == action)  # noqa: E731
    return PressImportResult(dry_run=dry_run, create=count("create"), skip=count("skip"), refuse=count("refuse"), rows=rows)



