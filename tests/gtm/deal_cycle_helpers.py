"""Fake Google for the deal cycle's tests: nothing here reaches Drive, Sheets or Calendar."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from gtm.integrations.google_workspace import Cell, CellNote, DriveFile, GoogleError, Sheet, Tab


def row(*values: Any) -> list[Cell]:
    """A sheet row. A tuple is (text, link), and a value starting = is a formula."""
    cells = []
    for value in values:
        if isinstance(value, tuple):
            cells.append(Cell(text=value[0], link=value[1]))
        elif isinstance(value, str) and value.startswith("="):
            cells.append(Cell(text="56.0", formula=True))
        else:
            cells.append(Cell(text=str(value) if value is not None else ""))
    return cells


class FakeWorkspace:
    def __init__(self) -> None:
        self.sheets: dict[str, Sheet] = {}
        self.modified: dict[str, str] = {}
        self.broken: set[str] = set()
        self.docs: dict[str, dict[str, Any]] = {}
        self.exports: dict[str, str] = {}
        self.folders: list[str] = []
        self.shared: dict[str, list[str]] = {}
        self.copies: list[dict[str, Any]] = []
        self.written: dict[str, dict[str, Any]] = {}
        self.notes: dict[str, list[CellNote]] = {}
        self.busy: dict[str, list[tuple[datetime, datetime]]] = {}
        self.events: list[dict[str, Any]] = []
        self.reads = 0
        self.fail: str | None = None
        self.replaced: dict[str, str] = {}
        self.blobs: dict[str, Any] = {}
        self.fetched: list[str] = []
        self.uploaded: list[dict[str, Any]] = []
        self.shares: dict[str, list[str]] = {}
        self.no_google: set[str] = set()

    def _maybe_fail(self, name: str) -> None:
        if self.fail == name:
            raise GoogleError(f"{name} failed", status=500)

    async def modified_time(self, user_id, file_id):
        self._maybe_fail("modified_time")
        return self.modified.get(file_id, "2026-11-01T00:00:00Z")

    async def read_sheet(self, user_id, file_id):
        self._maybe_fail("read_sheet")
        self.reads += 1
        return self.sheets[file_id]

    async def link_opens(self, user_id, url):
        return url not in self.broken

    async def fetch_for_attach(self, user_id, file_id, max_bytes):
        self.fetched.append(file_id)
        blob = self.blobs.get(file_id)
        return blob if blob is not None and len(blob.data) <= max_bytes else None

    async def copies_folder(self, user_id):
        return "copies-folder"

    async def upload_copy(self, user_id, name, mime, data, parent_id):
        new = f"up-{len(self.uploaded)}"
        self.uploaded.append({"id": new, "name": name, "size": len(data), "parent": parent_id})
        return new, f"https://drive.google.com/file/d/{new}/view"

    async def trash_copy(self, user_id, file_id):
        self.trashed = [*getattr(self, "trashed", []), file_id]

    async def share_view_only(self, user_id, file_id, emails):
        self.shares[file_id] = [email for email in emails if email not in self.no_google]
        return [email for email in emails if email in self.no_google]

    async def create_folder(self, user_id, name, parent_id):
        self.folders.append(name)
        return DriveFile(id=f"folder-{uuid.uuid4().hex[:6]}", url="https://drive.google.com/folder")

    async def share_with_editors(self, user_id, file_id, emails):
        self._maybe_fail("share_with_editors")
        self.shared.setdefault(file_id, []).extend(emails)

    async def copy_file(self, user_id, file_id, name, parent_id):
        self._maybe_fail("copy_file")
        new = f"copy-{uuid.uuid4().hex[:6]}"
        self.sheets[new] = self.sheets[file_id]
        self.copies.append({"from": file_id, "name": name, "parent": parent_id, "id": new})
        self.modified[new] = "2026-11-02T00:00:00Z"
        return DriveFile(id=new, url=f"https://docs.google.com/spreadsheets/d/{new}/edit", modified_time="2026-11-02T00:00:00Z")

    async def upload_doc(self, user_id, title, html, parent_id):
        self._maybe_fail("upload_doc")
        new = f"doc-{uuid.uuid4().hex[:6]}"
        self.docs[new] = {"title": title, "html": html, "parent": parent_id}
        self.modified[new] = "2026-11-02T00:00:00Z"
        return DriveFile(id=new, url=f"https://docs.google.com/document/d/{new}/edit", modified_time="2026-11-02T00:00:00Z")

    async def replace_doc(self, user_id, file_id, html):
        self.replaced[file_id] = html

    async def export_text(self, user_id, file_id):
        return self.exports.get(file_id, "")

    async def write_cells(self, user_id, file_id, values):
        self.written.setdefault(file_id, {}).update(values)

    async def add_notes(self, user_id, file_id, notes):
        self.notes.setdefault(file_id, []).extend(notes)

    async def free_busy(self, user_id, emails, start, end):
        self._maybe_fail("free_busy")
        return {email: self.busy.get(email, []) for email in emails}

    async def save_event(self, user_id, event_id, body):
        self.events.append({"user": user_id, "event_id": event_id, **body})
        return {"id": event_id or "new-event"}


class FakeTokens:
    async def access_token(self, user_id) -> str:
        return f"token-{user_id}"


def library_sheet() -> Sheet:
    """Like the real one: a section row, the Collateral link, and columns found by header."""
    headers = ["Collateral (click to open)", "When / how to use", "Package", "Status", "Notes", "Link (for agents)", "Audience (client / internal)"]
    return Sheet(title="Beacon Sales Library", tabs=[
        Tab(title="IAS Enterprise (M1)", rows=[
            row(*headers),
            row("5. Pre & post-meeting collateral"),
            row("Beacon explainer video", "Before the first meeting", "All", "Live", "", ("https://www.youtube.com/watch?v=abc", None), "client"),
            row("Corporate deck", "After a demo", "All", "Current – needs update", "", "https://docs.google.com/presentation/d/deck1/edit", "client"),
            row("Battlecard", "Prep only", "All", "Live", "", "https://docs.google.com/document/d/battle1/edit", "internal"),
            row("Draft one-pager", "Later", "P2", "Draft", "", "https://docs.google.com/document/d/draft1/edit", "client"),
            row("Gap row", "Nothing yet", "P4", "GAP", "", "", "client"),
            row(("Client Impact, Efficiency & Videos", "https://docs.google.com/spreadsheets/d/proofsheet/edit"), "Proof", "All", "Live", "", "https://docs.google.com/spreadsheets/d/proofsheet/edit", "internal"),
            row(("ROI Analysis Template (tokens & implementations)", "https://docs.google.com/spreadsheets/d/roitemplate/edit"), "ROI", "All", "Live", "", "https://docs.google.com/spreadsheets/d/roitemplate/edit", "internal"),
        ]),
        Tab(title="IAS MM & SMB (M2)", rows=[row(*headers), row("MM deck", "After a demo", "All", "Live", "", "https://docs.google.com/presentation/d/mm1/edit", "client")]),
        Tab(title="Support (M4)", rows=[row(*headers), row("Corporate deck", "After a demo", "All", "Live", "", "https://docs.google.com/presentation/d/deck1/edit", "client")]),
        Tab(title="Archive", rows=[row(*headers), row("Old deck", "Never", "All", "Live", "", "https://docs.google.com/presentation/d/old/edit", "client")]),
    ])  # fmt: skip


def proof_sheet() -> Sheet:
    return Sheet(title="Client Impact", tabs=[Tab(title="Impact by Industry", rows=[
        row("Industry", "Client", "Use Case", "Metric", "Video", "Quick Reference (IMP)", "Impact Statements "),
        row("  ▸  HRMS"),
        row("HRMS", "Darwinbox", "Implementation - Config", "⏱ Time", ("Darwinbox - Config", "https://www.youtube.com/watch?v=darwin"), "92% faster config", "12 – 15 leave policies in minutes"),
        row("", "", "", "💰 Cost", "", "", "60% lower onboarding costs"),
    ])])  # fmt: skip


def roi_sheet() -> Sheet:
    return Sheet(title="Beacon_ROI_Model", tabs=[
        Tab(title="Executive Summary", rows=[row("Company  |  Beacon ROI Model  —  Executive Summary")]),
        Tab(title="1. Inputs & Assumptions", rows=[
            row("Company  |  Beacon ROI Model  —  Inputs & Assumptions"),
            [],
            row("A  ·  CLIENT DATA  (Source: Survey)"),
            row("Parameter", "Survey Response", "Model Value", "Unit", "Notes"),
            row("Full-module implementations / year", "", "50", "implementations/yr", "Full-module only"),
            row("Implementation team size", "", "110", "FTEs", "Headcount"),
            row("FTEs per implementation", "", "1", "FTEs/impl", "Assigned"),
            row("Fully-loaded annual FTE cost", "", "$125,000", "USD/FTE/yr", "Salary"),
            [],
            row("B  ·  IMPLEMENTATION PHASE TIMELINES"),
            row("Phase", "Typical Weeks (Model)", "", "", "Notes"),
            row("Inception / Discovery", "5.0", "", "weeks"),
            row("TOTAL TIMELINE WEEKS", "=SUM(B14:B19)", "", "weeks"),
            [],
            row("C  ·  BEACON EFFICIENCY IMPROVEMENTS"),
            row("Phase", "Time Reduction", "Scope"),
            row("Inception / Discovery", "18%", "In scope"),
        ]),
    ])  # fmt: skip


MASTER_ID = "1JVLOOLbXgK36Wbmj1qtQ-fqly0skjOzbid3d2V9iVR8"


def full_google() -> FakeWorkspace:
    google = FakeWorkspace()
    google.sheets[MASTER_ID] = library_sheet()
    google.sheets["proofsheet"] = proof_sheet()
    google.sheets["roitemplate"] = roi_sheet()
    return google
