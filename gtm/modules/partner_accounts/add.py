"""Adding partner accounts by hand or from a file, and the list as a file (Rakesh, 25 Nov).

A partner account is a company plus its Partnerships row. A company already in the CRM (by its domain, whichever workspace works it) is used as is; only a
company the CRM has never seen is made, in a sourcing batch like every other company. Nothing here touches the company's sales AE, SDR or contacts.
Everything is checked before anything is made, so a refused row leaves nothing behind.
"""
from __future__ import annotations

import csv
import io
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import motion as motion_vocabulary
from gtm.modules.accounts import repo as accounts
from gtm.modules.accounts import service as account_service
from gtm.modules.accounts.export import _cell as cell
from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.accounts.partner_vocabulary import MOVED_TO_SALES
from gtm.modules.partner_accounts import reads, sourcing, writes
from gtm.modules.partner_accounts.schemas import ImportRowRefused, NewPartnerAccount, PartnerImportResult
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

MAX_ROWS = 10_000
MAX_BYTES = 10 * 1024 * 1024
MULTI = ";"
EXPORT_HEADER = ["Account ID", "Account", "Domain", "Partner AE", "Partner SDR", "Partner type", "Tier", "Motion", "Platforms", "Source", "Status", "Partner deals", "Last touch (UTC)", "Owner set (UTC)"]


def domain_from(value: str) -> str:
    """infosys.com from "https://www.Infosys.com/about": what the CRM keeps for a company's domain."""
    text = value.strip().lower().replace("https://", "").replace("http://", "").removeprefix("www.")
    return text.split("/")[0].split("?")[0].strip()


async def add(session: AsyncSession, actor: Actor, new: NewPartnerAccount) -> uuid.UUID:
    """The partner account for this domain, made now. Refuses one that is already a partner account, or an owner or tag that doesn't fit."""
    name, domain = new.name.strip(), domain_from(new.domain)
    if not name or "." not in domain or " " in domain:
        raise Unprocessable("Give the account's name and its website domain, for example infosys.com.")
    on_team = {person.id for person in await writes.team(session)}
    for picked in {new.ae_id, new.sdr_id} - {None}:
        if picked not in on_team:
            raise Unprocessable("Partner accounts are owned by the partnerships team. Pick someone who works in Partnerships.")
    types = await writes._allowed(session, "partner_type", new.partner_types) if new.partner_types else []
    platforms = await writes._allowed(session, "platforms", new.platforms) if new.platforms else []
    tier = (await writes._allowed(session, "tier", [new.tier]))[0] if new.tier else None
    source = (await writes._allowed(session, "source", [new.source]))[0] if new.source else None
    motion = new.motion
    if motion and motion not in motion_vocabulary.motions_for(workspace.PARTNER):
        motion = (await writes._allowed(session, "motion", [motion]))[0]
    found = (await accounts.find_by_domains(session, [domain])).get(domain)
    if found is not None and await _is_partner(session, found):
        raise Unprocessable(f"{name} is already a partner account.")
    if found is None:
        made = await account_service.create_accounts(session, actor, [account_service.NewAccount(name, domain, "partnerships", {})], batch_label=f"Partner account - {name}", qualified=True)
        if not made:
            raise Unprocessable(f"{domain} can't be added: it was deleted earlier and is held. Ask an admin.")
        found = made[0]
    now = utc_now_naive()
    row = await sourcing.own(session, found, new.ae_id, {"partner_types": types, "platforms": platforms}, motion, tier, actor.user_id, now, new.sdr_id)
    row.source = source or row.source
    await session.commit()
    return found


async def _is_partner(session: AsyncSession, company_id: uuid.UUID) -> bool:
    row = await session.scalar(select(W).where(W.company_id == company_id, W.workspace.in_((workspace.PARTNER,))))
    return row is not None and row.status != MOVED_TO_SALES


# The file's columns, by the words people use for them (compared lower-case, ignoring spaces and underscores).
COLUMNS = {
    "name": ("account", "accountname", "company", "companyname", "name", "partner", "partnername"),
    "domain": ("domain", "website", "companydomain", "url"),
    "ae": ("partnerae", "ae", "aeemail", "partneraeemail"),
    "sdr": ("partnersdr", "sdr", "sdremail", "partnersdremail"),
    "types": ("partnertype", "partnertypes", "type", "types"),
    "platforms": ("platforms", "platform"),
    "tier": ("tier", "partnertier"),
    "motion": ("motion", "partnermotion"),
    "source": ("source", "partnersource"),
}


def _key(label: object) -> str:
    return str(label or "").strip().lower().replace(" ", "").replace("_", "").replace("-", "")


def read_file(content: bytes, filename: str) -> list[dict[str, str]]:
    """The rows of a CSV or XLSX as {column: text}, by this file's own header; each row carries its number under "#"."""
    if filename.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        try:
            sheet = load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
        except Exception as error:  # a damaged or foreign file: say so plainly
            raise Unprocessable("That isn't a readable .xlsx file. Upload a CSV or an .xlsx.") from error
        table = [[("" if value is None else str(value).strip()) for value in line] for line in sheet.iter_rows(values_only=True)]
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise Unprocessable("That file isn't UTF-8 text. Save it as CSV (UTF-8) or upload an .xlsx.") from error
        table = [[value.strip() for value in line] for line in csv.reader(io.StringIO(text))]
    if not table or not any(table[0]):
        raise Unprocessable("The file is empty. The first row must name the columns, such as Account, Domain and Partner AE.")
    names = [_key(label) for label in table[0]]
    rows = []
    for number, line in enumerate(table[1:], start=2):
        if any(line):
            rows.append({"#": str(number), **{name: line[i] if i < len(line) else "" for i, name in enumerate(names) if name}})
    if len(rows) > MAX_ROWS:
        raise Unprocessable(f"That file has more than {MAX_ROWS:,} rows. Split it and upload it in parts.")
    return rows


def _pick(row: dict[str, str], field: str) -> str:
    return next((row[alias] for alias in COLUMNS[field] if row.get(alias)), "")


def _many(text: str) -> list[str]:
    return list(dict.fromkeys(part.strip() for part in text.replace(",", MULTI).split(MULTI) if part.strip()))


async def import_rows(session: AsyncSession, actor: Actor, rows: list[dict[str, str]]) -> PartnerImportResult:
    """Each row on its own: one refused row (named, with why) never stops the rest."""
    emails = {e.lower(): i for i, e in (await session.execute(select(UserRecord.id, func.lower(UserRecord.email)).where(UserRecord.is_active.is_(True)))).all()}
    # `emails` maps lower-case address to user id: the AE and SDR columns hold addresses.
    created, already, refused = 0, 0, []
    for row in rows:
        name = _pick(row, "name")
        try:
            ae, sdr = _pick(row, "ae").lower(), _pick(row, "sdr").lower()
            if not ae:
                raise Unprocessable("No partner AE. Put the AE's work email in the Partner AE column.")
            for who in (ae, sdr):
                if who and who not in emails:
                    raise Unprocessable(f"{who} isn't a user here.")
            new = NewPartnerAccount(
                name=name or "?", domain=_pick(row, "domain"), ae_id=emails[ae], sdr_id=emails[sdr] if sdr else None, partner_types=_many(_pick(row, "types")),
                platforms=_many(_pick(row, "platforms")), tier=_pick(row, "tier") or None, motion=_pick(row, "motion") or None, source=_pick(row, "source") or None,
            )  # fmt: skip
            await add(session, actor, new)
            created += 1
        except (Unprocessable, NotFound, ValueError) as error:
            await session.rollback()
            reason = str(error)
            if "already a partner account" in reason:
                already += 1
            else:
                refused.append(ImportRowRefused(row=int(row["#"]), name=name, reason=reason))
    return PartnerImportResult(created=created, already=already, refused=refused)


async def export_csv(session: AsyncSession, filters: reads.Filters, sort: str) -> str:
    """The filtered list in list order, a row per partner account."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(EXPORT_HEADER)
    offset = 0
    while offset < MAX_ROWS:
        page = await reads.page(session, filters, sort, 200, offset)
        for a in page.items:
            writer.writerow([cell(v) for v in (
                a.id, a.name, a.domain, a.ae.name if a.ae else "", a.sdr.name if a.sdr else "", MULTI.join(a.partner_types), a.tier, a.motion, MULTI.join(a.platforms),
                a.source, a.status, a.partner_deals, a.last_touch_at, a.assigned_at,
            )])  # fmt: skip
        offset += 200
        if offset >= page.total:
            break
    return out.getvalue()
