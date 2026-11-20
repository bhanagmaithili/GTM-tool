"""LinkedIn lead forms (B15-3, X1-b): once a day, the leads that came in on the ad account's lead forms become leads in the inbox, with their form name and campaign. Read only toward LinkedIn.

This is the connection side of the lead-form pull (``intake.linkedin_pull``): the keys, Test connection, the dry run and the daily run. The same response is never added twice, whether it came
from this pull or the lead form CSV upload (both key the lead on LinkedIn's response id). No number is written to the metric store; the counts show beside the run. Nothing is sent to anyone.
TWO switches, both off: this tool's own (Settings > Integrations) and "Pull LinkedIn lead form leads" (Lead automation); with the second off a run reads the forms and adds nothing.

UNVERIFIED: written from LinkedIn's documentation as known, never run against LinkedIn; Lead Sync API access for the app is pending. Fakes only so far. The lead form CSV upload stays the fallback.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.brevo import ToolError
from gtm.integrations.linkedin_leads import LinkedInLeads
from gtm.modules.intake import linkedin_pull
from gtm.modules.tool_sync.linkedin_check import check_version as _check_version
from gtm.modules.tool_sync import linkedin_leads_cursor as cursor_mod
from gtm.modules.tool_sync.linkedin_leads_notes import describe
from gtm.modules.tool_sync.pull_window import IS_DRY
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec


def _client(values: dict[str, str]) -> LinkedInLeads:
    return LinkedInLeads(values["client_id"], values["client_secret"], values["refresh_token"], values["ad_account_id"], version=values.get("api_version"))


async def _test(client: Any) -> str:
    forms = await client.forms()
    return f"working: {len(forms)} lead form{'' if len(forms) == 1 else 's'} found"


async def _fetch(client: Any, day: date) -> list[Site]:
    return []  # no site number: the leads are the result


async def _pull(session: AsyncSession, client: Any, day: date) -> dict[str, Any]:
    """A real run reads from the cursor (never before it); a dry run looks the number of days back it was asked and says what a real run would do. A form that fails is counted; when every form fails the run fails with the reason.
    A dry run with the switch off still counts what LinkedIn holds (read only), so a first look is meaningful."""
    dry, cursor, started = IS_DRY.get(), await cursor_mod.read(session), datetime.now(UTC)
    if not dry and cursor is None:
        await cursor_mod.write(session, started)
        return {"forms": 0, "responses": 0, "leads_new": 0, "pull_switch_off": 0, "notes": [f"First run: the start point is now set to {started:%d %b %Y %H:%M} UTC. Nothing older is ever imported; leads are added from this moment on (earlier ones came in from the sheets)."]}
    since = datetime(day.year, day.month, day.day, tzinfo=UTC) if dry else cursor - cursor_mod.OVERLAP
    result = await linkedin_pull.pull(session, client, since, isolate=True, count_if_off=dry)
    notes = describe(result, since, cursor)
    if not result.on and not result.counted_only:
        return {"pull_switch_off": 1, "notes": notes}
    failed = [form for form in result.forms if form.error]
    if failed and len(failed) == len(result.forms):
        raise ToolError(f"The lead forms could not be read: {failed[0].error}")
    if not dry and result.on:
        await cursor_mod.write(session, started)  # only after a read that worked; the next run starts an hour before this moment
    return {
        "forms": len(result.forms),
        "forms_failed": len(failed),
        "responses": sum(form.responses for form in result.forms),
        "leads_new": result.added,
        "leads_existing": sum(form.duplicates for form in result.forms),
        "leads_bad": sum(form.bad for form in result.forms),
        "pull_switch_off": 0 if result.on else 1,
        "notes": notes,
    }


SPEC = ToolSpec(
    tool="linkedin_leads",
    label="LinkedIn (lead forms)",
    about="Every day reads the new responses on the LinkedIn ad account's lead forms (read only) and adds each as a lead in the inbox with its form name and campaign, qualified and followed up like any other lead. The same response is never added twice, including one already uploaded from the lead form CSV. Nothing is sent. Needs Lead Sync API access for the app and a refresh token with r_marketing_leadgen_automation. Also turn on 'Pull LinkedIn lead form leads' in Lead automation, or a run adds nothing.",
    fields=(
        Field("client_id", "LinkedIn app client id"),
        Field("client_secret", "LinkedIn app client secret", secret=True),
        Field("refresh_token", "LinkedIn refresh token", secret=True),
        Field("ad_account_id", "Ad account id (for example 515605957)"),
        Field("api_version", "LinkedIn API version (optional; YYYYMM, leave empty for the CRM default; type a newer one if LinkedIn retires it)", optional=True),
    ),
    cadence="daily",
    check=_check_version,
    make_client=_client,
    test=_test,
    fetch=_fetch,
    pull=_pull,
    dry_days=(1, 7, 30),
    catch_up=False,  # one run reads everything since the cursor, so a missed day is covered by the next run
    csv_fallback="Upload the lead form CSV from LinkedIn Campaign Manager on the Lead inbox (LinkedIn lead form upload).",
    keys=(),
)
