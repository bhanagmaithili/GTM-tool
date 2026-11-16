"""The ad platform, as the CRM sees it (B15-4, B15-5, B16-2): make a DRAFT campaign, set a total budget, read a status back. This file holds the interface and an in-memory stand-in.

NOTHING here reaches LinkedIn, Google or Reddit. M2's LinkedIn client (gtm/integrations/linkedin_ads.py on m2-tool-sync) is read only today and LinkedIn's Advertising API access is still to be approved; when a
write client exists it implements ``AdsClient`` and is registered in ``CLIENTS`` for its platform. Until then no platform has a client and each step fails in plain words; a test registers the stand-in on purpose.
"""
from __future__ import annotations

import itertools
from decimal import Decimal
from typing import Any, Protocol

DRAFT, PAUSED, ACTIVE = "draft", "paused", "active"


class AdsError(Exception):
    """The platform refused or could not be reached; the message is plain words for the person."""


class AdsClient(Protocol):
    async def create_draft_campaign(self, account_id: str, name: str, total_budget: Decimal, currency: str, ads: list[dict[str, Any]]) -> dict[str, Any]:
        """Makes the campaign and its ads as a DRAFT (never live); returns ``{"id": ..., "status": "draft"}``."""

    async def set_total_budget(self, account_id: str, external_id: str, amount: Decimal, currency: str) -> dict[str, Any]:
        """Writes the campaign's total budget; returns ``{"id": ..., "total_budget": ...}``."""

    async def campaign_status(self, account_id: str, external_id: str) -> str:
        """``draft``, ``paused`` or ``active``."""


class FakeAdsClient:
    """Keeps campaigns in memory. A person making a draft live is not something it can do, as on the real platform, so a draft stays a draft unless a test sets ``statuses``.

    ``stand_in`` says what it makes is NOT on any platform: Create as draft records a stand-in draft and never a campaign the platform has. Only a test sets it False to try the full flow.
    """

    stand_in = True

    def __init__(self) -> None:
        self.campaigns: dict[str, dict[str, Any]] = {}
        self.statuses: dict[str, str] = {}
        self.calls: list[tuple[str, tuple]] = []
        self._ids = itertools.count(1)

    async def create_draft_campaign(self, account_id: str, name: str, total_budget: Decimal, currency: str, ads: list[dict[str, Any]]) -> dict[str, Any]:
        self.calls.append(("create_draft_campaign", (account_id, name, total_budget, currency, len(ads))))
        external = f"fake-{next(self._ids)}"
        self.campaigns[external] = {"account": account_id, "name": name, "total_budget": total_budget, "currency": currency, "ads": ads}
        return {"id": external, "status": DRAFT}

    async def set_total_budget(self, account_id: str, external_id: str, amount: Decimal, currency: str) -> dict[str, Any]:
        self.calls.append(("set_total_budget", (account_id, external_id, amount, currency)))
        if external_id not in self.campaigns:
            raise AdsError("The platform has no campaign with that id.")
        self.campaigns[external_id]["total_budget"] = amount
        return {"id": external_id, "total_budget": str(amount)}

    async def campaign_status(self, account_id: str, external_id: str) -> str:
        self.calls.append(("campaign_status", (account_id, external_id)))
        if external_id not in self.campaigns:
            raise AdsError("The platform has no campaign with that id.")
        return self.statuses.get(external_id, DRAFT)


FAKE = FakeAdsClient()
CLIENTS: dict[str, AdsClient] = {}


def client_for(platform: str) -> AdsClient:
    """The write client registered for a platform. With none registered there is no connection: the step fails in plain words, it never pretends (a stand-in only answers when it is registered on purpose)."""
    client = CLIENTS.get(platform)
    if client is None:
        raise AdsError("There is no connection to this ad platform yet, so nothing was sent to it.")
    return client
