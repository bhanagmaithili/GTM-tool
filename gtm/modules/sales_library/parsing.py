"""Reading the Sales Library's sheets: columns are found by their headers, as Annie moves them around (spec 33.14)."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from gtm.integrations.google_workspace import Cell, Sheet, Tab

_MOTION = re.compile(r"\((M\d)\)")
_SECTION = re.compile(r"^\d+\.\s")
_SECTION_MARK = re.compile(r"^\W*▸")
IMPACT_TAB = "impact by industry"
ROI_TAB = "1. inputs"
PROOF_ITEM = "client impact"
ROI_ITEM = "roi analysis template"
# Rows with one of these are never attached, or sent to an agent (spec 33.14 and 33.15).
LIVE_STATUSES = ("live", "current")


@dataclass(frozen=True)
class ParsedItem:
    motion: str
    tab: str
    row: int
    name: str
    use: str | None
    package: str | None
    status: str | None
    link: str | None
    audience: str | None

    @property
    def key(self) -> tuple[str, str]:
        """What says it's the same row: its link, or its name when it has none. A tab can list the same thing as another."""
        return (self.tab, self.link or f"name:{self.name.strip().lower()}")

    @property
    def row_hash(self) -> str:
        return digest(self.motion, self.name, self.use, self.package, self.status, self.link, self.audience)


@dataclass(frozen=True)
class ParsedProof:
    industry: str
    client: str
    use_case: str | None
    metric: str | None
    impact: str | None
    video_name: str | None
    video_link: str | None

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.industry.lower(), self.client.lower(), (self.use_case or "").lower(), (self.metric or "").lower())

    @property
    def row_hash(self) -> str:
        return digest(self.industry, self.client, self.use_case, self.metric, self.impact, self.video_name, self.video_link)


@dataclass(frozen=True)
class ParsedInput:
    label: str
    tab: str
    cell: str
    unit: str | None


def digest(*values: object) -> str:
    return hashlib.sha256(json.dumps(values, default=str).encode()).hexdigest()


def motion_of_tab(title: str) -> str | None:
    """M1 to M5 by what the tab says, then any tab starting IAS or Support, and Partnerships' tab (46.10) as M3. Everything
    else, like Archive, isn't read."""
    found = _MOTION.search(title)
    if found:
        return found.group(1)
    lowered = title.strip().lower()
    if lowered.startswith("partner"):
        return "M3"
    if lowered.startswith("support"):
        return "M4"
    if lowered.startswith("ias"):
        return "M2" if "mm" in lowered or "smb" in lowered else "M1"
    return None


def _column(headers: list[Cell], *starts: str) -> int | None:
    for index, cell in enumerate(headers):
        text = cell.text.strip().lower()
        if any(text.startswith(start) for start in starts):
            return index
    return None


def _cell(row: list[Cell], index: int | None) -> Cell:
    return row[index] if index is not None and index < len(row) else Cell()


def parse_items(sheet: Sheet) -> tuple[list[ParsedItem], list[str]]:
    """Every row, and any tab whose headers couldn't be read: that's worth saying rather than quietly emptying a motion."""
    items: list[ParsedItem] = []
    problems: list[str] = []
    for tab in sheet.tabs:
        motion = motion_of_tab(tab.title)
        if motion is None:
            continue
        start = next((index for index, row in enumerate(tab.rows) if _column(row, "collateral") is not None), None)
        if start is None:
            problems.append(f"{tab.title} has no Collateral column.")
            continue
        headers = tab.rows[start]
        name_at, use_at, package_at, status_at = _column(headers, "collateral"), _column(headers, "when"), _column(headers, "package"), _column(headers, "status")
        link_at, audience_at = _column(headers, "link"), _column(headers, "audience")
        for index, row in enumerate(tab.rows[start + 1:], start=start + 2):
            collateral = _cell(row, name_at)
            name = collateral.text.strip()
            if not name:
                continue
            others = [_cell(row, at).text for at in (use_at, package_at, status_at, link_at, audience_at)]
            if _SECTION.match(name) and not any(others) and not collateral.link:
                continue
            link_cell = _cell(row, link_at)
            link = (link_cell.link or link_cell.text or "").strip() or collateral.link
            items.append(ParsedItem(
                motion=motion, tab=tab.title, row=index, name=name, use=_cell(row, use_at).text or None, package=_cell(row, package_at).text or None,
                status=_cell(row, status_at).text or None, link=link if link and link.startswith("http") else None, audience=_cell(row, audience_at).text or None,
            ))  # fmt: skip
    return items, problems


def parse_proof(sheet: Sheet) -> list[ParsedProof]:
    """The "Impact by Industry" tab. Rows under a client leave Industry and Client blank, so those carry down."""
    tab = next((item for item in sheet.tabs if item.title.strip().lower().startswith(IMPACT_TAB)), None)
    if tab is None or not tab.rows:
        return []
    start = next((index for index, row in enumerate(tab.rows) if _column(row, "industry") is not None), None)
    if start is None:
        return []
    headers = tab.rows[start]
    industry_at, client_at, use_at, metric_at = _column(headers, "industry"), _column(headers, "client"), _column(headers, "use case"), _column(headers, "metric")
    video_at, impact_at, quick_at = _column(headers, "video"), _column(headers, "impact"), _column(headers, "quick")
    found: list[ParsedProof] = []
    industry = client = use_case = ""
    video = Cell()
    for row in tab.rows[start + 1:]:
        first = _cell(row, 0).text
        if _SECTION_MARK.match(first):
            industry = client = use_case = ""
            video = Cell()
            continue
        if _cell(row, industry_at).text:
            industry = _cell(row, industry_at).text
        if _cell(row, client_at).text:
            client = _cell(row, client_at).text
            use_case, video = "", Cell()
        if _cell(row, use_at).text:
            use_case = _cell(row, use_at).text
        if _cell(row, video_at).text or _cell(row, video_at).link:
            video = _cell(row, video_at)
        metric = _cell(row, metric_at).text
        impact = _cell(row, impact_at).text or _cell(row, quick_at).text
        if not (industry and client and (metric or impact)):
            continue
        found.append(ParsedProof(industry=industry, client=client, use_case=use_case or None, metric=metric or None, impact=impact or None, video_name=video.text or None, video_link=video.link))
    return found


def _column_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _is_number(text: str) -> bool:
    return bool(re.fullmatch(r"[$£€]?\s*-?[\d,]+(\.\d+)?\s*%?", text.strip()))


def _inputs_of(tab: Tab) -> list[ParsedInput]:
    found: list[ParsedInput] = []
    seen: dict[str, str] = {}
    section = ""
    for number, row in enumerate(tab.rows, start=1):
        label = row[0].text.strip() if row else ""
        if not label:
            continue
        heading = re.match(r"^([A-Z])\s*·", label)
        if heading:
            section = heading.group(1)
            continue
        # The first number to its right that isn't a formula. Blank survey columns are skipped, and formulas are never touched.
        for column, cell in enumerate(row[1:], start=1):
            if cell.formula:
                break
            if _is_number(cell.text):
                name = label if label not in seen else f"{label} ({section})"
                seen[label] = section
                unit = next((other.text for other in row[column + 1:] if other.text and not _is_number(other.text)), None)
                found.append(ParsedInput(label=name, tab=tab.title, cell=f"{_column_letter(column)}{number}", unit=unit))
                break
    return found


def parse_roi_inputs(sheet: Sheet) -> list[ParsedInput]:
    """Label to cell, for the ROI template's inputs tab: 'Implementation team size' is '1. Inputs & Assumptions'!C6."""
    tab = next((item for item in sheet.tabs if item.title.strip().lower().startswith(ROI_TAB)), None)
    return _inputs_of(tab) if tab is not None else []


def title_cells(sheet: Sheet, company_word: str = "Company") -> dict[str, str]:
    """The cells that say "Company" as a stand-in, to replace with the prospect's name. Never a formula."""
    cells: dict[str, str] = {}
    for tab in sheet.tabs:
        for number, row in enumerate(tab.rows[:3], start=1):
            for column, cell in enumerate(row):
                if not cell.formula and cell.text.startswith(company_word):
                    cells[f"'{tab.title}'!{_column_letter(column)}{number}"] = cell.text
    return cells


def is_live(status: str | None) -> bool:
    """Live or Current, including "Current – needs update"."""
    return (status or "").strip().lower().startswith(LIVE_STATUSES)
