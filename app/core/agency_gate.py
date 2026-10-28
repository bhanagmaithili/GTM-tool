"""The classic API's half of the agency rule (gtm.platform.scope has the rest).

The agency, Beacon's outside prospecting partners, isn't in-team (owner decision, 2026-10-27): it works only the
accounts and prospects assigned to it, and never sees deals or the team's numbers. The app reads its own lists
through /api/v2, which keeps it to that book; here it's refused the team's areas and the classic lists. Anything
else that names an account, prospect or deal must be its own.
"""
from __future__ import annotations

import json

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError
from app.models.user import User
from gtm.platform.identity import TEAM_ROLES
from gtm.platform.scope import OUTSIDE, TEAM_ONLY, outside_book

PREFIX = "/api/v1"
# The team's alone: deals and the numbers, Zippy, search across everything, and the classic company pages.
TEAM_AREAS = (
    "/deals", "/analytics", "/performance", "/sales-reports", "/marketing", "/search", "/zippy", "/intelligence",
    "/companies", "/prospecting", "/enrichment", "/custom-demos", "/knowledge", "/sales-resources", "/tldv", "/admin",
)  # fmt: skip
# Lists, imports, exports and bulk actions on prospects and accounts: the team's. A single record in the agency's book
# passes (the rebuilt app saves a logged call, a status or a follow-up through these routers), checked below.
TEAM_PATHS = (
    "/contacts/board", "/contacts/stats", "/contacts/export.csv", "/contacts/import-csv", "/contacts/bulk-delete", "/contacts/bulk",
    "/account-sourcing/summary", "/account-sourcing/batches", "/account-sourcing/export", "/account-sourcing/export-contacts",
    "/account-sourcing/upload", "/account-sourcing/reset", "/account-sourcing/data-health", "/account-sourcing/recotap",
    "/account-sourcing/companies/manual", "/account-sourcing/companies/bulk-icp-research", "/account-sourcing/companies/bulk-enrich",
)  # fmt: skip
# Whole-team lists on the routers the agency keeps for its own work.
TEAM_LISTS = (
    "/activities", "/tasks", "/tasks/workspace", "/meetings", "/meetings/prep-monitor", "/calls/recordings", "/contacts",
    "/account-sourcing/companies", "/account-sourcing/contacts",
)  # fmt: skip
# Deleting or merging records is the team's call, even in the agency's book.
TEAM_RECORD_ACTIONS = ("/merge",)


def in_team(user: User) -> bool:
    return user.is_admin or (user.role or "") in TEAM_ROLES


async def check(request: Request, session: AsyncSession, user: User) -> None:
    """Refuse the agency the team's areas and any record outside its book; the team passes untouched."""
    if in_team(user):
        return
    path = request.url.path.removeprefix(PREFIX)
    if any(path == area or path.startswith(f"{area}/") for area in (*TEAM_AREAS, *TEAM_PATHS)):
        raise ForbiddenError(TEAM_ONLY)
    if request.method == "GET" and path.rstrip("/") in TEAM_LISTS:
        raise ForbiddenError(TEAM_ONLY)
    if request.method == "DELETE" or path.endswith(TEAM_RECORD_ACTIONS):
        raise ForbiddenError(TEAM_ONLY)
    named = {key: request.query_params.getlist(key) for key in request.query_params}
    named.update({key: [str(value)] for key, value in request.path_params.items()})
    # A new task, meeting, call or reminder names its record in the body.
    if request.method in ("POST", "PUT", "PATCH") and request.headers.get("content-type", "").startswith("application/json"):
        try:
            body = json.loads(await request.body() or b"{}")
        except ValueError:
            body = None
        if isinstance(body, dict):
            for key, value in body.items():
                if isinstance(value, str):
                    named.setdefault(key, []).append(value)
    why = await outside_book(session, user.id, named)
    if why == TEAM_ONLY:
        raise ForbiddenError(TEAM_ONLY)
    if why == OUTSIDE:
        raise NotFoundError(OUTSIDE)
