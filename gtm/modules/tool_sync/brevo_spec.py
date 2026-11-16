"""Brevo (B18-3): a daily 30-day snapshot of sent campaigns (sent, delivered, opens, clicks, unsubscribes) and the subscriber count, into the metric store."""

from __future__ import annotations

from datetime import date
from typing import Any

from gtm.integrations.brevo import Brevo, ToolError, window_start
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec

KEYS = (
    "brevo_30d_sent",
    "brevo_30d_delivered",
    "brevo_30d_opens",
    "brevo_30d_clicks",
    "brevo_30d_unsubscribes",
    "brevo_30d_open_rate",
    "brevo_30d_click_rate",
    "brevo_subscribers",
)


def _client(values: dict[str, str]) -> Brevo:
    return Brevo(values["api_key"])


async def _test(client: Brevo) -> str:
    account = await client.account()
    return f"working: {account.get('companyName') or account.get('email') or 'account found'}"


async def _fetch(client: Brevo, day: date) -> list[Site]:
    campaigns = await client.sent_campaigns(window_start(day))
    stats: list[dict[str, Any]] = [
        (c.get("statistics") or {}).get("globalStats") or {} for c in campaigns if _before(c, day)
    ]
    total = {
        k: sum(float(s.get(k) or 0) for s in stats)
        for k in ("sent", "delivered", "uniqueViews", "uniqueClicks", "unsubscriptions")
    }
    delivered = total["delivered"] or 0.0
    rows = [
        Site("brevo_30d_sent", total["sent"], "count"),
        Site("brevo_30d_delivered", total["delivered"], "count"),
        Site("brevo_30d_opens", total["uniqueViews"], "count"),
        Site("brevo_30d_clicks", total["uniqueClicks"], "count"),
        Site("brevo_30d_unsubscribes", total["unsubscriptions"], "count"),
        Site("brevo_30d_open_rate", total["uniqueViews"] / delivered * 100 if delivered else 0.0, "percent"),
        Site("brevo_30d_click_rate", total["uniqueClicks"] / delivered * 100 if delivered else 0.0, "percent"),
    ]
    return [*rows, Site("brevo_subscribers", float(await client.subscribers()), "count")]


def _before(campaign: dict[str, Any], day: date) -> bool:
    from gtm.integrations.brevo import _day

    sent = _day(campaign.get("sentDate"))
    return sent is not None and sent <= day


SPEC = ToolSpec(
    tool="brevo",
    label="Brevo (email)",
    about="Reads sent-campaign statistics and list sizes (read only) once a day into the numbers behind the Newsletter tiles. Nothing is created or sent in Brevo.",
    fields=(Field("api_key", "Brevo API key (v3)", secret=True),),
    cadence="daily",
    catch_up=False,  # a 30-day snapshot as of the day it is read
    make_client=_client,
    test=_test,
    fetch=_fetch,
    csv_fallback="Type the numbers in Control panel > Edit tiles and numbers, or import a CSV there.",
    keys=KEYS,
)
__all__ = ["SPEC", "ToolError"]
