"""Mass emails go out through Brevo, so Brevo (not Gmail) reports what happened to them: opens, clicks, unsubscribes, spam complaints and bounces. They arrive on a webhook that carries a secret token (Brevo's webhooks have no signature), and follow the same rules as the replies:
an open, a click and an unsubscribe are logged on the person's lead, where the score reads them (an open through a privacy proxy, such as Apple Mail, is logged and never scored); a bounce is kept like any other (``service.record``) so it counts toward the three-soft-bounce rule.
An event is kept once (its message id and kind), so Brevo sending it again changes nothing. Nothing here sends an email."""
from __future__ import annotations

import hmac
import secrets
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.email_replies import service
from gtm.modules.intake import activity
from gtm.modules.intake.models import LeadActivityRecord as Event
from gtm.modules.sourcing.settings import load as load_settings

TOKEN_KEY = "email_events_token"
OPEN = {"opened", "unique_opened", "proxy_open", "unique_proxy_open"}
CLICK = {"click", "clicks"}
OPT_OUT = {"unsubscribed", "unsubscription", "spam", "complaint"}
HARD = {"hard_bounce", "hardbounce", "blocked", "invalid_email", "invalid"}
SOFT = {"soft_bounce", "softbounce", "deferred"}
LABEL = {"email_open": "Opened an email", "email_click": "Clicked a link in an email", "unsubscribe": "Unsubscribed from a mass email"}


async def token(session: AsyncSession, *, rotate: bool = False) -> str | None:
    row = await load_settings(session)
    kept = row.event_sweeps or {}
    if rotate:
        kept = {**kept, TOKEN_KEY: secrets.token_urlsafe(32)}
        row.event_sweeps = kept
        await session.flush()
    value = kept.get(TOKEN_KEY)
    return value if isinstance(value, str) and value else None


def token_ok(known: str | None, given: str | None) -> bool:
    return bool(known and given) and hmac.compare_digest(known.encode(), (given or "").encode())


def _when(raw: Any, fallback: datetime) -> datetime:
    try:
        if isinstance(raw, (int, float)):
            return datetime.fromtimestamp(raw, UTC).replace(tzinfo=None)
        if isinstance(raw, str) and raw:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return parsed.astimezone(UTC).replace(tzinfo=None) if parsed.tzinfo else parsed
    except ValueError:
        pass
    return fallback


async def ingest(session: AsyncSession, events: list[dict[str, Any]], now: datetime) -> dict[str, int]:
    """Take in a batch of Brevo events. Returns what was done: logged, bounced and ignored."""
    out = {"logged": 0, "bounced": 0, "ignored": 0}
    for item in events:
        kind = str(item.get("event") or "").lower().replace(" ", "_")
        email = str(item.get("email") or "").strip().lower()
        ident = f"brevo:{item.get('message-id') or item.get('message_id') or item.get('id') or ''}:{kind}:{email}"
        when = _when(item.get("date") or item.get("ts_event") or item.get("ts"), now)
        if not email or not kind:
            out["ignored"] += 1
            continue
        if kind in HARD | SOFT:
            made = await service.record(
                session, mailbox_kind="mass", owner_id=None, message_id=ident, thread_id=None, sender=email, subject=str(item.get("subject") or "Mass email"), answered_subject=str(item.get("subject") or "") or None, headers={},
                text=str(item.get("reason") or ""), received_at=when, now=now, is_bounce_report=True, bounce_kind="hard_bounce" if kind in HARD else "soft_bounce",
            )  # fmt: skip
            out["bounced" if made is not None else "ignored"] += 1
            continue
        mapped = "email_open" if kind in OPEN else "email_click" if kind in CLICK else "unsubscribe" if kind in OPT_OUT else None
        if mapped is None:
            out["ignored"] += 1
            continue
        lead = await service._lead_by_email(session, email)  # noqa: SLF001
        if lead is None or await session.scalar(select(Event.id).where(Event.lead_id == lead.id, Event.kind == mapped, Event.detail["ident"].astext == ident).limit(1)):
            out["ignored"] += 1
            continue
        activity.add(session, lead.id, mapped, LABEL[mapped], detail={"ident": ident, "channel": "brevo", **({"proxy": True} if "proxy" in kind else {})}, at=when)
        out["logged"] += 1
    await session.flush()
    return out
