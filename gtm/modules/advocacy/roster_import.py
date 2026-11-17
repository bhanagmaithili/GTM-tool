"""The 13-client roster (D37-2): fill each client's permission record from a CSV. Check first, then apply the same file.

It only ever fills EMPTY fields (the sign-off link, the signed-off date, who agreed, notes) of the permission record of an account that already exists and is a customer;
it never creates an account, never overwrites a value a person set, and never writes a naming field: whether a client is named or anonymised, and the name that stands in
for it, live on Approved facts (client_facts), so the roster's naming is only compared with them and a disagreement refuses the row. The account owner is not stored on the
permission record: it is checked (no owner, or two owners) and reported, never guessed. The keeper (named by the caller, never built in) is looked up among active users by name and never created.
Nothing is sent.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import Boolean, String, column, func, inspect, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy import permissions
from gtm.modules.advocacy.models import ClientPermissionEventRecord as Event
from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.modules.prospecting.sources import normalize_domain
from gtm.platform import workspace
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

MAX_BYTES = 200_000
MAX_ROWS = 100
KINDS = ("quote", "logo", "case_study", "reference", "other")
DEFAULT_KIND = "logo"  # "may we name them" is the logo permission; a CSV column `kind` can say otherwise
NAMING = ("named", "anonymised", "none", "unknown")
HEADINGS = {
    "client": {"client", "clientname", "account", "accountname", "customer", "domain", "clientdomain", "clientaccountnameordomain", "clientaccountordomain"},
    "naming": {"permissionstatus", "permission", "naming", "status", "namedanonymised", "namedoranonymised"},
    "display": {"displayname", "anonymisedname", "anonymizedname", "standsin"},
    "link": {"signofflink", "signoffurl", "signoff", "link", "evidenceurl", "signedofflink"},
    "date": {"signedoffdate", "signoffdate", "signedoffon", "agreedon", "date"},
    "owner": {"accountowner", "owner", "owneremail", "owneruserorname"},
    "notes": {"notes", "note"},
    "agreed_by": {"agreedby", "grantedby", "signedoffby", "clientcontact"},  # optional: who at the client agreed (a named, granted record needs it)
    "kind": {"kind", "permissionkind"},  # optional
}
FILLABLE = ("evidence_url", "granted_on", "granted_by_name", "notes")
Action = Literal["create", "fill", "skip_exists", "refuse"]

_accounts = table("companies", column("id", UUID(as_uuid=True)), column("name", String), column("domain", String), column("additional_domains", JSONB), column("assigned_to_id", UUID(as_uuid=True)), column("deleted_at"))
_deals = workspace.table("deals", column("company_id", UUID(as_uuid=True)), column("stage", String), column("assigned_to_id", UUID(as_uuid=True)), column("deleted_at"))
_facts = table("client_facts", column("account_id", UUID(as_uuid=True)), column("status", String), column("named", Boolean), column("anonymised_name", String))


class RosterRow(BaseModel):
    line: int
    client: str
    naming: str
    display_name: str | None = None
    link: str | None = None
    signed_on: date | None = None
    owner: str | None = None
    notes: str | None = None
    agreed_by: str | None = None
    kind: str = DEFAULT_KIND
    problem: str | None = None  # a malformed row, refused before anything is looked up


class Outcome(BaseModel):
    line: int
    client: str
    account_id: uuid.UUID | None = None
    account: str | None = None
    action: Action
    reason: str | None = None
    fills: dict[str, Any] = Field(default_factory=dict, description="The fields that would be written (or were), only ever empty ones.")
    kept: list[str] = Field(default_factory=list, description="Fields where the roster differs from what a person already set: left as it is.")
    naming_check: str = ""
    owner_flag: str = ""
    owners_found: list[str] = Field(default_factory=list)
    permission_id: uuid.UUID | None = None
    new_status: str | None = None


class Report(BaseModel):
    file_sha: str
    applied: bool
    keeper: str
    outcomes: list[Outcome]

    def count(self, action: str) -> int:
        return sum(1 for o in self.outcomes if o.action == action)


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _day(value: str) -> date | None:
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    return None  # a slashed date is refused: 03/04/2026 can be read two ways


def read(data: bytes) -> list[RosterRow]:
    """The CSV as rows; a bad row carries its problem instead of being guessed."""
    if len(data) > MAX_BYTES:
        raise Unprocessable("That file is too big for a roster.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise Unprocessable("That file isn't UTF-8 text: save it as a CSV (UTF-8).") from error
    reader = csv.reader(io.StringIO(text))
    columns: dict[int, str] = {}
    for position, name in enumerate(next(reader, None) or []):
        for field, names in HEADINGS.items():
            if _key(name) in names and field not in columns.values():
                columns[position] = field
    missing = [label for field, label in (("client", "client (name or domain)"), ("naming", "permission status")) if field not in columns.values()]
    if missing:
        raise Unprocessable("The file needs these columns: client, permission status, display name, sign-off link, signed-off date, account owner, notes. Missing: " + ", ".join(missing) + ".")
    rows: list[RosterRow] = []
    for line, cells in enumerate(reader, start=2):
        if not any(c.strip() for c in cells):
            continue
        got = {field: (cells[position].strip() if position < len(cells) else "") for position, field in columns.items()}
        naming = _key(got.get("naming", ""))
        naming = {"named": "named", "anonymised": "anonymised", "anonymized": "anonymised", "anon": "anonymised", "none": "none", "no": "none", "unknown": "unknown", "": "unknown"}.get(naming, "?")
        kind = (got.get("kind") or DEFAULT_KIND).lower().replace(" ", "_")
        signed = _day(got["date"]) if got.get("date") else None
        problem = (
            "No client." if not got.get("client") else f"“{got.get('naming')}” is not a permission status (named, anonymised, none, unknown)." if naming == "?"
            else f"“{kind}” is not a permission kind ({', '.join(KINDS)})." if kind not in KINDS
            else "The sign-off must be a link (https://…)." if got.get("link") and not re.match(r"https?://", got["link"])
            else "The signed-off date isn't a date: write it as 2026-04-30 or 30 Apr 2026." if got.get("date") and signed is None else None
        )  # fmt: skip
        rows.append(RosterRow(line=line, client=got.get("client", ""), naming=naming, display_name=got.get("display") or None, link=got.get("link") or None, signed_on=signed,
                              owner=got.get("owner") or None, notes=got.get("notes") or None, agreed_by=got.get("agreed_by") or None, kind=kind, problem=problem))  # fmt: skip
    if len(rows) > MAX_ROWS:
        raise Unprocessable(f"That file has {len(rows)} rows: a roster has at most {MAX_ROWS}.")
    if not rows:
        raise Unprocessable("That file has no rows under the heading.")
    return rows


async def keeper_of(session: AsyncSession, name: str) -> UserRecord:
    """The keeper, looked up by name among active users. Never created: none or several refuses the whole run."""
    found = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True), func.lower(UserRecord.name).like(name.lower() + "%")))).all()
    if len(found) != 1:
        raise Unprocessable(f"Expected exactly one active user named “{name}”, found {len(found)}: nobody is created, fix the user first.")
    return found[0]


async def _user_named(session: AsyncSession, text: str) -> tuple[UserRecord | None, str | None]:
    hits = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True), or_(func.lower(UserRecord.email) == text.lower(), func.lower(UserRecord.name) == text.lower())))).all()
    if len(hits) == 1:
        return hits[0], None
    return None, f"“{text}” matches {'nobody' if not hits else 'more than one person'}."


async def _match(session: AsyncSession, client: str) -> tuple[Any | None, str | None]:
    """The one account for a domain, else for an exact name. Ambiguous or missing is a reason, not a guess; nothing is created."""
    live = _accounts.c.deleted_at.is_(None)
    domain = normalize_domain(client) if "." in client and " " not in client.strip() else ""
    if domain:
        hits = (await session.execute(select(_accounts).where(live, or_(func.lower(_accounts.c.domain) == domain, _accounts.c.additional_domains.contains([domain]))))).all()
        if len(hits) > 1:
            return None, f"{len(hits)} accounts have the domain {domain}: use the exact account name or fix the duplicates."
        if hits:
            return hits[0], None
    hits = (await session.execute(select(_accounts).where(live, func.lower(_accounts.c.name) == " ".join(client.lower().split())))).all()
    if len(hits) > 1:
        return None, f"{len(hits)} accounts are called “{client}”: use the domain."
    return (hits[0], None) if hits else (None, f"No account has the domain or exact name “{client}”: an account is never created here.")


async def _facts_have_naming(session: AsyncSession) -> bool:
    def look(sync_session) -> bool:
        return {"named", "anonymised_name"} <= {c["name"] for c in inspect(sync_session.connection()).get_columns("client_facts")}

    return await session.run_sync(look)


async def naming_check(session: AsyncSession, row: RosterRow, account_id: uuid.UUID, available: bool) -> tuple[str, str | None]:
    """Compare the roster's naming with Approved facts (where it lives). Returns a note and, on a disagreement, the conflict."""
    if row.naming in ("none", "unknown"):
        return ("the roster records no naming", None)
    if not available:
        return ("Approved facts carry no naming yet: not compared", None)
    facts = (await session.execute(select(_facts.c.named, _facts.c.anonymised_name).where(_facts.c.account_id == account_id, _facts.c.status != "retired"))).all()
    if not facts:
        return ("no Approved facts for this client yet: the roster's naming is not written anywhere", None)
    wants_named = row.naming == "named"
    clash = [f for f in facts if bool(f.named) != wants_named]
    if clash:
        return ("", f"Naming conflict: the roster says {row.naming} but {len(clash)} of {len(facts)} Approved fact(s) say {'named' if not wants_named else 'anonymised'}. Fix one side; nothing was written.")
    stands = {(f.anonymised_name or "").strip().lower() for f in facts if (f.anonymised_name or "").strip()}
    if row.naming == "anonymised" and row.display_name and stands and row.display_name.strip().lower() not in stands:
        return ("", f"Display name conflict: the roster says “{row.display_name}” but Approved facts say “{sorted(stands)[0]}”. Nothing was written.")
    return ("agrees with Approved facts", None)


async def owners_of(session: AsyncSession, account_id: uuid.UUID, csv_owner: str | None) -> tuple[list[UserRecord], str, str | None]:
    """Everyone who owns the account: its own rep, the reps on its Closed Won deals, and the owner the roster names. One is the owner; none or two is a flag."""
    ids: set[uuid.UUID] = set()
    own = await session.scalar(select(_accounts.c.assigned_to_id).where(_accounts.c.id == account_id))
    if own:
        ids.add(own)

    async def deal_reps() -> list:
        return list(await session.scalars(select(_deals.c.assigned_to_id).where(_deals.c.company_id == account_id, _deals.c.stage == "closed_won", _deals.c.deleted_at.is_(None), _deals.c.assigned_to_id.is_not(None)).distinct()))

    ids.update(await permissions._as_sales(session, deal_reps))
    problem = None
    if csv_owner:
        person, problem = await _user_named(session, csv_owner)
        if person:
            ids.add(person.id)
    people = list((await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()) if ids else []
    flag = "no owner" if not people else "two owners" if len(people) > 1 else ""
    if flag == "two owners":
        flag = f"{len(people)} owners"
    return people, flag + (f" (roster: {problem})" if problem else ""), problem


async def plan(session: AsyncSession, data: bytes, keeper: str) -> tuple[list[Outcome], dict[int, Any]]:
    """Every row with what would happen to it. Reads only. The second value is the work for apply."""
    rows = read(data)
    await keeper_of(session, keeper)
    available = await _facts_have_naming(session)
    seen: dict[uuid.UUID, int] = {}
    out: list[Outcome] = []
    work: dict[int, Any] = {}
    for row in rows:
        base: dict[str, Any] = {"line": row.line, "client": row.client}
        if row.problem:
            out.append(Outcome(**base, action="refuse", reason=row.problem))
            continue
        account, why = await _match(session, row.client)
        if account is None:
            out.append(Outcome(**base, action="refuse", reason=why))
            continue
        base |= {"account_id": account.id, "account": account.name}
        if account.id in seen:
            out.append(Outcome(**base, action="refuse", reason=f"The account is already on line {seen[account.id]} of this file."))
            continue
        seen[account.id] = row.line
        if account.id not in await permissions.customers_of(session, {account.id}):
            out.append(Outcome(**base, action="refuse", reason="Not a customer yet: permissions are recorded for accounts with a Closed Won deal."))
            continue
        note, clash = await naming_check(session, row, account.id, available)
        people, flag, _ = await owners_of(session, account.id, row.owner)
        base |= {"naming_check": note, "owner_flag": flag, "owners_found": [p.name for p in people]}
        if clash:
            out.append(Outcome(**base, action="refuse", reason=clash))
            continue
        existing = (await session.scalars(select(Permission).where(Permission.account_id == account.id, Permission.kind == row.kind))).all()
        if len(existing) > 1:
            out.append(Outcome(**base, action="refuse", reason=f"{len(existing)} {row.kind} permission records exist for this account: say which one by hand."))
            continue
        wanted = {"evidence_url": row.link, "granted_on": row.signed_on, "granted_by_name": row.agreed_by, "notes": row.notes}
        if existing:
            record = existing[0]
            fills = {f: v for f, v in wanted.items() if v not in (None, "") and getattr(record, f) in (None, "")}
            kept = [f for f, v in wanted.items() if v not in (None, "") and getattr(record, f) not in (None, "") and getattr(record, f) != v]
            action = "fill" if fills else "skip_exists"
            out.append(Outcome(**base, action=action, permission_id=record.id, fills=fills, kept=kept, reason=None if fills else "Left as it is: nothing empty to fill."))
            work[row.line] = (row, record.id, fills, people)
            continue
        if row.naming == "none":
            out.append(Outcome(**base, action="skip_exists", reason="The roster says no permission: no record to make."))
            continue
        granted = row.naming in ("named", "anonymised") and bool(row.link and row.agreed_by)
        fills = {f: v for f, v in wanted.items() if v not in (None, "")}
        if granted:
            fills["granted_on"] = row.signed_on or permissions.today()
        reason = None if granted or row.naming == "unknown" else "Recorded as requested, not granted: a granted permission needs who at the client agreed and the sign-off link."
        out.append(Outcome(**base, action="create", fills=fills, new_status="granted" if granted else "requested", reason=reason))
        work[row.line] = (row, None, fills, people)
    return out, work


def report(outcomes: list[Outcome], sha: str, applied: bool, keeper: UserRecord) -> Report:
    return Report(file_sha=sha, applied=applied, keeper=keeper.name, outcomes=outcomes)


async def check(session: AsyncSession, data: bytes, keeper: str) -> Report:
    """The dry run: what would be created, filled, left alone or refused. Nothing is written."""
    outcomes, _ = await plan(session, data, keeper)
    return report(outcomes, hashlib.sha256(data).hexdigest(), False, await keeper_of(session, keeper))


async def apply(session: AsyncSession, by_id: uuid.UUID, data: bytes, confirm_sha: str, keeper: str, journal=None) -> Report:
    """Write the planned rows, each in its own savepoint so one bad row holds nothing back. Needs the sha of the check of this same file."""
    sha = hashlib.sha256(data).hexdigest()
    if confirm_sha != sha:
        raise Conflict("Check this file first: run the check on exactly this file and send back its file_sha.")
    keeper_user = await keeper_of(session, keeper)
    outcomes, work = await plan(session, data, keeper)
    now = utc_now_naive()
    for outcome in outcomes:
        if outcome.line not in work:
            continue
        row, permission_id, fills, people = work[outcome.line]
        owner = ", ".join(p.name for p in people) if len(people) == 1 else ("no owner" if not people else "two owners, not chosen: " + ", ".join(p.name for p in people))
        try:
            async with session.begin_nested():
                if permission_id is None:
                    record = Permission(id=uuid.uuid4(), account_id=outcome.account_id, kind=row.kind, status=outcome.new_status or "requested", created_by_id=keeper_user.id, created_at=now, updated_at=now, **fills)
                    session.add(record)
                    await session.flush()  # the permission row exists before its history row points at it
                    session.add(Event(permission_id=record.id, kind="created", by_id=by_id, body=f"from the client roster; keeper {keeper_user.name}; account owner: {owner}", created_at=now))
                    permissions.checked({"status": record.status, "granted_by_name": record.granted_by_name, "evidence_url": record.evidence_url, "granted_on": record.granted_on, "expires_on": None})
                    if journal:
                        journal("created", "client_permissions", record.id, account_id=str(outcome.account_id))
                else:
                    record = await session.get(Permission, permission_id)
                    old = {f: getattr(record, f) for f in permissions.FIELDS}
                    for field, value in fills.items():
                        if getattr(record, field) in (None, ""):  # re-checked: a value set since the check stays
                            setattr(record, field, value)
                    body = permissions.describe(old, {f: getattr(record, f) for f in permissions.FIELDS})
                    if body:
                        permissions.log(session, record, _Who(by_id), "changed", f"from the client roster (empty fields only; keeper {keeper_user.name}; account owner: {owner}): {body}")
                        if journal:
                            journal("updated", "client_permissions", record.id, before={f: str(old[f]) for f in fills})
                await session.flush()
        except Unprocessable as error:
            outcome.action, outcome.reason = "refuse", f"Left out: {error}"
    await session.commit()
    return report(outcomes, sha, True, keeper_user)


class _Who:
    """The bit of an actor ``permissions.log`` reads."""

    def __init__(self, user_id: uuid.UUID) -> None:
        self.user_id = user_id
