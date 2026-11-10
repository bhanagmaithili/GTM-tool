"""The migration template: its tabs, columns and which are required (spec 46.17). One table drives the reader, the dry run and the downloadable file."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

MULTI = ";"
ROLES = ("sourced", "co_sell", "influenced")
ACTIVITY_TYPES = ("note", "email", "call", "meeting", "linkedin")


@dataclass(frozen=True)
class Column:
    key: str
    label: str
    required: bool = False
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Tab:
    name: str
    columns: tuple[Column, ...]


def _c(key: str, label: str, required: bool = False, *aliases: str) -> Column:
    return Column(key, label, required, aliases)


TABS: tuple[Tab, ...] = (
    Tab("Partners", (
        _c("domain", "Partner domain", True, "domain", "website", "website domain"), _c("name", "Partner name", True, "name", "company"), _c("owner", "Owner (AE)", True, "owner", "ae", "account owner"),
        _c("sdr", "SDR", False, "sdr"), _c("partner_types", "Partner types", False, "type", "types", "partner type", "partner type several"), _c("platforms", "Platforms", False, "platform", "platforms practices several"),
        _c("tier", "Tier"), _c("motion", "Motion"), _c("source", "Source"), _c("notes", "Notes"),
    )),
    Tab("Contacts", (
        _c("domain", "Partner domain", True, "domain", "partner"), _c("first_name", "First name", True), _c("last_name", "Last name"), _c("title", "Title"),
        _c("email", "Email"), _c("linkedin_url", "LinkedIn URL", False, "linkedin"), _c("phone", "Phone"),
    )),
    Tab("Deals", (
        _c("domain", "Partner domain", True, "domain", "partner"), _c("deal_name", "Deal name", True, "name", "deal"), _c("stage", "Stage", True), _c("owner", "Owner (AE)", True, "owner", "ae"),
        _c("sdr", "SDR"), _c("value", "Value", False, "amount", "value usd"), _c("currency", "Currency"), _c("close_date", "Close date", False, "date of meeting", "expected close date"),
        _c("next_step", "Next step"), _c("next_step_due", "Next step due", False, "next step date"), _c("stage_note", "Stage note", False, "note", "stage note why it is at this stage"), _c("partner_types", "Partner types", False, "partner type several"), _c("platforms", "Platforms", False, "platform"),
    )),
    Tab("Activities", (
        _c("domain", "Partner domain", False, "domain", "partner"), _c("deal_name", "Deal name", False, "deal", "deal name or partner domain"), _c("date", "Date", True), _c("type", "Type", True),
        _c("summary", "Summary", True, "note", "what happened"), _c("commitment", "Commitment", False, "commitment or follow up"), _c("commitment_due", "Commitment due", False, "follow up date"),
    )),
    Tab("Partner-sourced sales deals", (
        _c("sales_deal", "Sales deal (name)", False, "deal", "deal name", "client company or sales deal name"), _c("sales_domain", "Sales account domain", False, "account domain", "client domain"),
        _c("partner_domain", "Partner domain", True, "partner", "domain"), _c("role", "Partner role", True, "role"),
    )),
)
BY_NAME = {tab.name: tab for tab in TABS}
EXAMPLE = "EXAMPLE"


def norm(header: object) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(header or "").lower()).strip()


def column_for(tab: Tab, header: object) -> Column | None:
    """The column a header means: its label, key or an alias, ignoring case, punctuation and a trailing *."""
    wanted = norm(header)
    return next((c for c in tab.columns if wanted in {norm(c.label), norm(c.key), *(norm(a) for a in c.aliases)}), None)


def template_file() -> bytes:
    """A blank workbook with the tabs and headers (required ones in red), an EXAMPLE row on each, and the how-to and options tabs."""
    book = Workbook()
    guide = book.active
    guide.title = "How to fill"
    for line in ("Partnerships: initial migration template", "Fill the tabs, then upload the file in Settings > Migration > Partnerships. The first step is a dry run: nothing is created until it is clean and an admin confirms.",
                 "Required columns are red. Rows that start with EXAMPLE are skipped. Separate several values in one cell with semicolons.",
                 "Rows link by partner domain and by exact deal name. The owner and the partner's owner must be the same person, and an SDR can't be the owner. The owner and the SDR may be the same person."):
        guide.append([line])
    for tab in TABS:
        sheet = book.create_sheet(tab.name)
        sheet.append([c.label for c in tab.columns])
        for cell, column in zip(sheet[1], tab.columns, strict=True):
            cell.font = Font(bold=True, color="C00000" if column.required else "000000")
            cell.fill = PatternFill("solid", fgColor="F3F4F6")
        sheet.append([f"{EXAMPLE} {c.label}" if i == 0 else "" for i, c in enumerate(tab.columns)])
    options = book.create_sheet("Options")
    options.append(["Partner roles", "Activity types"])
    for role, kind in zip(ROLES + ("",) * 2, ACTIVITY_TYPES, strict=False):
        options.append([role, kind])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
