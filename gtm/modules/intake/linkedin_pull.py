"""LinkedIn lead-form leads pulled into the lead inbox (B15-3, 17 Nov 2026).

The pull asks a ``LeadFormClient`` for each lead form and its new responses and hands them to the same row reader the CSV upload uses
(``linkedin_csv.ingest``), so a lead has its form name and its campaign, is deduped on the form response id (a response already added by a CSV, or by an
earlier pull, adds nothing), and goes through the usual qualify and follow-up flow. The real client (the connection, its keys, Test connection) is X-1's; it
implements ``LeadFormClient`` and calls ``pull``. ``FakeClient`` is the shape, for tests. Off by default: ``lead_automation.linkedin_pull_on``.
Nothing is sent. One form failing is reported and never stops the others."""
from __future__ import annotations

from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.brevo import ToolError
from gtm.modules.intake import automation, linkedin_csv

LEAD_ID = "Lead ID"
CREATED = "Created time"


class FormInfo(BaseModel):
    id: str
    name: str
    campaign: str | None = None


class FormResponse(BaseModel):
    id: str = Field(description="LinkedIn's id for the form response: the dedupe key.")
    submitted_at: str | None = None
    answers: dict[str, str] = Field(default_factory=dict, description="Question label to answer; 'Email', 'First name' and the like are read as lead fields.")
    test: bool = Field(default=False, description="LinkedIn marks it a test lead (made from Campaign Manager to try a form): never added as a lead.")


class LeadFormClient(Protocol):
    async def forms(self) -> list[FormInfo]: ...
    async def responses(self, form_id: str, since: datetime | None) -> list[FormResponse]: ...


class FakeClient:
    """A client with its forms and responses given, for tests and as the shape for the real one."""

    def __init__(self, forms: list[FormInfo], responses: dict[str, list[FormResponse]], broken: set[str] | None = None) -> None:
        self._forms, self._responses, self._broken = forms, responses, broken or set()

    async def forms(self) -> list[FormInfo]:
        return self._forms

    async def responses(self, form_id: str, since: datetime | None) -> list[FormResponse]:
        if form_id in self._broken:
            raise RuntimeError("the form could not be read")
        return self._responses.get(form_id, [])


class FormOutcome(BaseModel):
    form: str
    campaign: str | None
    responses: int = 0
    added: int = 0
    duplicates: int = 0
    bad: int = 0
    tests: int = 0
    reasons: dict[str, int] = Field(default_factory=dict, description="Why responses were refused, with how many each.")
    error: str | None = None


class PullResult(BaseModel):
    on: bool
    counted_only: bool = False  # the switch is off and this is a dry run: the responses were checked, nothing would be added until it is on
    since: datetime | None = None
    truncated: bool = False  # LinkedIn holds more responses than one run reads
    forms: list[FormOutcome] = Field(default_factory=list)

    @property
    def added(self) -> int:
        return sum(one.added for one in self.forms)


def _rows(responses: list[FormResponse]) -> tuple[list[str], list[dict[str, str]]]:
    """The responses as the CSV reader sees them: a Lead ID column, a Created time column, then the form's own questions."""
    headers = [LEAD_ID, CREATED]
    rows: list[dict[str, str]] = []
    for one in responses:
        row = {LEAD_ID: one.id, CREATED: one.submitted_at or "", **{key: value for key, value in one.answers.items() if key not in (LEAD_ID, CREATED)}}
        rows.append({key: str(value).strip() for key, value in row.items() if str(value).strip()})
        headers.extend(key for key in row if key not in headers)
    return headers, rows


async def _ingest(session: AsyncSession, headers: list[str], rows: list[dict[str, str]], form: FormInfo, isolate: bool, dry: bool = False) -> linkedin_csv.LinkedinCsvResult:
    if dry:  # the switch is off and this is a dry run: the same checks, nothing written
        return await linkedin_csv.ingest(session, None, headers, rows, form.name, campaign=form.campaign, dry_run=True)
    if not isolate:
        return await linkedin_csv.ingest(session, None, headers, rows, form.name, campaign=form.campaign)
    async with session.begin_nested():  # inside the tool sync's own savepoint: a failing form undoes only itself, and nothing is committed
        return await linkedin_csv.ingest(session, None, headers, rows, form.name, campaign=form.campaign, commit=False)


async def pull(session: AsyncSession, client: LeadFormClient, since: datetime | None = None, *, isolate: bool = False, count_if_off: bool = False) -> PullResult:
    on = (await automation.load(session)).linkedin_pull_on
    if not on and not count_if_off:
        return PullResult(on=False, since=since)
    result = PullResult(on=on, counted_only=not on, since=since)
    for form in await client.forms():
        outcome = FormOutcome(form=form.name, campaign=form.campaign)
        result.forms.append(outcome)
        try:
            found = await client.responses(form.id, since)
            responses = [r for r in found if not r.test]
            outcome.tests = len(found) - len(responses)
            outcome.responses = len(responses)
            if not responses:
                continue
            headers, rows = _rows(responses)
            done = await _ingest(session, headers, rows, form, isolate, dry=not on)
        except Exception as error:  # noqa: BLE001 - one form never stops the others
            if not isolate:
                await session.rollback()
            outcome.error = str(error)[:200] if isinstance(error, ToolError) else f"{type(error).__name__}: {str(error)[:200]}"
            continue
        outcome.added, outcome.duplicates, outcome.bad = done.added, done.duplicates, done.bad
        for note in done.notes:
            outcome.reasons[note.reason] = outcome.reasons.get(note.reason, 0) + 1
    result.truncated = bool(getattr(client, "truncated", False))
    return result
