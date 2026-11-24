"""Crustdata (B2B company and people data): a place for the account's API key, so the CRM can ask Crustdata for what MoltSets and Apollo could not find.

Test connection makes the two FREE account calls only (credit balance and endpoint access) and says, in plain words, how many credits are left, which of the endpoints the CRM uses this key may call
(with the price per match and the rate limit) and which it may not. Nothing is looked up and no credit is spent by testing.
Switched on or off here, it reads and writes no metric value: the daily run has nothing to fetch. Looking people and companies up is the enrichment chain's job (off until an admin turns it on).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from gtm.integrations.crustdata import CrustdataClient, CrustdataError
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec

# The endpoints the CRM uses, in the words an admin reads, in the order shown.
ENDPOINTS: tuple[tuple[str, str], ...] = (
    ("/company/enrich", "company data"),
    ("/company/identify", "company match"),
    ("/company/search", "company search"),
    ("/person/enrich", "person data"),
    ("/person/identify", "person match"),
    ("/person/search", "people search"),
    ("/person/contact/enrich", "emails and phones"),
)


def _client(values: dict[str, str]) -> CrustdataClient:
    return CrustdataClient(values["api_key"])


def _amount(value: Any) -> str:
    number = float(value)
    return f"{number:,.0f}" if number == int(number) else f"{number:,.2f}".rstrip("0")


def _credits_text(body: Any) -> str:
    account = body.get("account") if isinstance(body, dict) else None
    credits = account.get("credits") if isinstance(account, dict) else None
    if not isinstance(credits, int | float) or isinstance(credits, bool):
        return "Crustdata didn't say how many credits are left."
    text = f"{_amount(credits)} credits left"
    refresh = account.get("recurring_credits_refresh_date") if account.get("recurring_credits") else None
    return f"{text} (the plan adds {_amount(account['recurring_credits'])} on {str(refresh)[:10]})" if refresh else text


def _endpoint_text(entry: dict[str, Any] | None, label: str) -> tuple[bool, str]:
    if not entry or entry.get("status") != "enabled":
        return False, label
    price, rpm = entry.get("base_credits"), entry.get("effective_rate_limit_rpm")
    extras = [f"{_amount(price)} credit{'' if price == 1 else 's'} a match" if isinstance(price, int | float) else "", f"{rpm} calls a minute" if rpm else ""]
    return True, f"{label} ({', '.join(e for e in extras if e)})" if any(extras) else label


def _access_text(body: Any) -> str:
    entries = body.get("endpoints") if isinstance(body, dict) else None
    if not isinstance(entries, list):
        return "Crustdata didn't say which endpoints this key may use."
    by_path = {e.get("path"): e for e in entries if isinstance(e, dict)}
    allowed, denied = [], []
    for path, label in ENDPOINTS:
        ok, text = _endpoint_text(by_path.get(path), label)
        (allowed if ok else denied).append(text)
    parts = [f"This key may use: {'; '.join(allowed)}." if allowed else "This key may use none of the endpoints the CRM needs."]
    if denied:
        parts.append(f"Not allowed on this key: {', '.join(denied)}.")
    return " ".join(parts)


async def _test(client: CrustdataClient) -> str:
    try:
        balance = await client.balance()
        access = await client.account_endpoints()
    except CrustdataError as error:
        raise error from None  # already plain words, never the key or the body
    return f"working: {_credits_text(balance.data)}. {_access_text(access.data)}"


async def _fetch(client: CrustdataClient, day: date) -> list[Site]:
    return []  # nothing to read on a schedule


SPEC = ToolSpec(
    tool="crustdata",
    label="Crustdata (company and people data)",
    about="The API key for Crustdata, the third place the CRM asks for a missing email, phone, LinkedIn page or company detail after MoltSets and Apollo. Test connection is free: it shows the credits left and which endpoints the key may use. Reads no numbers. Off by default.",
    fields=(Field("api_key", "Crustdata API key", secret=True),),
    cadence="weekly",
    make_client=_client,
    test=_test,
    fetch=_fetch,
    csv_fallback="",
    keys=(),
)
__all__ = ["SPEC"]
