"""LinkedIn lead forms (B15-3), read only: the ad account's lead forms and their responses, in the shape the lead-form pull reads (``LeadFormClient``). Only GET requests (plus the refresh-token sign-in).

HONEST STATUS: written from LinkedIn's Lead Sync documentation as known and NEVER run against LinkedIn. Lead Sync API access for the app is still to be approved by LinkedIn, so nothing here has ever
reached LinkedIn; the paths, query shapes and field names (``leadForms``, ``leadFormResponses``, ``formResponse.answers``) are unverified. It signs in like the LinkedIn ads tool and needs the
``r_marketing_leadgen_automation`` scope. Test connection is the first check. The lead form CSV upload stays the fallback.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from gtm.integrations.brevo import ToolError
from gtm.integrations.linkedin_ads import BASE, LinkedInAds
from gtm.modules.intake.linkedin_pull import FormInfo, FormResponse

REFUSED = (
    "LinkedIn refused the request. Check that the app has Lead Sync API access, that the refresh token has the r_marketing_leadgen_automation scope, "
    "and that its user can see this ad account's lead forms."
)


class LinkedInLeads(LinkedInAds):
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
        """Every lead form of the ad account: its id, its name, and its campaign when LinkedIn names one."""
        rows = (await self._get(f"{BASE}/leadForms?q=owner&owner={self._owner()}")).get("elements") or []
        return [FormInfo(id=str(r["id"]), name=str(r.get("name") or r["id"]), campaign=r.get("campaignName") or None) for r in rows if r.get("id") is not None]

    async def responses(self, form_id: str, since: datetime | None) -> list[FormResponse]:
        """The form's responses submitted since ``since`` (None: all LinkedIn still keeps): the response id, when it came in, and each question's label with its answer."""
        url = f"{BASE}/leadFormResponses?q=owner&owner={self._owner()}&leadType=(leadType:SPONSORED)"
        found: list[FormResponse] = []
        for row in (await self._get(url)).get("elements") or []:
            if form_id not in str(row.get("versionedLeadGenFormUrn") or row.get("formId") or ""):
                continue
            moment = datetime.fromtimestamp(int(row["submittedAt"]) / 1000, UTC) if row.get("submittedAt") else None
            if since is not None and moment is not None and moment < since:
                continue
            answers: dict[str, str] = {}
            for answer in (row.get("formResponse") or {}).get("answers") or []:
                text = ((answer.get("answerDetails") or {}).get("textQuestionAnswer") or {}).get("answer")
                if text:
                    answers[str(answer.get("questionLabel") or answer.get("questionId") or "Answer")] = str(text)
            found.append(FormResponse(id=str(row.get("id") or ""), submitted_at=moment.isoformat() if moment else None, answers=answers, test=row.get("testLead") is True))
        return [r for r in found if r.id]
