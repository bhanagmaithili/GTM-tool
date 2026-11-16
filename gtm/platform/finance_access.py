"""The one list of what a Finance account may call (event finance approvals, phase 2).

Finance people sign in, but they only use the approval pages. Hiding other pages in the app is cosmetic; this is the protection:
both sign-in dependencies (``gtm.platform.auth`` for ``/api/v2`` and ``app.core.dependencies`` for ``/api/v1``) ask ``finance_may``
for every request a Finance token makes and refuse whatever isn't listed. Deny by default: a route added tomorrow answers 403 to
Finance until someone adds it here on purpose.

Each entry is the METHOD and the handler function the router chose for the request (its module and name), with the URL it is served
at written beside it for the reader. The check compares the handler, never the URL text, so a trailing slash, a doubled slash, a path
parameter holding ``..`` or an encoded character cannot make one route look like another: the only way to run an allowed handler is
to reach its own route. (The route's own path is relative to its router, and the prefix is added outside it, so the handler is the
one exact thing the router hands every dependency.) No route chosen is refused. A test checks every entry against the real routes.

Not listed on purpose: the full event page and its checklist, logistics, leads, passes and accounts; search; Zippy and the assistant;
notifications; every export; Settings and Team; everything on ``/api/v1`` other than "who am I".
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, NamedTuple


class Allowed(NamedTuple):
    method: str
    path: str  # where it is served, for the reader and the test
    endpoint: str  # the handler: its module and name


FINANCE_REFUSAL = "Finance accounts only use the approval pages."

# Sign-in itself (Google login, the code exchange) answers without a token, so it needs no entry; signing out is the browser forgetting its token.
ALLOW_FINANCE: tuple[Allowed, ...] = (
    Allowed("GET", "/api/v1/auth/me", "app.api.v1.endpoints.auth.get_me"),  # the app asks it on every load and signs out on a refusal, so Finance needs it
    Allowed("GET", "/api/v2/me", "gtm.modules.me.api.get_me"),  # who am I, with the capabilities and flags the app boots from
    Allowed("GET", "/api/v2/events/approvals", "gtm.modules.events.finance_api.list_all_event_approvals"),  # the Approvals page
    Allowed("POST", "/api/v2/events/finance/approvals/{approval_id}/decide", "gtm.modules.events.finance_api.decide_from_the_approvals_page"),  # who may answer is still approvals.may_decide
    Allowed("POST", "/api/v2/events/finance/approvals/{approval_id}/comment", "gtm.modules.events.finance_api.comment_from_the_approvals_page"),
    # Phase 3: the request page. Finance reads one request and adds a note; linking a document, correcting a request and the email test are not here.
    Allowed("GET", "/api/v2/events/approvals/{approval_id}", "gtm.modules.events.approval_api.approval_request_detail"),
    Allowed("POST", "/api/v2/events/approvals/{approval_id}/notes", "gtm.modules.events.approval_api.add_approval_note"),
    Allowed("GET", "/api/v2/events/spend", "gtm.modules.events.spend_api.event_spend"),  # Phase 4: the event spend view, read only; totals, never the event pages
)
_ALLOWED = frozenset((a.method, a.endpoint) for a in ALLOW_FINANCE)


def handler_of(scope: Mapping[str, Any]) -> str | None:
    endpoint = getattr(scope.get("route"), "endpoint", None)
    name = getattr(endpoint, "__qualname__", None)
    module = getattr(endpoint, "__module__", None)
    return f"{module}.{name}" if isinstance(name, str) and isinstance(module, str) else None


def finance_may(method: str, scope: Mapping[str, Any]) -> bool:
    """Whether a Finance account may make this request. ``scope`` is the request's ASGI scope, after routing."""
    handler = handler_of(scope)
    return handler is not None and (method.upper(), handler) in _ALLOWED
