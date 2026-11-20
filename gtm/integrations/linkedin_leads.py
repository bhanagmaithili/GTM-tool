"""LinkedIn lead forms (B15-3), read only: the ad account's lead forms and their responses, in the shape the lead-form pull reads (``LeadFormClient``). Only GET requests (plus the refresh-token sign-in).

HONEST STATUS: written from LinkedIn's Lead Sync documentation as known and NEVER run against LinkedIn. Lead Sync API access for the app is still to be approved by LinkedIn, so nothing here has ever
reached LinkedIn; the paths, query shapes and field names (``leadForms``, ``leadFormResponses``, ``formResponse.answers``) are unverified. It signs in like the LinkedIn ads tool and needs the
``r_marketing_leadgen_automation`` scope. Test connection is the first check. The lead form CSV upload stays the fallback.

A response answers by QUESTION ID; the form definition (``leadForms`` ``content.questions``) says which question is the email, the first name and so on, and ``linkedin_form_questions`` joins them so the row reader sees Email,
First name, Company name ... Paging (``start``/``count``) follows LinkedIn's 202611 docs, which state no default or maximum count and show no next link: the read goes on while a page brings anything new, stops at the reported
total, and stops at MAX_RESPONSES per run (``truncated`` says so).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from gtm.integrations.brevo import ToolError
from gtm.integrations.linkedin_ads import BASE, LinkedInAds
from gtm.integrations.linkedin_form_questions import Question, answers_of, questions_of
from gtm.modules.intake.linkedin_pull import FormInfo, FormResponse

REFUSED = (
    "LinkedIn refused the request. Check that the app has Lead Sync API access, that the refresh token has the r_marketing_leadgen_automation scope, "
    "and that its user can see this ad account's lead forms."
)


PAGE = 50  # asked for per page; LinkedIn states no maximum, so the loop trusts what comes back, not this number
MAX_RESPONSES = 2000  # per run (the CSV reader's own limit for one batch)
_FORM_ID = re.compile(r"leadGenForm:(\d+)")


class LinkedInLeads(LinkedInAds):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._definitions: dict[str, dict[str, Question]] = {}
        self._all: list[dict[str, Any]] | None = None
        self.truncated = False  # LinkedIn holds more responses than one run reads

    async def _get(self, url: str) -> dict[str, Any]:
        try:
            return await super()._get(url)
        except ToolError as error:
            if error.access and "Advertising API" in str(error):  # the ads tool's wording: say what the lead forms need instead
                raise ToolError(REFUSED, access=True) from error
            raise

    def _owner(self) -> str:
        return f"(sponsoredAccount:{quote(f'urn:li:sponsoredAccount:{self._account}', safe='')})"

    async def forms(self) -> list[FormInfo]:
        """Every lead form of the ad account (all pages): its id, its name, and its campaign when LinkedIn names one. The questions of each are kept for reading its responses."""
        rows: list[dict[str, Any]] = []
        start = 0
        while True:
            page = (await self._get(f"{BASE}/leadForms?q=owner&owner={self._owner()}&count={PAGE}&start={start}")).get("elements") or []
            fresh = [r for r in page if r.get("id") is not None and str(r["id"]) not in {str(x["id"]) for x in rows}]
            rows += fresh
            start += len(page)
            if not fresh or len(rows) >= 500:
                break
        for row in rows:
            self._definitions[str(row["id"])] = questions_of(row)
        return [FormInfo(id=str(r["id"]), name=str(r.get("name") or r["id"]), campaign=r.get("campaignName") or None) for r in rows]

    async def _questions(self, form_id: str) -> dict[str, Question]:
        if not self._definitions.get(form_id):  # the list did not carry the questions: ask for this one form
            self._definitions[form_id] = questions_of(await self._get(f"{BASE}/leadForms/{quote(form_id, safe='')}"))
        return self._definitions[form_id]

    async def _responses(self) -> list[dict[str, Any]]:
        """Every response of the ad account, all pages, once per client (each form takes its own from this list)."""
        if self._all is not None:
            return self._all
        base = f"{BASE}/leadFormResponses?q=owner&owner={self._owner()}&leadType=(leadType:SPONSORED)&count={PAGE}"
        found: list[dict[str, Any]] = []
        seen: set[str] = set()
        start = 0
        while True:
            body = await self._get(f"{base}&start={start}")
            page = body.get("elements") or []
            fresh = [r for r in page if str(r.get("id") or "") not in seen]
            seen.update(str(r.get("id") or "") for r in fresh)
            found += fresh
            start += len(page)
            total = (body.get("paging") or {}).get("total")
            if not fresh or (isinstance(total, int) and start >= total):
                break
            if len(found) >= MAX_RESPONSES:
                self.truncated = True
                break
        self._all = found
        return found

    @staticmethod
    def _form_of(row: dict[str, Any]) -> str:
        found = _FORM_ID.search(str(row.get("versionedLeadGenFormUrn") or ""))
        return found.group(1) if found else str(row.get("formId") or "")

    async def responses(self, form_id: str, since: datetime | None) -> list[FormResponse]:
        """The form's responses submitted since ``since`` (None: all LinkedIn still keeps): the response id, when it came in, and each question's header (Email, First name ...) with its answer."""
        rows = [r for r in await self._responses() if self._form_of(r) == form_id]
        questions = await self._questions(form_id) if rows else {}
        found: list[FormResponse] = []
        for row in rows:
            moment = datetime.fromtimestamp(int(row["submittedAt"]) / 1000, UTC) if row.get("submittedAt") else None
            if since is not None and moment is not None and moment < since:
                continue
            found.append(FormResponse(id=str(row.get("id") or ""), submitted_at=moment.isoformat() if moment else None, answers=answers_of(row, questions), test=row.get("testLead") is True))
        return [r for r in found if r.id]
