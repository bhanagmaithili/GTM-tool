"""24-hour "nobody has touched this yet" reminder for Marketing Inbound accounts.

Once the sales head switches on the lead pickup rule (Settings → Lead routing), the rule in
gtm.modules.intake.pickup decides instead: working hours, the rep's first outreach, the rep
reminded first and the approvers after. This module still sends either way.

Rows come from app.services.marketing_assignment_tracking. A beat task calls
``send_due_marketing_assignment_reminders`` every few minutes: for each
assignment whose 24 hours are up it checks that the assignment is still current
and that the rep has done nothing on the account since, then emails the alert
recipients once and drops a bell notification for each of them. Each row is
sent at most once.
"""
from __future__ import annotations

import html
import logging
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func, or_, select

from app.config import settings
from app.database import task_session
from app.models.account_status_history import AccountStatusHistory
from app.models.activity import Activity
from app.models.company import INACTIVE_ACCOUNT_STATUSES, Company
from app.models.contact import Contact
from app.models.deal import Deal
from app.models.marketing_assignment_reminder import MarketingAssignmentReminder
from app.models.user import User
from app.repositories.company import CompanyRepository
from app.repositories.contact import ContactRepository
from app.services.account_assignment_notify import _send_to_recipients, _table_row
from app.services.marketing_origin import channel_label, current_channel_labels
from app.services.marketing_share import is_shared_account
from app.services.notifications import create_notification

logger = logging.getLogger(__name__)

# Who gets the reminder (email + bell, where the address belongs to a CRM user).
REMINDER_RECIPIENTS = [
    "maithili@beacon.li",
    "avinash@beacon.li",
    "john@beacon.li",
    "annie@beacon.li",
]
def reminder_email_list(owner_emails: list[str]) -> list[str]:
    """The alert list plus the account's assigned AE/SDR, each address once."""
    seen: set[str] = set()
    result: list[str] = []
    for email in [*REMINDER_RECIPIENTS, *owner_emails]:
        if email and email.lower() not in seen:
            seen.add(email.lower())
            result.append(email)
    return result


# If the email can't be sent (e.g. the Gmail sender is disconnected) it is
# retried on later runs, then given up on after this long.
SEND_RETRY_WINDOW = timedelta(hours=6)
MAX_PROSPECTS_LISTED = 5


def build_reminder_email(
    *,
    account: str,
    role: str,
    rep_name: str,
    assigned_at: datetime,
    channel: Optional[str],
    prospects: list[dict],
    prospect_total: int,
    url: str,
    labels: Optional[dict] = None,
) -> tuple[str, str, str]:
    """(subject, plain, html) for one untouched assignment."""
    role_label = "AE" if role == "ae" else "SDR"
    when = assigned_at.strftime("%b %d, %Y, %I:%M %p") + " UTC"
    subject = f"Reminder: {account} was assigned to {rep_name} ({role_label}) 24 hours ago — no activity yet"

    lines = [
        ("Account", account),
        ("Assigned to", f"{rep_name} ({role_label})"),
        ("Assigned", when),
        ("Channel", channel_label(channel, labels) if channel else ""),
        ("Prospects", str(prospect_total)),
    ]
    rows_html = "".join(_table_row(label, html.escape(value)) for label, value in lines if value)
    plain = [f"{label}: {value}" for label, value in lines if value]

    people_html = ""
    if prospects:
        items = "".join(
            f"<li>{html.escape(p['name'])}"
            + (f" — {html.escape(p['title'])}" if p.get("title") else "")
            + "</li>"
            for p in prospects
        )
        more = prospect_total - len(prospects)
        people_html = (
            '<p style="font-family:-apple-system,sans-serif;font-size:14px;color:#1f2d3d;margin:14px 0 4px;"><strong>Prospects to start with</strong></p>'
            f'<ul style="font-family:-apple-system,sans-serif;font-size:14px;color:#1f2d3d;margin:0;padding-left:20px;">{items}'
            + (f"<li>…and {more} more</li>" if more > 0 else "")
            + "</ul>"
        )
        plain.append("")
        plain.append("Prospects to start with:")
        plain += [f"- {p['name']}" + (f" — {p['title']}" if p.get("title") else "") for p in prospects]
        if more > 0:
            plain.append(f"- …and {more} more")

    intro = (
        f"A quick, friendly nudge: <strong>{html.escape(account)}</strong> was assigned to "
        f"<strong>{html.escape(rep_name)}</strong> as {role_label} 24 hours ago and there is no activity on it yet. "
        "A first move — a call, an email or a LinkedIn touch, logged in Beacon — would get it going."
    )
    html_body = (
        f'<p style="font-family:-apple-system,sans-serif;font-size:14px;color:#1f2d3d;">{intro}</p>'
        '<table style="border-collapse:collapse;font-family:-apple-system,sans-serif;font-size:14px;">'
        f"{rows_html}</table>{people_html}"
        f'<p style="font-family:-apple-system,sans-serif;font-size:14px;margin-top:16px;"><a href="{html.escape(url)}">Open the account in Beacon</a></p>'
    )
    plain_body = (
        f"A quick, friendly nudge: {account} was assigned to {rep_name} as {role_label} 24 hours ago and there is no "
        "activity on it yet. A first move — a call, an email or a LinkedIn touch, logged in Beacon — would get it going.\n\n"
        + "\n".join(plain)
        + f"\n\nOpen the account: {url}"
    )
    return subject, plain_body, html_body


async def _rep_acted(session, company: Company, user: User, since: datetime) -> bool:
    """Has the assigned rep done anything on this account since the assignment?"""
    contact_stmt = (
        ContactRepository.unscoped_for_background_job("reminder: does the account have rep activity")
        .with_only_columns(Contact.id)
        .where(Contact.company_id == company.id)
    )
    if is_shared_account(company):
        # Shared account: only the marketing prospects count as the marketing rep's work.
        contact_stmt = contact_stmt.where(Contact.lead_origin == "marketing")
    contact_ids = [r[0] for r in (await session.execute(contact_stmt)).all()]
    deal_ids = [
        r[0]
        for r in (await session.execute(select(Deal.id).where(Deal.company_id == company.id, Deal.deleted_at.is_(None)))).all()
    ]
    scope = []
    if contact_ids:
        scope.append(Activity.contact_id.in_(contact_ids))
    if deal_ids:
        scope.append(Activity.deal_id.in_(deal_ids))
    if scope:
        touched = (
            await session.execute(
                select(func.count(Activity.id)).where(
                    Activity.created_by_id == user.id,
                    Activity.created_at >= since,
                    or_(*scope),
                )
            )
        ).scalar_one()
        if touched:
            return True
    changed_status = (
        await session.execute(
            select(func.count(AccountStatusHistory.id)).where(
                AccountStatusHistory.company_id == company.id,
                AccountStatusHistory.changed_by_id == user.id,
                AccountStatusHistory.changed_at >= since,
            )
        )
    ).scalar_one()
    if changed_status:
        return True
    # Notes the rep wrote on the account itself.
    log = (company.enrichment_cache or {}).get("activity_log") if isinstance(company.enrichment_cache, dict) else None
    for entry in log if isinstance(log, list) else []:
        if (
            isinstance(entry, dict)
            and entry.get("action") == "note"
            and (entry.get("actor_email") or "").lower() == (user.email or "").lower()
            and str(entry.get("at") or "") >= since.isoformat()
        ):
            return True
    return False


async def _send_by_pickup_rule(session, rule, counts: dict[str, int]) -> dict[str, int]:
    """The lead pickup rule the sales head set (gtm.modules.intake.pickup decides; this sends).

    The rep is reminded once their working-hours limit passes with no call, email, LinkedIn or
    WhatsApp message to the account; the approvers (Annie) hear an hour of working time later.
    With no approvers named, the classic alert list gets that second message.
    """
    from gtm.modules.intake import pickup as lead_pickup

    now = datetime.utcnow()
    fallback = None
    for action in await lead_pickup.plan(session, rule, now):
        row = await session.get(MarketingAssignmentReminder, action.row_id)
        if row is None:
            continue
        counts["checked"] += 1
        if action.kind == "cancel":
            row.status, row.cancelled_reason = "cancelled", action.reason
            session.add(row)
            counts["cancelled"] += 1
            continue
        recipients = action.recipients
        if action.kind == "alert_approvers" and not recipients:
            if fallback is None:
                fallback = [(u.id, u.email, u.name or u.email) for u in (await session.execute(
                    select(User).where(func.lower(User.email).in_([e.lower() for e in REMINDER_RECIPIENTS]))
                )).scalars().all()]  # fmt: skip
            recipients = fallback
        url = f"{settings.FRONTEND_URL.rstrip('/')}/accounts/{action.account_id}"
        subject, plain, html_body = lead_pickup.message(action, rule, url)
        for user_id, _email, _name in recipients:
            try:
                await create_notification(
                    session, user_id=user_id, type="lead_pickup_overdue", title=subject, body=plain.split("\n\n")[0],
                    action_payload={"company_id": str(action.account_id), "url": f"/accounts/{action.account_id}"},
                    dedup_key=f"lead_pickup:{action.kind}:{row.id}:{user_id}", push=True,
                )  # fmt: skip
            except Exception:
                logger.exception("lead pickup bell notification failed for %s", action.account)
        emails = [email for _, email, _ in recipients if email]
        sent = await _send_to_recipients(subject, plain, html_body, emails, log_ref=f"lead-pickup:{action.kind}:{action.account}") if emails else False
        if action.kind == "remind_rep":
            row.rep_reminded_at = now
            counts["reminded"] = counts.get("reminded", 0) + 1
        else:
            row.status, row.sent_at = "sent", now
            counts["sent"] += 1
        if emails and not sent:
            counts["retry"] += 1
        session.add(row)
    return counts


async def send_due_marketing_assignment_reminders() -> dict[str, int]:
    counts = {"checked": 0, "sent": 0, "cancelled": 0, "retry": 0}
    async with task_session() as session:
        from gtm.modules.intake import pickup as lead_pickup

        rule = await lead_pickup.rules(session)
        if rule is not None:
            counts = await _send_by_pickup_rule(session, rule, counts)
            await session.commit()
            logger.info("lead pickup reminders: %s", counts)
            return counts
        now = datetime.utcnow()
        due = (
            await session.execute(
                select(MarketingAssignmentReminder)
                .where(MarketingAssignmentReminder.status == "pending", MarketingAssignmentReminder.remind_at <= now)
                .order_by(MarketingAssignmentReminder.assigned_at)
            )
        ).scalars().all()

        channel_labels = await current_channel_labels(session)
        recipients = (
            await session.execute(select(User).where(func.lower(User.email).in_([e.lower() for e in REMINDER_RECIPIENTS])))
        ).scalars().all()

        def cancel(row: MarketingAssignmentReminder, reason: str) -> None:
            row.status = "cancelled"
            row.cancelled_reason = reason
            session.add(row)
            counts["cancelled"] += 1

        for row in due:
            counts["checked"] += 1
            # Only the newest assignment of a slot is live; older ones were replaced.
            newer = (
                await session.execute(
                    select(func.count(MarketingAssignmentReminder.id)).where(
                        MarketingAssignmentReminder.company_id == row.company_id,
                        MarketingAssignmentReminder.role == row.role,
                        MarketingAssignmentReminder.assigned_at > row.assigned_at,
                    )
                )
            ).scalar_one()
            if newer:
                cancel(row, "superseded")
                continue
            company = (
                await session.execute(
                    CompanyRepository.unscoped_for_background_job("marketing assignment reminder").where(Company.id == row.company_id)
                )
            ).scalar_one_or_none()
            user = await session.get(User, row.user_id)
            if company is None or user is None or company.deleted_at is not None:
                cancel(row, "missing")
                continue
            shared = is_shared_account(company)
            if company.lead_origin != "marketing" and not shared:
                cancel(row, "not_marketing")
                continue
            if shared:
                current_owner = company.marketing_ae_id if row.role == "ae" else company.marketing_sdr_id
            else:
                current_owner = company.assigned_to_id if row.role == "ae" else company.sdr_id
            if current_owner != row.user_id:
                cancel(row, "reassigned")
                continue
            if company.account_status in INACTIVE_ACCOUNT_STATUSES:
                cancel(row, "parked")
                continue
            if await _rep_acted(session, company, user, row.assigned_at):
                cancel(row, "activity")
                continue

            people_stmt = ContactRepository.unscoped_for_background_job(
                "marketing assignment reminder prospects"
            ).where(Contact.company_id == company.id)
            total_stmt = select(func.count(Contact.id)).where(Contact.company_id == company.id)
            if shared:
                people_stmt = people_stmt.where(Contact.lead_origin == "marketing")
                total_stmt = total_stmt.where(Contact.lead_origin == "marketing")
            people = (await session.execute(people_stmt.order_by(Contact.created_at).limit(MAX_PROSPECTS_LISTED))).scalars().all()
            total = (await session.execute(total_stmt)).scalar_one()
            url = f"{settings.FRONTEND_URL.rstrip('/')}/accounts/{company.id}"
            subject, plain, html_body = build_reminder_email(
                account=company.name,
                role=row.role,
                rep_name=user.name or user.email,
                assigned_at=row.assigned_at,
                channel=company.marketing_channel,
                prospects=[
                    {"name": f"{p.first_name or ''} {p.last_name or ''}".strip() or (p.email or "Prospect"), "title": p.title}
                    for p in people
                ],
                prospect_total=total,
                url=url,
                labels=channel_labels,
            )

            # The alert list, plus whoever is assigned as AE and SDR on this account.
            owner_ids = (
                [company.marketing_ae_id, company.marketing_sdr_id]
                if shared
                else [company.assigned_to_id, company.sdr_id]
            )
            owners = [
                u
                for u in [await session.get(User, oid) for oid in dict.fromkeys(i for i in owner_ids if i)]
                if u is not None and u.is_active and u.email
            ]
            known = {r.id for r in recipients}
            row_recipients = list(recipients) + [u for u in owners if u.id not in known]
            send_to = reminder_email_list([u.email for u in owners])

            # Bell notification (idempotent via dedup_key), then the email.
            for recipient in row_recipients:
                try:
                    await create_notification(
                        session,
                        user_id=recipient.id,
                        type="marketing_assignment_untouched",
                        title=f"No activity yet — {company.name}",
                        body=f"Assigned to {user.name or user.email} ({'AE' if row.role == 'ae' else 'SDR'}) 24 hours ago with no activity on it.",
                        action_payload={"company_id": str(company.id), "url": f"/accounts/{company.id}"},
                        dedup_key=f"mkt_assign_untouched:{row.id}",
                        push=True,
                    )
                except Exception:
                    logger.exception("marketing assignment bell notification failed for %s", company.name)

            sent = await _send_to_recipients(
                subject, plain, html_body, send_to, log_ref=f"marketing-untouched:{company.name}"
            )
            if sent:
                row.status = "sent"
                row.sent_at = datetime.utcnow()
                session.add(row)
                counts["sent"] += 1
            elif now - row.remind_at > SEND_RETRY_WINDOW:
                cancel(row, "send_failed")
            else:
                counts["retry"] += 1

        await session.commit()
    logger.info("marketing assignment reminders: %s", counts)
    return counts
