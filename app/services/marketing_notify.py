"""Email alert when marketing adds leads or accounts to Marketing Inbound.

Sent to the standing alert recipients (annie@beacon.li and maithili@beacon.li)
through the same connected Gmail sender as the account-assignment emails. One
email per add action: a single account or prospect, an account added together
with its prospect, or one summary email for an upload.
"""
from __future__ import annotations

import html
import logging
from datetime import datetime
from typing import Optional

from app.services.account_assignment_notify import (
    ALWAYS_NOTIFY_EMAILS,
    BULK_EMAIL_MAX_ACCOUNT_NAMES,
    _dedupe_emails,
    _send_to_recipients,
    _table_row,
)
from app.services.marketing_origin import channel_label

logger = logging.getLogger(__name__)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def build_marketing_added_email(
    *,
    added_by: str,
    added_at: datetime,
    source: str,
    accounts: list[dict],
    prospects: list[dict],
    labels: Optional[dict] = None,
) -> tuple[str, str, str]:
    """(subject, plain_body, html_body). ``accounts`` items: name, website, channel.
    ``prospects`` items: name, title, email, account, channel."""
    when = added_at.strftime("%b %d, %Y, %I:%M %p") + " UTC"
    n_acc, n_pro = len(accounts), len(prospects)

    if n_acc == 1 and n_pro == 0:
        subject = f"Marketing Inbound: new account added — {accounts[0]['name']}"
    elif n_acc == 0 and n_pro == 1:
        p = prospects[0]
        subject = f"Marketing Inbound: new prospect added — {p['name']}" + (f" ({p['account']})" if p.get("account") else "")
    elif n_acc == 1 and n_pro == 1:
        subject = f"Marketing Inbound: new account and prospect added — {accounts[0]['name']}"
    else:
        parts = []
        if n_acc:
            parts.append(_plural(n_acc, "account"))
        if n_pro:
            parts.append(_plural(n_pro, "prospect"))
        subject = f"Marketing Inbound: {' and '.join(parts)} added"

    rows_html: list[str] = []
    plain: list[str] = []

    def add(label: str, value: Optional[str]) -> None:
        value = (value or "").strip()
        if value:
            rows_html.append(_table_row(label, html.escape(value)))
            plain.append(f"{label}: {value}")

    single = n_acc + n_pro <= 2 and n_acc <= 1 and n_pro <= 1
    if single:
        if n_acc:
            a = accounts[0]
            add("Account", a["name"])
            add("Website", a.get("website"))
            add("Channel", channel_label(a.get("channel"), labels) if a.get("channel") else None)
        if n_pro:
            p = prospects[0]
            add("Prospect", p["name"])
            add("Title", p.get("title"))
            add("Email", p.get("email"))
            if not n_acc:
                add("Account", p.get("account"))
                add("Channel", channel_label(p.get("channel"), labels) if p.get("channel") else None)
        add("Source", source)
    else:
        add("Source", source)
        add("Accounts added", str(n_acc))
        add("Prospects added", str(n_pro))
    add("Added by", added_by)
    add("When", when)

    html_body = (
        '<p style="font-family:-apple-system,sans-serif;font-size:14px;color:#1f2d3d;">'
        "New leads were added to <strong>Marketing Inbound</strong>.</p>"
        '<table style="border-collapse:collapse;font-family:-apple-system,sans-serif;font-size:14px;">'
        + "".join(rows_html)
        + "</table>"
    )
    plain_body = "New leads were added to Marketing Inbound.\n\n" + "\n".join(plain)

    if not single:
        def listing(title: str, lines: list[str]) -> None:
            nonlocal html_body, plain_body
            if not lines:
                return
            shown = lines[:BULK_EMAIL_MAX_ACCOUNT_NAMES]
            extra = len(lines) - len(shown)
            items = "".join(f"<li>{html.escape(line)}</li>" for line in shown)
            more = f"<li>…and {extra} more</li>" if extra > 0 else ""
            html_body += (
                f'<p style="font-family:-apple-system,sans-serif;font-size:14px;color:#1f2d3d;margin:14px 0 4px;"><strong>{title}</strong></p>'
                f'<ul style="font-family:-apple-system,sans-serif;font-size:14px;color:#1f2d3d;margin:0;padding-left:20px;">{items}{more}</ul>'
            )
            plain_body += f"\n\n{title}\n" + "\n".join(f"- {line}" for line in shown) + (f"\n- …and {extra} more" if extra > 0 else "")

        listing(
            "Accounts",
            [a["name"] + (f" — {channel_label(a['channel'], labels)}" if a.get("channel") else "") for a in accounts],
        )
        listing(
            "Prospects",
            [
                p["name"] + (f" ({p['account']})" if p.get("account") else "") + (f" — {channel_label(p['channel'], labels)}" if p.get("channel") else "")
                for p in prospects
            ],
        )
    return subject, plain_body, html_body


async def notify_marketing_leads_added(
    *,
    added_by: str,
    source: str,
    accounts: Optional[list[dict]] = None,
    prospects: Optional[list[dict]] = None,
    added_at: Optional[datetime] = None,
) -> None:
    """Fire-and-forget: never raises into the request that added the lead."""
    accounts, prospects = accounts or [], prospects or []
    if not accounts and not prospects:
        return
    try:
        from app.database import AsyncSessionLocal
        from app.services.marketing_origin import current_channel_labels

        async with AsyncSessionLocal() as label_session:
            labels = await current_channel_labels(label_session)
        subject, plain_body, html_body = build_marketing_added_email(
            added_by=added_by,
            added_at=added_at or datetime.utcnow(),
            source=source,
            accounts=accounts,
            prospects=prospects,
            labels=labels,
        )
        await _send_to_recipients(
            subject,
            plain_body,
            html_body,
            _dedupe_emails(list(ALWAYS_NOTIFY_EMAILS)),
            log_ref="marketing-inbound-added",
        )
    except Exception:
        logger.exception("marketing-inbound added email failed")
