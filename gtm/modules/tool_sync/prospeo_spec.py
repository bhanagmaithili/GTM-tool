"""Prospeo (work email and mobile finder): a place for the account's API key, so the CRM can ask Prospeo for the email or phone that MoltSets, Apollo and Crustdata could not find.

Test connection makes the one FREE account call only (GET /account-information) and says, in plain words, which plan the key is on and how many credits are left. Nothing is looked up and
no credit is spent by testing. Switched on or off here, it reads and writes no metric value: the daily run has nothing to fetch. Looking people up is the enrichment chain's job
(off until an admin turns it on, with its own daily cap and a switch for phones).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from gtm.integrations.prospeo import ProspeoClient, ProspeoError
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec


def _client(values: dict[str, str]) -> ProspeoClient:
    return ProspeoClient(values["api_key"])


def _account_text(body: Any) -> str:
    account = body.get("response") if isinstance(body, dict) else None
    left = account.get("remaining_credits") if isinstance(account, dict) else None
    if not isinstance(left, int) or isinstance(left, bool):
        return "Prospeo didn't say how many credits are left."
    plan = str(account.get("current_plan") or "").strip().title()
    days = account.get("next_quota_renewal_days")
    renews = f", renewing in {days} days" if isinstance(days, int) and not isinstance(days, bool) else ""
    return f"{left:,} credits left{f' on the {plan} plan' if plan else ''}{renews}"


async def _test(client: ProspeoClient) -> str:
    try:
        reply = await client.account()
    except ProspeoError as error:
        raise error from None  # already plain words, never the key or the body
    return f"working: {_account_text(reply.data)}. An email costs 1 credit and a mobile 10; a person looked up again within 90 days is free."


async def _fetch(client: ProspeoClient, day: date) -> list[Site]:
    return []  # nothing to read on a schedule


SPEC = ToolSpec(
    tool="prospeo",
    label="Prospeo (email and phone finder)",
    about="The API key for Prospeo, the fourth place the CRM asks for a missing email or phone, after MoltSets, Apollo and Crustdata. Test connection is free: it shows the plan and the credits left. The CRM only asks Prospeo once an admin turns it on in Settings, Provider spend.",
    fields=(Field("api_key", "Prospeo API key", secret=True),),
    cadence="weekly",
    make_client=_client,
    test=_test,
    fetch=_fetch,
    csv_fallback="",
    keys=(),
)
__all__ = ["SPEC"]
