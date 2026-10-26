"""
Web Push (VAPID) sender.

Thin wrapper around pywebpush so endpoint code stays free of crypto / HTTP
plumbing. The send_to_user() helper looks up every PushSubscription row for
the user and fans the same payload out, deleting any subscription the push
service rejects for good (see _DEAD_SUBSCRIPTION_STATUSES).

Why this is small
-----------------
Browsers do the hard part. We just POST an encrypted body to the URL the
browser handed us at subscribe time. pywebpush handles ECDH key agreement,
AES-GCM encryption, and the JWT-signed Authorization header.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.url_safety import UnsafeURLError, ensure_public_http_url
from app.models.push_subscription import PushSubscription

logger = logging.getLogger(__name__)

# Push-service answers that mean this subscription will never work again, so
# the row is deleted: 404/410 are the standard "unsubscribed / PWA removed /
# site data cleared"; 403 is a subscription made for different VAPID keys; 400
# is a malformed subscription. Keeping them meant retrying every device that
# could never succeed, on every notification.
_DEAD_SUBSCRIPTION_STATUSES = {400, 403, 404, 410}
# _send_one's status for an endpoint we refuse to POST to (not a public
# http(s) URL). Treated as dead too.
_UNSAFE_ENDPOINT = -1

# pywebpush is an optional runtime dependency — keep the import lazy so the
# rest of the app boots even if the wheel failed to install in some dev
# environment. The service's public functions explicitly check.
try:
    from pywebpush import WebPushException, webpush  # type: ignore
    _PYWEBPUSH_AVAILABLE = True
except Exception as exc:  # pragma: no cover - import-time guard
    _PYWEBPUSH_AVAILABLE = False
    logger.warning("pywebpush unavailable: %s — push notifications will be no-ops", exc)


def vapid_configured() -> bool:
    """True if the server has the VAPID keys it needs to actually send pushes."""
    return _PYWEBPUSH_AVAILABLE and bool(settings.VAPID_PRIVATE_KEY) and bool(settings.VAPID_PUBLIC_KEY)


def _send_one(subscription: PushSubscription, payload: dict[str, Any]) -> tuple[bool, Optional[int]]:
    """Push one notification. Returns (ok, http_status).

    A None status means we failed before getting any HTTP response (e.g.
    network / VAPID misconfig). A status in _DEAD_SUBSCRIPTION_STATUSES (or
    _UNSAFE_ENDPOINT) means the caller should delete the subscription.

    The endpoint URL came from a browser via /push/subscribe, so the server
    only ever POSTs to it if it is a public http(s) address — never to an
    in-cluster service or a metadata endpoint.
    """
    if not vapid_configured():
        return False, None
    try:
        ensure_public_http_url(subscription.endpoint)
    except UnsafeURLError as exc:
        logger.warning("push send refused for subscription %s: %s", subscription.id, exc)
        # A DNS failure may be a blip — skip this send but keep the device.
        # Anything else (private address, bad scheme) never becomes safe.
        if "does not resolve" in str(exc):
            return False, None
        return False, _UNSAFE_ENDPOINT
    sub_info = {
        "endpoint": subscription.endpoint,
        "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
    }
    try:
        webpush(
            subscription_info=sub_info,
            data=json.dumps(payload),
            vapid_private_key=settings.VAPID_PRIVATE_KEY,
            vapid_claims={"sub": settings.VAPID_SUBJECT},
            ttl=60,  # short TTL — a stale "ring this call" is worthless
            timeout=5,
        )
        return True, 201
    except WebPushException as exc:  # type: ignore[misc]
        status = getattr(exc.response, "status_code", None)
        logger.info("push send failed for subscription %s: status=%s", subscription.id, status)
        return False, status
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("push send failed for subscription %s: %s", subscription.id, type(exc).__name__)
        return False, None


async def send_to_user(
    session: AsyncSession,
    user_id: UUID,
    payload: dict[str, Any],
) -> dict[str, int]:
    """Send `payload` to every device this user has registered.

    Returns a small summary so the calling endpoint can hand it back to the
    UI ("Rang 2 devices, 0 invalid"). Auto-deletes subscriptions the push
    service rejects for good — keeps the table from growing stale.
    """
    if not vapid_configured():
        # No keys = no-op. The endpoint will return 0/0 and the UI can show
        # "configure VAPID keys" guidance. We deliberately don't raise so a
        # missing key doesn't break the desktop sidebar flow.
        return {"sent": 0, "removed": 0, "total": 0, "configured": 0}

    rows = (
        await session.execute(select(PushSubscription).where(PushSubscription.user_id == user_id))
    ).scalars().all()

    sent = 0
    removed = 0
    stale_ids: list[UUID] = []
    for sub in rows:
        ok, status = await asyncio.to_thread(_send_one, sub, payload)
        if ok:
            sent += 1
            sub.last_used_at = datetime.utcnow()
            session.add(sub)
        elif status in _DEAD_SUBSCRIPTION_STATUSES or status == _UNSAFE_ENDPOINT:
            stale_ids.append(sub.id)
            removed += 1

    if stale_ids:
        await session.execute(delete(PushSubscription).where(PushSubscription.id.in_(stale_ids)))

    await session.commit()
    return {"sent": sent, "removed": removed, "total": len(rows), "configured": 1}
